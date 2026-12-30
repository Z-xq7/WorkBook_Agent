import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as exercisesApi from "@/api/exercises";
import * as generationApi from "@/api/generation";
import type {
  ExerciseDetail,
  GenerationTask,
  WorkbookInfo,
} from "@/api/generation";
import { ApiError } from "@/api/http";
import * as workbooksApi from "@/api/workbooks";
import { useExerciseStore } from "@/stores/exercise";

vi.mock("@/api/generation", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/generation")>();
  return {
    ...original,
    getExercise: vi.fn(),
    getGenerationTask: vi.fn(),
    cancelGenerationTask: vi.fn(),
  };
});

vi.mock("@/api/exercises", () => ({
  abandonExercise: vi.fn(),
  checkExerciseItem: vi.fn(),
  getExerciseResult: vi.fn(),
  saveDraft: vi.fn(),
  setExerciseMode: vi.fn(),
  submitExercise: vi.fn(),
}));

vi.mock("@/api/workbooks", () => ({
  createWorkbookSupplement: vi.fn(),
}));

const baseItems: ExerciseDetail["items"] = [
  {
    id: "item-code",
    seq: 1,
    question_id: "question-code",
    type: "code_fill",
    stem: "补全代码使循环提前结束：____",
    options: [],
    difficulty: "basic",
    bloom_level: "apply",
    knowledge_point_codes: ["loops.break"],
    primary_knowledge_point_code: "loops.break",
    disclaimer: "AI 生成，仅供练习参考",
    blank_count: 1,
    draft_answer: null,
  },
  {
    id: "item-fill",
    seq: 2,
    question_id: "question-fill",
    type: "fill_blank",
    stem: "输出结果是____",
    options: [],
    difficulty: "basic",
    bloom_level: "understand",
    knowledge_point_codes: ["loops.break"],
    primary_knowledge_point_code: "loops.break",
    disclaimer: "AI 生成，仅供练习参考",
    blank_count: 1,
    draft_answer: null,
  },
];

function makeDetail(
  overrides: Partial<ExerciseDetail> = {},
  workbook: Partial<WorkbookInfo> = {},
): ExerciseDetail {
  return {
    id: "exercise-1",
    subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
    source: "workbook",
    status: "ongoing",
    total_count: 4,
    started_at: "2026-12-24T00:00:00Z",
    submitted_at: null,
    item_count: 2,
    items: baseItems.map((item) => ({ ...item })),
    workbook: {
      target_count: 4,
      shortfall: 2,
      active_supplement: null,
      last_supplement: null,
      ...workbook,
    },
    ...overrides,
  };
}

function makeTask(overrides: Partial<GenerationTask> = {}): GenerationTask {
  return {
    task_id: "task-1",
    exercise_id: "exercise-1",
    task_type: "generate",
    status: "running",
    stage: "persisting",
    target: 2,
    succeeded: 0,
    failed: 0,
    result: null,
    error_code: null,
    error_message: null,
    model: "deepseek-flash",
    tokens_in: 0,
    tokens_out: 0,
    cached_tokens_in: 0,
    cost_yuan: 0,
    attempts: 0,
    created_at: "2026-12-24T00:00:00Z",
    started_at: "2026-12-24T00:00:00Z",
    finished_at: null,
    ...overrides,
  };
}

async function flushMicrotasks(rounds = 8): Promise<void> {
  for (let index = 0; index < rounds; index += 1) {
    await Promise.resolve();
  }
}

const pendingSupplement = {
  task_id: "task-1",
  status: "pending",
  requested: 2,
  succeeded: 0,
  failed: 0,
  error_code: null,
  error_message: null,
};

