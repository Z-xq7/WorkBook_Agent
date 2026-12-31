import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as exercisesApi from "@/api/exercises";
import type { ExerciseResult, ReferenceGrade } from "@/api/exercises";
import { ApiError } from "@/api/http";
import ExerciseResultView from "./ExerciseResultView.vue";

vi.mock("@/api/exercises", () => ({
  getExerciseResult: vi.fn(),
  retryReferenceGrades: vi.fn(),
}));

vi.mock("@/api/workbookExports", () => ({
  createWorkbookExport: vi.fn(),
}));

vi.mock("@/api/tutor", () => ({
  getQuestionTutor: vi.fn(),
  requestQuestionHint: vi.fn(),
  askQuestionTutor: vi.fn(),
}));

vi.mock("vue-router", () => ({
  useRoute: () => ({ params: { id: "exercise-1" } }),
  useRouter: () => ({ push: vi.fn() }),
}));

function grade(overrides: Partial<ReferenceGrade> = {}): ReferenceGrade {
  return {
    status: "pending",
    score: null,
    max_score: 5,
    pass_score: 3,
    points: [],
    reason: null,
    error: null,
    ai_notice: "AI 参考评分，非教师评分",
    ...overrides,
  };
}

function result(overrides: Partial<ExerciseResult> = {}): ExerciseResult {
  return {
    exercise_id: "exercise-1",
    subject: { id: "subject-1", code: "python", name: "Python" },
    correct_count: 1,
    total: 3,
    started_at: "2026-12-27T08:00:00Z",
    submitted_at: "2026-12-27T08:10:00Z",
    reference_pending: 1,
    reference_failed: 0,
    mastery_changes: [],
    items: [
      {
        item_id: "item-choice",
        question_id: "q-choice",
        seq: 1,
        type: "single_choice",
        stem: "break 的作用是什么？",
        options: [],
        submitted_answer: { keys: ["A"], judge_value: null, blanks: [], text: null },
        is_correct: true,
        score: 5,
        correct_answer: { correct_keys: ["A"] },
        analysis: "break 结束循环。",
        error_cause_hint: "",
        duration_ms: 1000,
        attribution: null,
      },
      {
        item_id: "item-short",
        question_id: "q-short",
        seq: 2,
        type: "short_answer",
        stem: "说明 break 与 continue 的区别。",
        options: [],
        submitted_answer: {
          keys: [],
          judge_value: null,
          blanks: [],
          text: "break 结束循环，continue 跳过本次循环剩余语句。",
        },
        is_correct: false,
        score: 0,
        correct_answer: {
          reference_points: ["break 结束整个循环", "continue 跳过本次循环剩余语句"],
          reference_answer: "break 结束整个循环；continue 跳过本次循环剩余语句。",
        },
        analysis: "",
        error_cause_hint: "",
        duration_ms: 3000,
        attribution: null,
        reference_grade: grade(),
      },
      {
        item_id: "item-coding",
        question_id: "q-coding",
        seq: 3,
        type: "coding",
        stem: "编写函数 sum_even。",
        options: [],
        submitted_answer: {
          keys: [],
          judge_value: null,
          blanks: [],
          text: "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)",
        },
        is_correct: false,
        score: 0,
        correct_answer: {
          reference_points: ["遍历输入列表", "筛选偶数并求和"],
          reference_answer: "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)",
        },
        analysis: "",
        error_cause_hint: "",
        duration_ms: 5000,
        attribution: null,
        reference_grade: grade(),
      },
    ],
    ...overrides,
  };
}

function mountView() {
  return mount(ExerciseResultView, {
    global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
  });
}

