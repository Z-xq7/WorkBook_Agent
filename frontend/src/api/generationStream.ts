import {
  getGenerationTask,
  type GenerationEvent,
  type GenerationTask,
  type GenerationTaskStatus,
} from "./generation";
import { ApiError, apiClient } from "./http";
import { consumeSse, type SseEvent } from "./sse";

export type GenerationStreamMode =
  | "stream"
  | "reconnecting"
  | "polling"
  | "idle";

export interface GenerationStreamOptions {
  taskId: string;
  onEvent: (event: GenerationEvent) => void;
  onSnapshot: (task: GenerationTask) => void;
  onModeChange: (mode: GenerationStreamMode) => void;
  signal?: AbortSignal;
  getTask?: (taskId: string) => Promise<GenerationTask>;
  openStream?: (
    path: string,
    options: { signal?: AbortSignal },
  ) => Promise<Response>;
  wait?: (milliseconds: number, signal?: AbortSignal) => Promise<void>;
}

const RETRY_DELAYS = [1_000, 2_000, 4_000, 8_000, 8_000] as const;
const TERMINAL_STATUSES: GenerationTaskStatus[] = [
  "succeeded",
  "partially_succeeded",
  "failed",
  "cancelled",
];

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isTerminal(status: GenerationTaskStatus): boolean {
  return TERMINAL_STATUSES.includes(status);
}

function isTaskFinished(
  event: GenerationEvent,
): event is Extract<GenerationEvent, { event: "task_finished" }> {
  return event.event === "task_finished";
}

export function decodeGenerationEvent(raw: SseEvent): GenerationEvent | null {
  let payload: unknown;
  try {
    payload = JSON.parse(raw.data);
  } catch {
    return null;
  }
  if (
    !isRecord(payload) ||
    typeof payload.task_id !== "string" ||
    typeof payload.timestamp !== "string"
  ) {
    return null;
  }
  if (raw.event === "stage_changed") {
    if (
      typeof payload.stage !== "string" ||
      typeof payload.target !== "number" ||
      typeof payload.succeeded !== "number" ||
      typeof payload.failed !== "number"
    ) {
      return null;
    }
    return {
      event: raw.event,
      data: {
        task_id: payload.task_id,
        timestamp: payload.timestamp,
        stage: payload.stage,
        target: payload.target,
        succeeded: payload.succeeded,
        failed: payload.failed,
      },
    };
  }
  if (raw.event === "first_question_ready" || raw.event === "question_ready") {
    if (
      typeof payload.exercise_id !== "string" ||
      typeof payload.question_id !== "string" ||
      typeof payload.seq !== "number" ||
      payload.source !== "generated" ||
      typeof payload.succeeded !== "number" ||
      typeof payload.target !== "number"
    ) {
      return null;
    }
    return {
      event: raw.event,
      data: {
        task_id: payload.task_id,
        timestamp: payload.timestamp,
        exercise_id: payload.exercise_id,
        question_id: payload.question_id,
        seq: payload.seq,
        source: "generated",
        succeeded: payload.succeeded,
        target: payload.target,
      },
    };
  }
  if (raw.event === "task_finished") {
    if (
      typeof payload.exercise_id !== "string" ||
      typeof payload.status !== "string" ||
      !isTerminal(payload.status as GenerationTaskStatus) ||
      typeof payload.target !== "number" ||
      typeof payload.succeeded !== "number" ||
      typeof payload.failed !== "number" ||
      typeof payload.tokens_in !== "number" ||
      typeof payload.tokens_out !== "number" ||
      typeof payload.cost_yuan !== "number" ||
      !(
        payload.error_code === null ||
        typeof payload.error_code === "string"
      ) ||
      !(
        payload.error_message === null ||
        typeof payload.error_message === "string"
      )
    ) {
      return null;
    }
    return {
      event: raw.event,
      data: {
        task_id: payload.task_id,
        timestamp: payload.timestamp,
        exercise_id: payload.exercise_id,
        status: payload.status as GenerationTaskStatus,
        target: payload.target,
        succeeded: payload.succeeded,
        failed: payload.failed,
        error_code: payload.error_code,
        error_message: payload.error_message,
        tokens_in: payload.tokens_in,
        tokens_out: payload.tokens_out,
        cost_yuan: payload.cost_yuan,
      },
    };
  }
  return null;
}

