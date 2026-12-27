import { flushPromises, mount } from "@vue/test-utils";
import { createMemoryHistory, createRouter } from "vue-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import type { AttributionResult } from "@/api/attribution";
import type {
  ReviewItem,
  ReviewResult,
  WrongQuestion,
} from "@/api/wrongReview";
import WrongReviewView from "./WrongReviewView.vue";

vi.mock("@/api/wrongReview", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/wrongReview")>();
  return {
    ...original,
    listWrong: vi.fn(),
    setFavorite: vi.fn(),
    removeWrong: vi.fn(),
    updateWrongCause: vi.fn(),
    todayReviews: vi.fn(),
    finishReview: vi.fn(),
    createVariants: vi.fn(),
    diagnoseWrong: vi.fn(),
  };
});

import {
  createVariants,
  diagnoseWrong,
  finishReview,
  listWrong,
  removeWrong,
  setFavorite,
  todayReviews,
  updateWrongCause,
} from "@/api/wrongReview";

const attributionFixture: AttributionResult = {
  version: 1,
  conclusion: "self_weak",
  suspect_kp_id: null,
  current_kp_id: "point-1",
  bloom_level: "understand",
  thresholds: { intervention: 0.6, attribution: 0.4 },
  reason: "当前掌握度需要干预，应优先补当前考点。",
  computed_at: "2026-12-15T08:00:00+00:00",
  evidence: [],
};

const wrongItem: WrongQuestion = {
  id: "wrong-1",
  question_id: "question-1",
  type: "single_choice",
  stem: "闭包中的自由变量在何时绑定？",
  options: [
    { key: "A", text: "函数定义时" },
    { key: "B", text: "函数调用时" },
    { key: "C", text: "模块导入时" },
    { key: "D", text: "程序退出时" },
  ],
  correct_answer: { correct_keys: ["B"] },
  analysis: "闭包捕获的是变量本身，而不是定义时的值。",
  last_submitted_answer: {
    keys: ["A"],
    judge_value: null,
    blanks: [],
    text: null,
  },
  attribution: attributionFixture,
  knowledge_point_codes: ["loops.break"],
  wrong_count: 2,
  error_cause: "concept",
  interval_round: 0,
  consecutive_correct: 0,
  status: "active",
  is_favorite: false,
  question_available: true,
  last_wrong_at: "2026-12-15T09:30:00+00:00",
};

const multipleReview: ReviewItem = {
  plan_id: "plan-multiple",
  round: 1,
  due_date: "2026-12-15",
  wrong_id: "wrong-1",
  question_id: "question-1",
  type: "multiple_choice",
  stem: "下列哪些表达式会短路求值？",
  options: [
    { key: "A", text: "A and B" },
    { key: "B", text: "A or B" },
    { key: "C", text: "A + B" },
    { key: "D", text: "A * B" },
  ],
  blank_count: 1,
  difficulty: "basic",
  bloom_level: "understand",
  knowledge_point_codes: ["loops.break"],
};

const reviewResult: ReviewResult = {
  plan_id: "plan-multiple",
  exercise_id: "exercise-review-1",
  is_correct: true,
  score: 1,
  analysis: "逻辑运算符按左到右求值，并可能跳过右侧表达式。",
  correct_answer: { correct_keys: ["A", "B"] },
  mastery_changes: [
    {
      knowledge_point_id: "point-1",
      knowledge_point_code: "loops.break",
      knowledge_point_name: "break 语句",
      bloom_level: "understand",
      before_value: 0.3,
      after_value: 0.654,
      window_rate: 1,
    },
  ],
  attribution: attributionFixture,
  wrong_status: "active",
  next_due_date: "2026-12-18",
  next_plan_id: "plan-next",
};

function mockWrongPage(total = 1) {
  vi.mocked(listWrong).mockResolvedValue({
    items: [wrongItem],
    total,
    page: 1,
    size: 20,
  });
}

async function mountView() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/wrong", name: "wrong-review", component: { template: "<div />" } },
      { path: "/generate", name: "generate", component: { template: "<div />" } },
    ],
  });
  await router.push("/wrong");
  await router.isReady();
  const wrapper = mount(WrongReviewView, {
    global: { plugins: [router] },
  });
  return { wrapper, router };
}