describe("练习结果页 AI 参考评分", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("待评分题展示进度卡并轮询到完成，正确率按已评分题计算", async () => {
    const completed = result({
      correct_count: 2,
      reference_pending: 0,
      reference_failed: 0,
    });
    completed.items[1]!.reference_grade = grade({
      status: "completed",
      score: 4,
      reason: "要点覆盖完整。",
      points: [
        { text: "break 结束整个循环", hit: true, similarity: 0.912 },
        { text: "continue 跳过本次循环剩余语句", hit: false, similarity: 0.421 },
      ],
    });
    completed.items[2]!.reference_grade = grade({
      status: "completed",
      score: 2,
      reason: "未处理空列表。",
      points: [
        { text: "遍历输入列表", hit: true, similarity: 0.701 },
        { text: "筛选偶数并求和", hit: false, similarity: 0.302 },
      ],
    });
    vi.mocked(exercisesApi.getExerciseResult)
      .mockResolvedValueOnce(result())
      .mockResolvedValueOnce(completed);

    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find(".reference-progress-card").text()).toContain(
      "还有 1 道主观题正在生成 AI 参考评分",
    );
    expect(wrapper.text()).toContain("AI 参考评分中");
    // 圆环只保留百分比，答对题数作为环下方说明文字。
    expect(wrapper.find(".result-ring strong").text()).toBe("50%");
    const summaryTitle = wrapper.find(".result-summary__title").text();
    expect(summaryTitle).toContain("答对 1 / 3 题");
    expect(summaryTitle).toContain("已评分 2 题");
    expect(summaryTitle).not.toContain("共 3 题");

    await vi.advanceTimersByTimeAsync(1500);
    await flushPromises();

    expect(exercisesApi.getExerciseResult).toHaveBeenCalledTimes(2);
    expect(wrapper.find(".reference-progress-card").exists()).toBe(false);
    expect(wrapper.text()).toContain("AI 参考评分 4 / 5");
    expect(wrapper.text()).toContain("参考达标（≥3 分）");
    expect(wrapper.text()).toContain("参考待加强（<3 分）");
    expect(wrapper.text()).toContain("要点覆盖完整。");
    expect(wrapper.findAll(".result-code-block").length).toBeGreaterThanOrEqual(2);
    expect(wrapper.find(".result-ring strong").text()).toBe("67%");
    expect(wrapper.find(".result-summary__title").text()).toContain("答对 2 / 3 题");
    expect(wrapper.find(".result-item--wrong").exists()).toBe(true);
    wrapper.unmount();
  });

  it("评分失败时可重试并继续轮询", async () => {
    const failed = result({ reference_pending: 0, reference_failed: 2 });
    failed.items[1]!.reference_grade = grade({
      status: "failed",
      error: "AI 参考评分暂时不可用，请稍后重试",
    });
    failed.items[2]!.reference_grade = grade({
      status: "failed",
      error: "AI 参考评分暂时不可用，请稍后重试",
    });
    const retried = result({ reference_pending: 2, reference_failed: 0 });
    const completed = result({
      correct_count: 2,
      reference_pending: 0,
      reference_failed: 0,
    });
    completed.items[1]!.reference_grade = grade({
      status: "completed",
      score: 3,
      reason: "基本正确。",
    });
    completed.items[2]!.reference_grade = grade({
      status: "completed",
      score: 4,
      reason: "思路正确。",
    });
    vi.mocked(exercisesApi.getExerciseResult)
      .mockResolvedValueOnce(failed)
      .mockResolvedValueOnce(completed);
    vi.mocked(exercisesApi.retryReferenceGrades).mockResolvedValueOnce({
      retried: 2,
      reference_pending: 2,
      reference_failed: 0,
    });

    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find(".reference-progress-card").text()).toContain(
      "有 2 道主观题参考评分失败",
    );
    expect(wrapper.findAll(".reference-grade-detail .form-notice")).toHaveLength(2);

    const retryButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "重试 AI 参考评分")!;
    await retryButton.trigger("click");
    await flushPromises();

    expect(exercisesApi.retryReferenceGrades).toHaveBeenCalledWith("exercise-1");
    expect(exercisesApi.getExerciseResult).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain("AI 参考评分 3 / 5");
    expect(wrapper.find(".reference-progress-card").exists()).toBe(false);
    wrapper.unmount();
  });

  it("重试失败时展示错误信息", async () => {
    const failed = result({ reference_pending: 0, reference_failed: 1 });
    failed.items[1]!.reference_grade = grade({ status: "failed" });
    failed.items[2]!.reference_grade = grade({ status: "completed", score: 4 });
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue(failed);
    vi.mocked(exercisesApi.retryReferenceGrades).mockRejectedValueOnce(
      new ApiError(429, "RATE_LIMITED", "操作过于频繁，请稍后再试"),
    );

    const wrapper = mountView();
    await flushPromises();
    const retryButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "重试 AI 参考评分")!;
    await retryButton.trigger("click");
    await flushPromises();

    expect(wrapper.find('[role="alert"].form-notice').text()).toContain(
      "操作过于频繁",
    );
    wrapper.unmount();
  });

  it("未作答的主观题不显示参考评分且按错题统计", async () => {
    const unanswered = result({
      correct_count: 0,
      total: 1,
      reference_pending: 0,
      reference_failed: 0,
      items: [
        {
          ...result().items[1]!,
          submitted_answer: { keys: [], judge_value: null, blanks: [], text: null },
          reference_grade: grade({ status: "unanswered" }),
        },
      ],
    });
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue(unanswered);

    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.text()).toContain("未作答，未生成 AI 参考评分。");
    expect(wrapper.find(".result-item--wrong").exists()).toBe(true);
    expect(wrapper.find(".reference-progress-card").exists()).toBe(false);
    expect(wrapper.find(".result-ring strong").text()).toBe("0%");
    wrapper.unmount();
  });

  it("刷新结果后丢弃更早的轮询响应", async () => {
    let resolveStale: (value: ExerciseResult) => void = () => {};
    const stale = new Promise<ExerciseResult>((resolve) => {
      resolveStale = resolve;
    });
    const completed = result({
      correct_count: 2,
      reference_pending: 0,
      reference_failed: 0,
    });
    completed.items[1]!.reference_grade = grade({ status: "completed", score: 5 });
    completed.items[2]!.reference_grade = grade({ status: "completed", score: 4 });
    vi.mocked(exercisesApi.getExerciseResult)
      .mockResolvedValueOnce(result())
      .mockReturnValueOnce(stale)
      .mockResolvedValueOnce(completed);

    const wrapper = mountView();
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1500);

    const refresh = wrapper
      .findAll("button")
      .find((button) => button.text() === "刷新结果")!;
    await refresh.trigger("click");
    await flushPromises();
    expect(wrapper.find(".reference-progress-card").exists()).toBe(false);

    resolveStale(result({ correct_count: 1, reference_pending: 1 }));
    await flushPromises();

    expect(wrapper.find(".reference-progress-card").exists()).toBe(false);
    expect(wrapper.text()).toContain("AI 参考评分 5 / 5");
    wrapper.unmount();
  });

  it("卸载后停止轮询", async () => {
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue(result());
    const wrapper = mountView();
    await flushPromises();
    expect(exercisesApi.getExerciseResult).toHaveBeenCalledTimes(1);

    wrapper.unmount();
    await vi.advanceTimersByTimeAsync(6000);
    await flushPromises();

    expect(exercisesApi.getExerciseResult).toHaveBeenCalledTimes(1);
  });
});
