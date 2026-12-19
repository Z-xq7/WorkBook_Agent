import { describe, expect, it, vi } from "vitest";

import type { GenerationEvent, GenerationTask } from "./generation";
import {
  decodeGenerationEvent,
  runGenerationStream,
  type GenerationStreamOptions,
} from "./generationStream";

function task(status: GenerationTask["status"]): GenerationTask {
  return {
    task_id: "task-1",
    exercise_id: "exercise-1",
    task_type: "generate",
    status,
    stage: status === "succeeded" ? "persisting" : "generating",
    target: 2,
    succeeded: status === "succeeded" ? 2 : 0,
    failed: 0,
    result: status === "succeeded" ? { question_ids: ["q-1", "q-2"] } : null,
    error_code: null,
    error_message: null,
    model: "deepseek-flash",
    tokens_in: 10,
    tokens_out: 5,
    cached_tokens_in: 0,
    cost_yuan: 0,
    attempts: 1,
    created_at: "2026-12-15T00:00:00Z",
    started_at: "2026-12-15T00:00:01Z",
    finished_at: status === "succeeded" ? "2026-12-15T00:00:02Z" : null,
  };
}

function streamResponse(chunks: string[]): Response {
  return new Response(
    new ReadableStream<Uint8Array>({
      start(controller) {
        for (const chunk of chunks) {
          controller.enqueue(new TextEncoder().encode(chunk));
        }
        controller.close();
      },
    }),
    { status: 200, headers: { "content-type": "text/event-stream" } },
  );
}