function abortableWait(
  milliseconds: number,
  signal?: AbortSignal,
): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(
      signal.reason ?? new DOMException("aborted", "AbortError"),
    );
  }
  return new Promise((resolve, reject) => {
    const finish = () => {
      signal?.removeEventListener("abort", onAbort);
      resolve();
    };
    const timeout = setTimeout(finish, milliseconds);
    const onAbort = () => {
      clearTimeout(timeout);
      signal?.removeEventListener("abort", onAbort);
      reject(signal?.reason ?? new DOMException("aborted", "AbortError"));
    };
    signal?.addEventListener("abort", onAbort, { once: true });
  });
}

function eventFromTask(task: GenerationTask): GenerationEvent {
  return {
    event: "task_finished",
    data: {
      task_id: task.task_id,
      exercise_id: task.exercise_id,
      status: task.status,
      target: task.target,
      succeeded: task.succeeded,
      failed: task.failed,
      error_code: task.error_code,
      error_message: task.error_message,
      tokens_in: task.tokens_in,
      tokens_out: task.tokens_out,
      cost_yuan: task.cost_yuan,
      timestamp: new Date().toISOString(),
    },
  };
}

export async function runGenerationStream(
  options: GenerationStreamOptions,
): Promise<GenerationTask | null> {
  const getTask = options.getTask ?? getGenerationTask;
  const openStream = options.openStream
    ? options.openStream
    : (path: string, streamOptions: { signal?: AbortSignal }) =>
        apiClient.openStream(path, streamOptions);
  const wait = options.wait ?? abortableWait;
  const seenQuestions = new Set<string>();
  let terminalDelivered = false;
  let finished = false;

  const deliver = (event: GenerationEvent): void => {
    if (event.event === "first_question_ready" || event.event === "question_ready") {
      if (seenQuestions.has(event.data.question_id)) {
        return;
      }
      seenQuestions.add(event.data.question_id);
    }
    if (isTaskFinished(event)) {
      if (terminalDelivered) {
        return;
      }
      terminalDelivered = true;
      finished = true;
    }
    options.onEvent(event);
  };

  const aborted = (): boolean => options.signal?.aborted === true;
  try {
    const initial = await getTask(options.taskId);
    options.onSnapshot(initial);
    if (isTerminal(initial.status)) {
      deliver(eventFromTask(initial));
      options.onModeChange("idle");
      return initial;
    }
    for (let attempt = 0; attempt <= RETRY_DELAYS.length; attempt += 1) {
      if (aborted()) {
        return null;
      }
      options.onModeChange(attempt === 0 ? "stream" : "reconnecting");
      try {
        const response = await openStream(
          `/generation-tasks/${options.taskId}/stream`,
          { signal: options.signal },
        );
        if (!response.body) {
          throw new Error("响应不包含事件流");
        }
        await consumeSse(response.body, (raw) => {
          const event = decodeGenerationEvent(raw);
          if (event) {
            deliver(event);
          }
        });
        if (finished) {
          const final = await getTask(options.taskId);
          options.onSnapshot(final);
          options.onModeChange("idle");
          return final;
        }
      } catch (error) {
        if (aborted() || (error instanceof DOMException && error.name === "AbortError")) {
          return null;
        }
      }
      const delay = RETRY_DELAYS[attempt];
      if (delay !== undefined) {
        await wait(delay, options.signal);
      }
    }

    options.onModeChange("polling");
    while (!aborted()) {
      let snapshot: GenerationTask;
      try {
        snapshot = await getTask(options.taskId);
      } catch (error) {
        if (
          aborted() ||
          (error instanceof DOMException && error.name === "AbortError")
        ) {
          return null;
        }
        if (error instanceof ApiError && error.status < 500) {
          throw error;
        }
        await wait(2_000, options.signal);
        continue;
      }
      options.onSnapshot(snapshot);
      if (isTerminal(snapshot.status)) {
        deliver(eventFromTask(snapshot));
        options.onModeChange("idle");
        return snapshot;
      }
      await wait(2_000, options.signal);
    }
    return null;
  } catch (error) {
    if (aborted() || (error instanceof DOMException && error.name === "AbortError")) {
      return null;
    }
    throw error;
  } finally {
    if (aborted()) {
      options.onModeChange("idle");
    }
  }
}