describe("练习作答补题状态", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
  });

  it("load 发现活动补题时自动轮询，终态刷新后合并新题并保留作答与当前题序", async () => {
    vi.useFakeTimers();
    const store = useExerciseStore();
    try {
      const active = makeDetail({}, { active_supplement: pendingSupplement });
      const newItem = {
        ...baseItems[0]!,
        id: "item-new",
        seq: 3,
        question_id: "question-new",
        stem: "新增补题题干",
      };
      const secondNewItem = {
        ...baseItems[1]!,
        id: "item-new-2",
        seq: 4,
        question_id: "question-new-2",
        stem: "第二道新增补题题干",
      };
      const mid = makeDetail(
        {
          items: [...baseItems, newItem],
          item_count: 3,
          total_count: 3,
        },
        {
          shortfall: 1,
          active_supplement: {
            ...pendingSupplement,
            status: "running",
            succeeded: 1,
          },
        },
      );
      const updated = makeDetail(
        {
          items: [...baseItems, newItem, secondNewItem],
          item_count: 4,
          total_count: 4,
        },
        {
          shortfall: 0,
          active_supplement: null,
          last_supplement: {
            task_id: "task-1",
            status: "succeeded",
            requested: 2,
            succeeded: 2,
            failed: 0,
            error_code: null,
            error_message: null,
          },
        },
      );
      vi.mocked(generationApi.getExercise)
        .mockResolvedValueOnce(active)
        .mockResolvedValueOnce(mid)
        .mockResolvedValueOnce(updated);
      await store.load("exercise-1");
      store.answers["item-code"] = {
        keys: [],
        judge_value: null,
        blanks: ["break"],
        text: null,
      };
      store.currentIndex = 1;
      expect(generationApi.getGenerationTask).not.toHaveBeenCalled();

      vi.mocked(generationApi.getGenerationTask).mockResolvedValueOnce(
        makeTask({ status: "running", succeeded: 1 }),
      );
      await vi.advanceTimersByTimeAsync(1500);
      await flushMicrotasks();
      expect(generationApi.getGenerationTask).toHaveBeenCalledWith("task-1");
      expect(generationApi.getExercise).toHaveBeenCalledTimes(2);
      expect(store.items).toHaveLength(3);
      expect(store.answers["item-code"]!.blanks).toEqual(["break"]);
      expect(
        store.detail!.workbook!.active_supplement!.succeeded,
      ).toBe(1);

      vi.mocked(generationApi.getGenerationTask).mockResolvedValueOnce(
        makeTask({ status: "succeeded", succeeded: 2 }),
      );
      await vi.advanceTimersByTimeAsync(1500);
      await flushMicrotasks();

      expect(generationApi.getExercise).toHaveBeenCalledTimes(3);
      expect(store.items).toHaveLength(4);
      expect(store.currentIndex).toBe(1);
      expect(store.answers["item-code"]!.blanks).toEqual(["break"]);
      expect(store.answers["item-new"]).toEqual({
        keys: [],
        judge_value: null,
        blanks: [],
        text: null,
      });
      expect(store.answers["item-new-2"]).toEqual({
        keys: [],
        judge_value: null,
        blanks: [],
        text: null,
      });
      expect(store.detail!.workbook!.active_supplement).toBeNull();
      expect(store.supplementNotice).toContain("补题完成：已新增 2 题");

      await vi.advanceTimersByTimeAsync(3000);
      await flushMicrotasks();
      expect(generationApi.getGenerationTask).toHaveBeenCalledTimes(2);
    } finally {
      store.stopSupplementPolling();
      vi.useRealTimers();
    }
  });

  it("取消补题停止轮询、刷新详情并给出保留提示", async () => {
    vi.useFakeTimers();
    const store = useExerciseStore();
    try {
      const active = makeDetail({}, { active_supplement: pendingSupplement });
      const afterCancel = makeDetail(
        { item_count: 3 },
        {
          shortfall: 1,
          active_supplement: null,
          last_supplement: {
            task_id: "task-1",
            status: "cancelled",
            requested: 2,
            succeeded: 1,
            failed: 1,
            error_code: null,
            error_message: "补题已取消",
          },
        },
      );
      vi.mocked(generationApi.getExercise)
        .mockResolvedValueOnce(active)
        .mockResolvedValueOnce(afterCancel);
      vi.mocked(generationApi.cancelGenerationTask).mockResolvedValue(
        makeTask({ status: "cancelled" }),
      );
      await store.load("exercise-1");

      await store.cancelSupplement();
      await flushMicrotasks();

      expect(generationApi.cancelGenerationTask).toHaveBeenCalledWith("task-1");
      expect(store.detail!.workbook!.active_supplement).toBeNull();
      expect(store.supplementNotice).toBe("已取消补题，已生成的题目保留。");
      await vi.advanceTimersByTimeAsync(3000);
      await flushMicrotasks();
      expect(generationApi.getGenerationTask).not.toHaveBeenCalled();
    } finally {
      store.stopSupplementPolling();
      vi.useRealTimers();
    }
  });

  it("轮询异常标记刷新失败并可刷新后恢复轮询", async () => {
    vi.useFakeTimers();
    const store = useExerciseStore();
    try {
      const active = makeDetail({}, { active_supplement: pendingSupplement });
      vi.mocked(generationApi.getExercise)
        .mockResolvedValueOnce(active)
        .mockResolvedValueOnce(active);
      await store.load("exercise-1");
      vi.mocked(generationApi.getGenerationTask).mockRejectedValueOnce(
        new Error("network"),
      );
      await vi.advanceTimersByTimeAsync(1500);
      await flushMicrotasks();

      expect(store.supplementPollFailed).toBe(true);
      expect(store.supplementTaskId).toBe("task-1");

      await store.refreshSupplement();
      expect(store.supplementPollFailed).toBe(false);
      vi.mocked(generationApi.getGenerationTask).mockResolvedValueOnce(
        makeTask({ status: "running", succeeded: 1 }),
      );
      await vi.advanceTimersByTimeAsync(1500);
      await flushMicrotasks();
      expect(generationApi.getGenerationTask).toHaveBeenCalledTimes(2);
    } finally {
      store.stopSupplementPolling();
      vi.useRealTimers();
    }
  });

  it("启动补题失败重试复用幂等键，确定失败后更换幂等键", async () => {
    const store = useExerciseStore();
    vi.mocked(generationApi.getExercise).mockResolvedValue(makeDetail());
    await store.load("exercise-1");
    vi.mocked(workbooksApi.createWorkbookSupplement)
      .mockRejectedValueOnce(
        new ApiError(500, "INTERNAL_ERROR", "启动补题失败，请稍后重试"),
      )
      .mockRejectedValueOnce(
        new ApiError(409, "SUPPLEMENT_NOT_NEEDED", "当前练习册已无题量缺口，无需补题"),
      )
      .mockRejectedValueOnce(
        new ApiError(500, "INTERNAL_ERROR", "启动补题失败，请稍后重试"),
      );

    await store.startSupplement();
    expect(store.supplementError).toBe("启动补题失败，请稍后重试");
    expect(store.supplementStarting).toBe(false);
    await store.startSupplement();
    expect(store.supplementError).toBe("当前练习册已无题量缺口，无需补题");
    await store.startSupplement();

    const calls = vi.mocked(workbooksApi.createWorkbookSupplement).mock.calls;
    expect(calls).toHaveLength(3);
    expect(calls[0]![0]).toBe("exercise-1");
    expect(calls[1]![1]).toBe(calls[0]![1]);
    expect(calls[2]![1]).not.toBe(calls[0]![1]);
    expect(store.supplementKeyExerciseId).toBe("exercise-1");
    store.stopSupplementPolling();
  });

  it("启动成功后设置活动补题并在补题进行中阻止提交与放弃", async () => {
    const store = useExerciseStore();
    vi.mocked(generationApi.getExercise)
      .mockResolvedValueOnce(makeDetail())
      .mockResolvedValueOnce(
        makeDetail({}, { active_supplement: pendingSupplement }),
      );
    await store.load("exercise-1");
    vi.mocked(workbooksApi.createWorkbookSupplement).mockResolvedValue({
      task_id: "task-1",
      exercise_id: "exercise-1",
      requested_count: 2,
      status: "pending",
      queued: false,
      queue_position: null,
      knowledge_points: [],
      difficulty: "basic",
      question_counts: { single_choice: 2 },
    });

    await store.startSupplement();
    await flushMicrotasks();

    expect(store.supplementKey).toBeNull();
    expect(store.detail!.workbook!.active_supplement!.task_id).toBe("task-1");
    expect(await store.submit()).toBeNull();
    expect(store.error).toContain("补题任务进行中");
    expect(await store.abandon()).toBe(false);
    expect(store.error).toContain("补题任务进行中");
    store.stopSupplementPolling();
  });

  it("补题冲突返回 409 时刷新详情并接上活动补题轮询", async () => {
    const store = useExerciseStore();
    vi.mocked(generationApi.getExercise)
      .mockResolvedValueOnce(makeDetail())
      .mockResolvedValueOnce(
        makeDetail(
          {},
          {
            active_supplement: {
              ...pendingSupplement,
              status: "running",
            },
          },
        ),
      );
    vi.mocked(workbooksApi.createWorkbookSupplement).mockRejectedValue(
      new ApiError(409, "SUPPLEMENT_IN_PROGRESS", "当前练习已有进行中的补题任务"),
    );
    await store.load("exercise-1");

    await store.startSupplement();
    await flushMicrotasks();

    expect(store.supplementError).toBe("当前练习已有进行中的补题任务");
    expect(generationApi.getExercise).toHaveBeenCalledTimes(2);
    expect(store.supplementTaskId).toBe("task-1");
    expect(store.detail!.workbook!.active_supplement!.task_id).toBe("task-1");
    store.stopSupplementPolling();
  });

  it("切换练习后忽略旧的补题启动响应，不污染新练习", async () => {
    const store = useExerciseStore();
    let resolveCreated!: (value: Awaited<
      ReturnType<typeof workbooksApi.createWorkbookSupplement>
    >) => void;
    vi.mocked(generationApi.getExercise)
      .mockResolvedValueOnce(makeDetail())
      .mockResolvedValueOnce({ ...makeDetail(), id: "exercise-2" });
    vi.mocked(workbooksApi.createWorkbookSupplement).mockReturnValue(
      new Promise((resolve) => {
        resolveCreated = resolve;
      }),
    );
    await store.load("exercise-1");
    const starting = store.startSupplement();
    await store.load("exercise-2");
    resolveCreated({
      task_id: "task-old",
      exercise_id: "exercise-1",
      requested_count: 2,
      status: "pending",
      queued: false,
      queue_position: null,
      knowledge_points: [],
      difficulty: "basic",
      question_counts: { single_choice: 2 },
    });
    await starting;
    await flushMicrotasks();

    expect(store.detail!.id).toBe("exercise-2");
    expect(store.detail!.workbook!.active_supplement).toBeNull();
    expect(store.supplementTaskId).toBeNull();
    expect(store.supplementStarting).toBe(false);
    store.stopSupplementPolling();
  });
});


