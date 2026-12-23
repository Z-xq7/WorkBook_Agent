import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as generationApi from "@/api/generation";
import type {
  ExerciseDetail,
  GenerationTask,
  GenerationTaskCreated,
} from "@/api/generation";
import * as generationStream from "@/api/generationStream";
import { ApiError } from "@/api/http";
import * as knowledgeApi from "@/api/knowledge";
import type { KnowledgeTree } from "@/api/knowledge";
import { useGenerationStore } from "./generation";

vi.mock("@/api/knowledge", () => ({
  listTree: vi.fn(),
}));

vi.mock("@/api/generation", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/generation")>();
  return {
    ...original,
    createGenerationTask: vi.fn(),
    getGenerationTask: vi.fn(),
    cancelGenerationTask: vi.fn(),
    getExercise: vi.fn(),
  };
});

vi.mock("@/api/generationStream", () => ({
  runGenerationStream: vi.fn(),
}));

const tree: KnowledgeTree = {
  subjects: [
    {
      id: "subject-1",
      code: "python",
      name: "Python 程序设计",
      description: null,
      sort_order: 0,
      is_active: true,
      chapters: [
        {
          id: "chapter-1",
          subject_id: "subject-1",
          code: "loops",
          name: "循环结构",
          description: null,
          sort_order: 0,
          is_active: true,
          knowledge_points: [
            {
              id: "point-1",
              subject_id: "subject-1",
              chapter_id: "chapter-1",
              code: "loops.break",
              name: "break 语句",
              description: null,
              reference_difficulty: "basic",
              bloom_levels: ["understand", "apply"],
              sort_order: 0,
              is_active: true,
            },
          ],
        },
      ],
    },
  ],
  relations: [],
};