describe("错题复习页面", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    mockWrongPage();
    vi.mocked(todayReviews).mockResolvedValue({ items: [] });
    vi.mocked(setFavorite).mockResolvedValue({
      id: "wrong-1",
      is_favorite: true,
    });
    vi.mocked(removeWrong).mockResolvedValue({
      id: "wrong-1",
      status: "removed",
    });
    vi.mocked(updateWrongCause).mockResolvedValue({
      id: "wrong-1",
      error_cause: "method",
    });
    vi.mocked(createVariants).mockResolvedValue({
      task_id: "task-variant-1",
      exercise_id: "exercise-variant-1",
      status: "pending",
      queued: false,
      queue_position: null,
    });
    vi.mocked(diagnoseWrong).mockResolvedValue(attributionFixture);
  });

  it("按筛选条件查询并支持分页", async () => {
    mockWrongPage(41);
    const { wrapper } = await mountView();
    await flushPromises();

    await wrapper.get('input[aria-label="搜索错题"]').setValue("闭包");
    await wrapper.get('select[aria-label="错题状态"]').setValue("mastered");
    await wrapper.get('select[aria-label="错因筛选"]').setValue("calculation");
    await wrapper.get('select[aria-label="收藏筛选"]').setValue("favorite");
    await wrapper.get('input[aria-label="开始日期"]').setValue("2026-12-01");
    await wrapper.get('input[aria-label="结束日期"]').setValue("2026-12-15");
    await wrapper.get("form.wrong-filters").trigger("submit");

    expect(listWrong).toHaveBeenLastCalledWith({
      page: 1,
      size: 20,
      status: "mastered",
      error_cause: "calculation",
      from: "2026-12-01",
      to: "2026-12-15",
      search: "闭包",
      favorite: true,
    });
    vi.mocked(listWrong).mockResolvedValue({
      items: [],
      total: 41,
      page: 2,
      size: 20,
    });
    const next = wrapper.findAll("button").find((button) => button.text() === "下一页");
    await next!.trigger("click");
    expect(listWrong).toHaveBeenLastCalledWith(
      expect.objectContaining({ page: 2 }),
    );
  });

  it("提交多选后保留结果、阻止双击并在作答变化后轮换幂等键", async () => {
    vi.mocked(todayReviews).mockResolvedValue({ items: [multipleReview] });
    let rejectFirst: ((reason: unknown) => void) | undefined;
    vi.mocked(finishReview)
      .mockReturnValueOnce(
        new Promise((_, reject) => {
          rejectFirst = reject;
        }),
      )
      .mockResolvedValueOnce(reviewResult);
    const { wrapper } = await mountView();
    await flushPromises();
    await wrapper.get("#today-review-tab").trigger("click");
    await flushPromises();

    const checkboxes = wrapper.findAll<HTMLInputElement>('input[type="checkbox"]');
    await checkboxes[0]!.setValue(true);
    const submit = wrapper
      .findAll("button")
      .find((button) => button.text() === "提交复习")!;
    await submit.trigger("click");
    await submit.trigger("click");
    expect(finishReview).toHaveBeenCalledTimes(1);
    expect((submit.element as HTMLButtonElement).disabled).toBe(true);

    rejectFirst?.(new ApiError(503, "EMBEDDING_TRANSIENT_ERROR", "服务暂时不可用"));
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("服务暂时不可用");

    await checkboxes[1]!.setValue(true);
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "提交复习")!
      .trigger("click");
    await flushPromises();

    expect(finishReview).toHaveBeenCalledTimes(2);
    const firstKey = vi.mocked(finishReview).mock.calls[0]![1];
    const secondKey = vi.mocked(finishReview).mock.calls[1]![1];
    expect(secondKey).not.toBe(firstKey);
    expect(vi.mocked(finishReview).mock.calls[1]![2]).toEqual({
      keys: ["A", "B"],
      judge_value: null,
      blanks: [],
      text: null,
    });
    expect(wrapper.text()).toContain("回答正确");
    expect(wrapper.text()).toContain("正确答案：A、B");
    expect(wrapper.text()).toContain("逻辑运算符按左到右求值");
    expect(wrapper.text()).toContain("掌握度变化");
    expect(wrapper.text()).toContain("下一轮复习：2026-12-18");
    expect(wrapper.text()).toContain("当前考点薄弱");
    expect(wrapper.text()).toContain(multipleReview.stem);
  });

  it("判断题与填空题按题型渲染并提交各自答案", async () => {
    const judgeReview: ReviewItem = {
      ...multipleReview,
      plan_id: "plan-judge",
      type: "judge",
      stem: "while 循环条件为真时会持续执行循环体。",
      options: [
        { key: "正确", text: "" },
        { key: "错误", text: "" },
      ],
      blank_count: 1,
    };
    const fillReview: ReviewItem = {
      ...multipleReview,
      plan_id: "plan-fill",
      type: "fill_blank",
      stem: "range(1, 5) 生成的第 1 个数是____，最后 1 个数是____。",
      options: [],
      blank_count: 2,
    };
    vi.mocked(todayReviews).mockResolvedValue({
      items: [judgeReview, fillReview],
    });
    vi.mocked(finishReview).mockImplementation(async (planId) => ({
      ...reviewResult,
      plan_id: planId,
    }));
    const { wrapper } = await mountView();
    await flushPromises();
    await wrapper.get("#today-review-tab").trigger("click");
    await flushPromises();

    expect(wrapper.findAll('input[type="radio"]')).toHaveLength(2);
    const blanks = wrapper.findAll<HTMLInputElement>('input[aria-label^="第"]');
    expect(blanks).toHaveLength(2);
    await wrapper.findAll<HTMLInputElement>('input[type="radio"]')[0]!.setValue(true);
    const submitButtons = wrapper
      .findAll("button")
      .filter((button) => button.text() === "提交复习");
    await submitButtons[0]!.trigger("click");
    await flushPromises();
    expect(vi.mocked(finishReview).mock.calls[0]![2]).toMatchObject({
      keys: [],
      judge_value: true,
    });

    await blanks[0]!.setValue("1");
    await blanks[1]!.setValue("4");
    await submitButtons[1]!.trigger("click");
    await flushPromises();
    expect(vi.mocked(finishReview).mock.calls[1]![2]).toMatchObject({
      blanks: ["1", "4"],
    });
  });

  it("收藏、修改错因与移除失败时显示错误且下架题置灰", async () => {
    vi.mocked(listWrong).mockResolvedValue({
      items: [{ ...wrongItem, question_available: false }],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(setFavorite).mockRejectedValue(
      new ApiError(503, "REQUEST_FAILED", "收藏保存失败"),
    );
    vi.mocked(updateWrongCause).mockRejectedValue(
      new ApiError(503, "REQUEST_FAILED", "错因保存失败"),
    );
    vi.mocked(removeWrong).mockRejectedValue(
      new ApiError(503, "REQUEST_FAILED", "移除失败"),
    );
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { wrapper } = await mountView();
    await flushPromises();

    expect(wrapper.get("article").classes()).toContain("wrong-card--unavailable");
    expect(wrapper.text()).toContain("题目已下架");
    await wrapper.findAll("button").find((button) => button.text() === "收藏")!.trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("收藏保存失败");

    await wrapper.get('select[aria-label="修改错因"]').setValue("method");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("错因保存失败");

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "移出错题本")!
      .trigger("click");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("移除失败");
  });

  it("今日复习数量加载失败时仍可浏览错题本", async () => {
    vi.mocked(todayReviews).mockRejectedValue(
      new ApiError(503, "REQUEST_FAILED", "今日复习暂时不可用"),
    );
    const { wrapper } = await mountView();
    await flushPromises();

    expect(wrapper.findAll(".wrong-card")[0]!.text()).toContain(wrongItem.stem);
    expect(wrapper.get('[role="alert"]').text()).toContain("今日复习数量暂不可用");
  });

  it("客观题显示变式入口并在创建成功后跳转生成进度页", async () => {
    vi.mocked(listWrong).mockResolvedValue({
      items: [{ ...wrongItem, type: "judge" }],
      total: 1,
      page: 1,
      size: 20,
    });
    const { wrapper, router } = await mountView();
    await flushPromises();

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "生成变式练习")!
      .trigger("click");
    await wrapper.get('[aria-label="变式错因"]').setValue("method");
    await wrapper.get("form.variant-dialog__form").trigger("submit");
    await flushPromises();

    expect(createVariants).toHaveBeenCalledWith(
      "wrong-1",
      { error_cause: "method", count: 2 },
      expect.any(String),
    );
    expect(router.currentRoute.value.name).toBe("generate");
    expect(router.currentRoute.value.query.task).toBe("task-variant-1");
  });

  it.each([
    { type: "essay" as unknown as "short_answer", available: true },
    { type: "judge" as const, available: false },
  ])("不支持的题型或下架题不显示变式入口：$type/$available", async ({
    type,
    available,
  }) => {
    vi.mocked(listWrong).mockResolvedValue({
      items: [
        {
          ...wrongItem,
          type,
          question_available: available,
        },
      ],
      total: 1,
      page: 1,
      size: 20,
    });
    const { wrapper } = await mountView();
    await flushPromises();

    expect(
      wrapper.findAll("button").some((button) => button.text() === "生成变式练习"),
    ).toBe(false);
  });

  it("历史错题点击立即诊断后更新当前卡片且不重载整页", async () => {
    vi.mocked(listWrong).mockResolvedValue({
      items: [{ ...wrongItem, attribution: null }],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(diagnoseWrong).mockResolvedValue(attributionFixture);
    const { wrapper } = await mountView();
    await flushPromises();

    const diagnose = wrapper
      .findAll("button")
      .find((button) => button.text() === "立即诊断");
    await diagnose!.trigger("click");
    await flushPromises();

    expect(diagnoseWrong).toHaveBeenCalledWith("wrong-1");
    expect(wrapper.text()).toContain("当前考点薄弱");
    expect(listWrong).toHaveBeenCalledTimes(1);
  });

  it("筛选响应晚于诊断响应返回时仍保留诊断结果", async () => {
    vi.mocked(listWrong).mockResolvedValue({
      items: [{ ...wrongItem, attribution: null }],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(diagnoseWrong).mockResolvedValue(attributionFixture);
    const { wrapper } = await mountView();
    await flushPromises();

    let resolveFiltered: ((value: never) => void) | undefined;
    vi.mocked(listWrong).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveFiltered = resolve;
        }) as never,
    );
    await wrapper.get('input[aria-label="搜索错题"]').setValue("闭包");
    await wrapper.get("form.wrong-filters").trigger("submit");

    const diagnose = wrapper
      .findAll("button")
      .find((button) => button.text() === "立即诊断");
    await diagnose!.trigger("click");
    await flushPromises();

    resolveFiltered!({
      items: [{ ...wrongItem, attribution: null }],
      total: 1,
      page: 1,
      size: 20,
    } as never);
    await flushPromises();

    expect(listWrong).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain("当前考点薄弱");
    expect(wrapper.text()).not.toContain("尚未诊断");
  });

  it("历史错题诊断失败时保留尚未诊断并显示错误", async () => {
    vi.mocked(listWrong).mockResolvedValue({
      items: [{ ...wrongItem, attribution: null }],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(diagnoseWrong).mockRejectedValue(
      new ApiError(503, "REQUEST_FAILED", "错因诊断暂时不可用"),
    );
    const { wrapper } = await mountView();
    await flushPromises();

    const diagnose = wrapper
      .findAll("button")
      .find((button) => button.text() === "立即诊断");
    await diagnose!.trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("尚未诊断");
    expect(wrapper.get('[role="alert"]').text()).toContain("错因诊断暂时不可用");
  });
});

describe("错题复习参考评分题", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    mockWrongPage();
    vi.mocked(todayReviews).mockResolvedValue({ items: [] });
    vi.mocked(diagnoseWrong).mockResolvedValue(attributionFixture);
  });

  it("简答题与代码编写题按文本提交并展示 AI 参考评分", async () => {
    const shortReview: ReviewItem = {
      ...multipleReview,
      plan_id: "plan-short",
      wrong_id: "wrong-short",
      question_id: "question-short",
      type: "short_answer",
      stem: "说明 break 与 continue 的区别。",
      options: [],
      blank_count: 1,
    };
    const codingReview: ReviewItem = {
      ...multipleReview,
      plan_id: "plan-coding",
      wrong_id: "wrong-coding",
      question_id: "question-coding",
      type: "coding",
      stem: "编写函数 sum_even，返回列表中所有偶数之和。",
      options: [],
      blank_count: 1,
    };
    vi.mocked(todayReviews).mockResolvedValue({
      items: [shortReview, codingReview],
    });
    vi.mocked(finishReview).mockImplementation(async (planId) => {
      if (planId === "plan-short") {
        return {
          ...reviewResult,
          plan_id: planId,
          mastery_changes: [],
          correct_answer: {
            reference_points: ["break 结束整个循环", "continue 跳过本次循环剩余语句"],
            reference_answer: "break 结束整个循环；continue 跳过本次循环剩余语句。",
          },
          reference_grade: {
            status: "completed",
            score: 4,
            max_score: 5,
            pass_score: 3,
            points: [
              { text: "break 结束整个循环", hit: true, similarity: 0.91 },
              { text: "continue 跳过本次循环剩余语句", hit: false, similarity: 0.42 },
            ],
            reason: "要点覆盖较完整。",
            error: null,
            ai_notice: "AI 参考评分，非教师评分",
          },
        };
      }
      return {
        ...reviewResult,
        plan_id: planId,
        is_correct: false,
        score: 0.4,
        mastery_changes: [],
        correct_answer: {
          reference_points: ["遍历输入列表", "筛选偶数并求和"],
          reference_answer: "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)",
        },
        reference_grade: {
          status: "completed",
          score: 2,
          max_score: 5,
          pass_score: 3,
          points: [
            { text: "遍历输入列表", hit: true, similarity: 0.8 },
            { text: "筛选偶数并求和", hit: false, similarity: 0.3 },
          ],
          reason: "未处理空列表。",
          error: null,
          ai_notice: "AI 参考评分，非教师评分",
        },
      };
    });

    const { wrapper } = await mountView();
    await flushPromises();
    await wrapper.get("#today-review-tab").trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("提交后由 AI 给出参考评分，非教师评分。");
    const shortInput = wrapper.find(
      'textarea.exercise-text-answer[aria-label="简答题作答"]',
    );
    const codingInput = wrapper.find(
      'textarea.exercise-code-editor[aria-label="代码编写题作答"]',
    );
    expect(shortInput.exists()).toBe(true);
    expect(codingInput.exists()).toBe(true);
    await shortInput.setValue("break 结束整个循环，continue 跳过本次循环剩余语句。");
    await codingInput.setValue("def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)");

    const submitButtons = wrapper
      .findAll("button")
      .filter((button) => button.text() === "提交复习");
    expect(submitButtons).toHaveLength(2);
    await submitButtons[0]!.trigger("click");
    await submitButtons[1]!.trigger("click");
    await flushPromises();

    const shortCall = vi
      .mocked(finishReview)
      .mock.calls.find((call) => call[0] === "plan-short");
    const codingCall = vi
      .mocked(finishReview)
      .mock.calls.find((call) => call[0] === "plan-coding");
    expect(shortCall?.[2]).toEqual({
      keys: [],
      judge_value: null,
      blanks: [],
      text: "break 结束整个循环，continue 跳过本次循环剩余语句。",
    });
    expect(codingCall?.[2]).toEqual({
      keys: [],
      judge_value: null,
      blanks: [],
      text: "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)",
    });

    expect(wrapper.text()).toContain("AI 参考评分 4 / 5");
    expect(wrapper.text()).toContain("AI 参考评分 2 / 5");
    expect(wrapper.text()).toContain("要点覆盖较完整。");
    expect(wrapper.text()).toContain("未处理空列表。");
    expect(wrapper.text()).toContain("参考答案：");
    expect(wrapper.find(".reference-answer-text").text()).toContain(
      "break 结束整个循环；continue 跳过本次循环剩余语句。",
    );
    const codeBlock = wrapper.find("pre.result-code-block");
    expect(codeBlock.exists()).toBe(true);
    expect(codeBlock.text()).toContain("def sum_even(nums):");
    expect(
      wrapper.find('ol.reference-point-list[aria-label="参考答案要点"]').text(),
    ).toContain("break 结束整个循环");
    expect(wrapper.findAll(".reference-point-list li.is-hit")).toHaveLength(2);
    expect(wrapper.findAll(".reference-point-list li.is-miss")).toHaveLength(2);
    expect(wrapper.text()).not.toContain("掌握度变化");
  });

  it("简答题错题卡展示变式练习入口", async () => {
    vi.mocked(listWrong).mockResolvedValue({
      items: [
        {
          ...wrongItem,
          type: "short_answer",
          options: [],
          correct_answer: {
            reference_points: ["break 结束整个循环", "continue 跳过本次循环剩余语句"],
            reference_answer: "break 结束整个循环；continue 跳过本次循环剩余语句。",
          },
          last_submitted_answer: {
            keys: [],
            judge_value: null,
            blanks: [],
            text: "不知道",
          },
        },
      ],
      total: 1,
      page: 1,
      size: 20,
    });
    const { wrapper } = await mountView();
    await flushPromises();

    expect(
      wrapper.findAll("button").some((button) => button.text() === "生成变式练习"),
    ).toBe(true);
    const card = wrapper.find(".wrong-card");
    expect(card.find(".reference-point-list").text()).toContain(
      "break 结束整个循环",
    );
    expect(card.find(".reference-answer-text").text()).toContain(
      "break 结束整个循环；continue 跳过本次循环剩余语句。",
    );
  });
});