describe("练习模式与单题判定", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
  });

  it("setMode 更新详情模式且同值不重复请求", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue(makeDetail());
    vi.mocked(exercisesApi.setExerciseMode).mockResolvedValue({
      exercise_id: "exercise-1",
      mode: "exam",
    });
    const store = useExerciseStore();
    await store.load("exercise-1");
    expect(store.detail?.mode).toBeUndefined();

    await store.setMode("exam");
    expect(exercisesApi.setExerciseMode).toHaveBeenCalledWith("exercise-1", "exam");
    expect(store.detail?.mode).toBe("exam");

    await store.setMode("exam");
    expect(exercisesApi.setExerciseMode).toHaveBeenCalledTimes(1);
    await store.setMode("practice");
    expect(exercisesApi.setExerciseMode).toHaveBeenLastCalledWith(
      "exercise-1",
      "practice",
    );
  });

  it("setMode 失败写入错误并恢复可操作状态", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue(makeDetail());
    vi.mocked(exercisesApi.setExerciseMode).mockRejectedValue(
      new ApiError(409, "EXERCISE_STATE_INVALID", "当前练习状态不能切换作答模式"),
    );
    const store = useExerciseStore();
    await store.load("exercise-1");
    await store.setMode("exam");
    expect(store.error).toBe("当前练习状态不能切换作答模式");
    expect(store.modeSaving).toBe(false);
    expect(store.detail?.mode).toBeUndefined();
  });

  it("checkCurrent 提交当前题答案并写入判定结果", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue(makeDetail());
    vi.mocked(exercisesApi.checkExerciseItem).mockResolvedValue({
      item_id: "item-code",
      is_correct: true,
      score: 1,
      submitted_answer: {
        keys: [],
        judge_value: null,
        blanks: ["break", "continue"],
        text: null,
      },
      correct_answer: { blank_answers: [["break"], ["continue"]] },
      analysis: "break 结束循环。",
      error_cause_hint: "概念理解",
      duration_ms: 123,
      attribution: null,
    });
    const store = useExerciseStore();
    await store.load("exercise-1");
    store.answers["item-code"] = {
      keys: [],
      judge_value: null,
      blanks: ["break", ""],
      text: null,
    };
    await store.checkCurrent();

    expect(exercisesApi.checkExerciseItem).toHaveBeenCalledWith(
      "exercise-1",
      "item-code",
      expect.objectContaining({
        answer: expect.objectContaining({ blanks: ["break", ""] }),
        duration_ms: expect.any(Number),
      }),
    );
    const item = store.items[0]!;
    expect(item.check_result?.is_correct).toBe(true);
    expect(item.check_result?.analysis).toBe("break 结束循环。");
    expect(item.is_correct).toBe(true);
    expect(store.answers["item-code"]?.blanks).toEqual(["break", "continue"]);
    expect(store.checking).toBe(false);
    expect(store.error).toBe("");
  });

  it("未作答不发起判定，接口失败写入错误", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue(makeDetail());
    const store = useExerciseStore();
    await store.load("exercise-1");
    await store.checkCurrent();
    expect(exercisesApi.checkExerciseItem).not.toHaveBeenCalled();

    store.answers["item-code"] = {
      keys: [],
      judge_value: null,
      blanks: ["break"],
      text: null,
    };
    vi.mocked(exercisesApi.checkExerciseItem).mockRejectedValue(
      new ApiError(409, "EXERCISE_STATE_INVALID", "考试模式不支持单题判定"),
    );
    await store.checkCurrent();
    expect(store.error).toBe("考试模式不支持单题判定");
    expect(store.items[0]!.check_result).toBeUndefined();
    expect(store.checking).toBe(false);
  });
});