function task(
  status: GenerationTask["status"],
  succeeded = 0,
): GenerationTask {
  return {
    task_id: "task-1",
    exercise_id: "exercise-1",
    task_type: "generate",
    status,
    stage: status === "succeeded" ? "persisting" : "generating",
    target: 1,
    succeeded,
    failed: 0,
    result: status === "succeeded" ? { question_ids: ["question-1"] } : null,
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

const exercise: ExerciseDetail = {
  id: "exercise-1",
  subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
  source: "generation",
  status: "ongoing",
  total_count: 1,
  started_at: "2026-12-15T00:00:01Z",
  submitted_at: null,
  items: [
    {
      id: "item-1",
      seq: 1,
      question_id: "question-1",
      type: "single_choice",
      stem: "break 语句的作用是什么？",
      options: [
        { key: "A", text: "结束循环" },
        { key: "B", text: "跳过本次循环" },
        { key: "C", text: "定义函数" },
        { key: "D", text: "创建列表" },
      ],
      difficulty: "basic",
      bloom_level: "understand",
      knowledge_point_codes: ["loops.break"],
      primary_knowledge_point_code: "loops.break",
      disclaimer: "AI 生成，仅供练习参考",
    },
  ],
};

const input = {
  subjectId: "subject-1",
  knowledgePointIds: ["point-1"],
  questionCounts: { single_choice: 15 },
  difficulty: "auto" as const,
  bloomLevels: [] as const,
};

const created: GenerationTaskCreated = {
  task_id: "task-1",
  exercise_id: "exercise-1",
  status: "pending",
  queued: false,
  queue_position: null,
};

describe("generation store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(tree);
    vi.mocked(generationApi.createGenerationTask).mockResolvedValue(created);
    vi.mocked(generationApi.getExercise).mockResolvedValue(exercise);
  });

  it("loads the public tree and selects the first active subject", async () => {
    const store = useGenerationStore();

    await store.loadKnowledge();

    expect(knowledgeApi.listTree).toHaveBeenCalledWith(false);
    expect(store.currentSubjectId).toBe("subject-1");
    expect(store.currentSubject?.chapters?.[0]?.knowledge_points).toHaveLength(1);
  });

  it("creates a task and loads ready exercise after first question", async () => {
    const store = useGenerationStore();
    vi.mocked(generationStream.runGenerationStream).mockImplementation(
      async (options) => {
        options.onModeChange("stream");
        options.onSnapshot(task("running"));
        options.onEvent({
          event: "first_question_ready",
          data: {
            task_id: "task-1",
            exercise_id: "exercise-1",
            question_id: "question-1",
            seq: 1,
            source: "generated",
            succeeded: 1,
            target: 1,
            timestamp: "2026-12-15T00:00:01Z",
          },
        });
        return task("succeeded", 1);
      },
    );

    const result = await store.createTask(input);
    await store.attachTask(result!.task_id);

    expect(store.task?.status).toBe("succeeded");
    expect(store.exercise?.items[0]?.stem).toContain("break");
    expect(store.streamMode).toBe("idle");
    expect(generationApi.getExercise).toHaveBeenCalledWith("exercise-1");
  });

  it("reuses an idempotency key until success or form change", async () => {
    const store = useGenerationStore();
    vi.mocked(generationApi.createGenerationTask)
      .mockRejectedValueOnce(new Error("网络结果未知"))
      .mockResolvedValueOnce(created);

    await store.createTask(input);
    await store.createTask(input);
    await store.createTask({
      ...input,
      questionCounts: { single_choice: 14, judge: 1 },
    });

    const calls = vi.mocked(generationApi.createGenerationTask).mock.calls;
    expect(calls[0][1]).toBe(calls[1][1]);
    expect(calls[2][1]).not.toBe(calls[1][1]);
    expect(calls[0][1]).toMatch(/^[A-Za-z0-9_-]{16,64}$/);
  });

  it("canonical input sorts question counts and drops non-positive types", async () => {
    const store = useGenerationStore();

    await store.createTask({
      ...input,
      questionCounts: {
        single_choice: 10,
        multiple_choice: 3,
        judge: 2,
        fill_blank: 0,
      },
    });

    const payload = vi.mocked(generationApi.createGenerationTask).mock.calls[0][0];
    expect(payload.question_counts).toEqual({
      single_choice: 10,
      multiple_choice: 3,
      judge: 2,
    });
    expect(Object.keys(payload.question_counts)).toEqual([
      "judge",
      "multiple_choice",
      "single_choice",
    ]);
  });

  it("same-scope conflict exposes existing task id from error details", async () => {
    const store = useGenerationStore();
    vi.mocked(generationApi.createGenerationTask).mockRejectedValue(
      new ApiError(
        409,
        "GENERATION_ACTIVE_SCOPE_EXISTS",
        "该考点范围已有进行中的练习",
        "conflict",
        { existing_task_id: "task-current", existing_exercise_id: "exercise-current" },
      ),
    );

    const result = await store.createTask(input);

    expect(result).toBeNull();
    expect(store.conflictTaskId).toBe("task-current");
    expect(store.error).toContain("进行中的练习");
  });

  it("attaches a terminal task, calibrates it and loads ready items", async () => {
    const store = useGenerationStore();
    vi.mocked(generationStream.runGenerationStream).mockImplementation(
      async (options) => {
        const finished = task("partially_succeeded", 1);
        options.onSnapshot(finished);
        return finished;
      },
    );

    await store.attachTask("task-1");

    expect(store.task?.status).toBe("partially_succeeded");
    expect(store.exercise?.items).toHaveLength(1);
    expect(store.error).toBe("");
  });

  it("cancel and stop abort the active stream and timers", async () => {
    const store = useGenerationStore();
    let streamSignal: AbortSignal | undefined;
    vi.mocked(generationStream.runGenerationStream).mockImplementation(
      (options) =>
        new Promise((_resolve, reject) => {
          streamSignal = options.signal;
          options.onSnapshot(task("running"));
          options.signal?.addEventListener(
            "abort",
            () => reject(new DOMException("aborted", "AbortError")),
            { once: true },
          );
        }),
    );
    vi.mocked(generationApi.cancelGenerationTask).mockResolvedValue(
      task("cancelled"),
    );
    const attaching = store.attachTask("task-1");
    await vi.waitFor(() => expect(streamSignal).toBeDefined());

    await store.cancelCurrent();
    await attaching;

    expect(streamSignal?.aborted).toBe(true);
    expect(store.task?.status).toBe("cancelled");
    expect(store.streamMode).toBe("idle");
    expect(generationApi.cancelGenerationTask).toHaveBeenCalledWith("task-1");
  });

  it("ignores an older exercise response after the current task is cleared", async () => {
    const store = useGenerationStore();
    let resolveOld: ((value: ExerciseDetail) => void) | undefined;
    vi.mocked(generationApi.getExercise).mockReturnValueOnce(
      new Promise((resolve) => {
        resolveOld = resolve;
      }),
    );

    const loading = store.loadExercise("exercise-1");
    store.clearCurrent();
    resolveOld?.(exercise);
    await loading;

    expect(store.exercise).toBeNull();
  });
});