function frame(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

function common() {
  return {
    task_id: "task-1",
    exercise_id: "exercise-1",
    timestamp: "2026-12-15T00:00:01Z",
  };
}

function options(
  overrides: Partial<GenerationStreamOptions> = {},
): GenerationStreamOptions {
  return {
    taskId: "task-1",
    onEvent: vi.fn(),
    onSnapshot: vi.fn(),
    onModeChange: vi.fn(),
    getTask: vi.fn().mockResolvedValue(task("running")),
    wait: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
}

describe("generation event decoding", () => {
  it("parses all four generation events and ignores unknown payload", () => {
    const events = [
      ["stage_changed", { ...common(), stage: "generating", target: 2, succeeded: 0, failed: 0 }],
      ["first_question_ready", { ...common(), question_id: "q-1", seq: 1, source: "generated", succeeded: 1, target: 2 }],
      ["question_ready", { ...common(), question_id: "q-2", seq: 2, source: "generated", succeeded: 2, target: 2 }],
      ["task_finished", { ...common(), status: "succeeded", target: 2, succeeded: 2, failed: 0, error_code: null, error_message: null, tokens_in: 10, tokens_out: 5, cost_yuan: 0 }],
    ] as const;

    const decoded = events.map(([name, data]) =>
      decodeGenerationEvent({ event: name, data: JSON.stringify(data), id: null }),
    );

    expect(decoded.map((event) => event?.event)).toEqual(
      events.map(([name]) => name),
    );
    expect(
      decodeGenerationEvent({
        event: "unknown_event",
        data: "{}",
        id: null,
      }),
    ).toBeNull();
    expect(
      decodeGenerationEvent({
        event: "stage_changed",
        data: "not-json",
        id: null,
      }),
    ).toBeNull();
  });
});

describe("generation stream controller", () => {
  it("terminates and triggers authoritative get once after task_finished", async () => {
    const events: GenerationEvent[] = [];
    const getTask = vi
      .fn()
      .mockResolvedValueOnce(task("running"))
      .mockResolvedValueOnce(task("succeeded"));
    const openStream = vi.fn().mockResolvedValue(
      streamResponse([
        frame("stage_changed", {
          ...common(),
          stage: "generating",
          target: 2,
          succeeded: 0,
          failed: 0,
        }),
        frame("first_question_ready", {
          ...common(),
          question_id: "q-1",
          seq: 1,
          source: "generated",
          succeeded: 1,
          target: 2,
        }),
        frame("question_ready", {
          ...common(),
          question_id: "q-2",
          seq: 2,
          source: "generated",
          succeeded: 2,
          target: 2,
        }),
        frame("task_finished", {
          ...common(),
          status: "succeeded",
          target: 2,
          succeeded: 2,
          failed: 0,
          error_code: null,
          error_message: null,
          tokens_in: 10,
          tokens_out: 5,
          cost_yuan: 0,
        }),
      ]),
    );

    const result = await runGenerationStream(
      options({
        getTask,
        openStream,
        onEvent: (event) => events.push(event),
      }),
    );

    expect(result?.status).toBe("succeeded");
    expect(getTask).toHaveBeenCalledTimes(2);
    expect(events.map((event) => event.event)).toEqual([
      "stage_changed",
      "first_question_ready",
      "question_ready",
      "task_finished",
    ]);
  });

  it("suppresses duplicate question events across snapshots", async () => {
    const onEvent = vi.fn();
    const openStream = vi.fn().mockResolvedValue(
      streamResponse([
        frame("first_question_ready", {
          ...common(),
          question_id: "q-1",
          seq: 1,
          source: "generated",
          succeeded: 1,
          target: 2,
        }),
        frame("question_ready", {
          ...common(),
          question_id: "q-1",
          seq: 1,
          source: "generated",
          succeeded: 1,
          target: 2,
        }),
        frame("task_finished", {
          ...common(),
          status: "succeeded",
          target: 2,
          succeeded: 1,
          failed: 1,
          error_code: null,
          error_message: null,
          tokens_in: 10,
          tokens_out: 5,
          cost_yuan: 0,
        }),
      ]),
    );

    await runGenerationStream(options({ openStream, onEvent }));

    expect(
      onEvent.mock.calls.filter(
        ([event]) => event.event === "first_question_ready" || event.event === "question_ready",
      ),
    ).toHaveLength(1);
  });

  it("reconnects five times then falls back to polling", async () => {
    const waits: number[] = [];
    const getTask = vi
      .fn()
      .mockResolvedValueOnce(task("running"))
      .mockResolvedValueOnce(task("running"))
      .mockResolvedValueOnce(task("succeeded"));
    const openStream = vi.fn().mockRejectedValue(new Error("offline"));
    const modes: string[] = [];

    const result = await runGenerationStream(
      options({
        getTask,
        openStream,
        wait: async (milliseconds) => {
          waits.push(milliseconds);
        },
        onModeChange: (mode) => modes.push(mode),
      }),
    );

    expect(result?.status).toBe("succeeded");
    expect(openStream).toHaveBeenCalledTimes(6);
    expect(waits).toEqual([1000, 2000, 4000, 8000, 8000, 2000]);
    expect(modes).toContain("polling");
  });

  it("abort stops retry sleeps polling and active stream", async () => {
    const controller = new AbortController();
    const pendingWait = new Promise<void>((_resolve, reject) => {
      controller.signal.addEventListener(
        "abort",
        () => reject(new DOMException("aborted", "AbortError")),
        { once: true },
      );
    });
    const openStream = vi.fn().mockRejectedValue(new Error("offline"));

    const running = runGenerationStream(
      options({
        signal: controller.signal,
        openStream,
        wait: vi.fn(() => pendingWait),
      }),
    );
    await vi.waitFor(() => expect(openStream).toHaveBeenCalledTimes(1));
    controller.abort();

    await expect(running).resolves.toBeNull();
    expect(openStream).toHaveBeenCalledTimes(1);
  });

  it("keeps polling after a transient calibration failure", async () => {
    const waits: number[] = [];
    const getTask = vi
      .fn()
      .mockResolvedValueOnce(task("running"))
      .mockRejectedValueOnce(new Error("temporary network failure"))
      .mockResolvedValueOnce(task("succeeded"));
    const openStream = vi.fn().mockRejectedValue(new Error("offline"));

    const result = await runGenerationStream(
      options({
        getTask,
        openStream,
        wait: async (milliseconds) => {
          waits.push(milliseconds);
        },
      }),
    );

    expect(result?.status).toBe("succeeded");
    expect(waits).toEqual([1000, 2000, 4000, 8000, 8000, 2000]);
  });
});
