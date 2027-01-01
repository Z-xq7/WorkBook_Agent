import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { createMemoryHistory, createRouter } from "vue-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import type { AttributionResult } from "@/api/attribution";
import type {
  ReviewItem,
  ReviewResult,
  WrongQuestion,
} from "@/api/wrongReview";
import { usePetStore } from "@/stores/pagePet";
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

vi.mock("@/api/workbookExports", () => ({
  createWrongQuestionsExport: vi.fn(),
}));

import { createWrongQuestionsExport } from "@/api/workbookExports";

vi.mock("@/api/tutor", () => ({
  getQuestionTutor: vi.fn(),
  requestQuestionHint: vi.fn(),
  askQuestionTutor: vi.fn(),
}));

import { getQuestionTutor } from "@/api/tutor";
import type { TutorState } from "@/api/tutor";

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
  exercise_id: "exercise-wrong",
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

async function mountView(initialPath = "/wrong") {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/wrong", name: "wrong-review", component: { template: "<div />" } },
      { path: "/generate", name: "generate", component: { template: "<div />" } },
      { path: "/workbooks", name: "workbooks", component: { template: "<div />" } },
    ],
  });
  await router.push(initialPath);
  await router.isReady();
  const wrapper = mount(WrongReviewView, {
    global: { plugins: [router] },
  });
  return { wrapper, router };
}

async function confirmDialog(): Promise<void> {
  await flushPromises();
  const button = document.body.querySelector<HTMLButtonElement>(
    ".confirm-dialog__confirm",
  );
  if (!button) throw new Error("确认弹窗未打开");
  button.click();
  await flushPromises();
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

  it("判分后误选项使用红色错误态，正确项使用绿色正确态，不再保留选中蓝", async () => {
    const singleReview: ReviewItem = {
      ...multipleReview,
      plan_id: "plan-single",
      question_id: "question-single",
      type: "single_choice",
      stem: "下列哪个是循环关键字？",
      options: [
        { key: "A", text: "loop" },
        { key: "B", text: "for" },
      ],
    };
    vi.mocked(todayReviews).mockResolvedValue({ items: [singleReview] });
    vi.mocked(finishReview).mockResolvedValue({
      ...reviewResult,
      plan_id: "plan-single",
      is_correct: false,
      score: 0,
      correct_answer: { correct_keys: ["B"] },
    });
    const { wrapper } = await mountView();
    await flushPromises();
    await wrapper.get("#today-review-tab").trigger("click");
    await flushPromises();

    const radios = wrapper.findAll<HTMLInputElement>('input[type="radio"]');
    await radios[0]!.setValue(true);
    const options = () => wrapper.findAll(".exercise-option");
    expect(options()[0]!.classes()).toContain("selected");
    expect(options()[0]!.find(".exercise-option__state").exists()).toBe(true);

    const submit = wrapper
      .findAll("button")
      .find((button) => button.text() === "提交复习")!;
    await submit.trigger("click");
    await flushPromises();

    expect(options()[0]!.classes()).toContain("exercise-option--wrong");
    expect(options()[0]!.classes()).not.toContain("selected");
    expect(options()[0]!.find(".exercise-option__state").classes()).toContain(
      "exercise-option__state--wrong",
    );
    expect(options()[1]!.classes()).toContain("exercise-option--correct");
    expect(options()[1]!.classes()).not.toContain("selected");
    expect(options()[1]!.find(".exercise-option__state").classes()).toContain(
      "exercise-option__state--correct",
    );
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
    const { wrapper } = await mountView();
    await flushPromises();

    expect(wrapper.get(".wrong-list-item").classes()).toContain(
      "wrong-list-item--unavailable",
    );
    expect(wrapper.get(".wrong-card").classes()).toContain("wrong-card--unavailable");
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
    expect(document.body.querySelector(".confirm-dialog")?.textContent).toContain(
      "移出后该题不再进入复习计划",
    );
    await confirmDialog();
    expect(wrapper.get('[role="alert"]').text()).toContain("移除失败");
  });

  it("桌面分栏：左侧紧凑列表定位，右侧展示选中错题的完整详情", async () => {
    vi.mocked(listWrong).mockResolvedValue({
      items: [
        wrongItem,
        {
          ...wrongItem,
          id: "wrong-2",
          question_id: "question-2",
          stem: "第二道错题的题干",
          wrong_count: 5,
          status: "mastered",
        },
      ],
      total: 2,
      page: 1,
      size: 20,
    });
    const { wrapper } = await mountView();
    await flushPromises();

    const items = wrapper.findAll(".wrong-list-item");
    expect(items).toHaveLength(2);
    expect(items[0]!.classes()).toContain("wrong-list-item--selected");
    expect(items[1]!.text()).toContain("第二道错题的题干");
    expect(items[1]!.text()).toContain("错 5 次");
    expect(items[1]!.text()).toContain("已掌握");
    expect(wrapper.findAll(".wrong-card")).toHaveLength(1);
    expect(wrapper.get(".wrong-card__stem").text()).toContain(wrongItem.stem);

    await items[1]!.trigger("click");
    await flushPromises();

    expect(items[1]!.classes()).toContain("wrong-list-item--selected");
    expect(items[0]!.classes()).not.toContain("wrong-list-item--selected");
    expect(wrapper.findAll(".wrong-card")).toHaveLength(1);
    expect(wrapper.get(".wrong-card__stem").text()).toContain("第二道错题的题干");
    expect(wrapper.text()).toContain("已连续复习答对 0 / 2 次");
    wrapper.unmount();
  });

  it("今日复习数量加载失败时仍可浏览错题本", async () => {
    vi.mocked(todayReviews).mockRejectedValue(
      new ApiError(503, "REQUEST_FAILED", "今日复习暂时不可用"),
    );
    const { wrapper } = await mountView();
    await flushPromises();

    expect(wrapper.findAll(".wrong-card")[0]!.text()).toContain(wrongItem.stem);
    expect(
      wrapper.findAll(".wrong-card")[0]!.find(".question-stem").exists(),
    ).toBe(true);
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

    expect(wrapper.text()).toContain(
      "提交后由 AI 参考评分（0—5 分，≥3 分达标），非教师评分；评分按折算权重计入掌握度，可在个人设置关闭。",
    );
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
    expect(wrapper.text()).toContain(
      "评分口径：0—5 分，≥3 分视为达标；要点按语义相似度判定是否命中，仅作改进参考。",
    );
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

function makeWrong(
  id: string,
  overrides: Partial<WrongQuestion> = {},
): WrongQuestion {
  return {
    ...wrongItem,
    id,
    question_id: `question-${id}`,
    stem: `错题 ${id}`,
    ...overrides,
  };
}

describe("错题勾选与导出", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(todayReviews).mockResolvedValue({ items: [] });
    vi.mocked(listWrong).mockResolvedValue({
      items: [makeWrong("wrong-1"), makeWrong("wrong-2")],
      total: 2,
      page: 1,
      size: 20,
    });
    vi.mocked(removeWrong).mockResolvedValue({
      id: "wrong-1",
      status: "removed",
    });
    vi.mocked(createWrongQuestionsExport).mockResolvedValue({
      workbook_id: "workbook-1",
      task_id: "task-1",
    });
  });

  function exportButton(wrapper: Awaited<ReturnType<typeof mountView>>["wrapper"]) {
    return wrapper
      .findAll("button")
      .find((button) => button.text().startsWith("导出所选错题"))!;
  }

  it("默认仅勾选 PDF，勾选后导出所选错题并跳转导出记录", async () => {
    const { wrapper, router } = await mountView();
    await flushPromises();
    const docx = wrapper.find('input[name="wrong_export_docx"]');
    const pdf = wrapper.find('input[name="wrong_export_pdf"]');
    const markdown = wrapper.find('input[name="wrong_export_markdown"]');
    expect((docx.element as HTMLInputElement).checked).toBe(false);
    expect((pdf.element as HTMLInputElement).checked).toBe(true);
    expect((markdown.element as HTMLInputElement).checked).toBe(false);
    expect(exportButton(wrapper).attributes("disabled")).toBeDefined();
    expect(wrapper.text()).toContain("已选 0 题");

    const checkboxes = wrapper.findAll(".wrong-select input");
    expect(checkboxes).toHaveLength(2);
    await checkboxes[0]!.setValue(true);
    expect(wrapper.text()).toContain("已选 1 题");
    expect(exportButton(wrapper).text()).toBe("导出所选错题（1）");
    expect(exportButton(wrapper).attributes("disabled")).toBeUndefined();

    await exportButton(wrapper).trigger("click");
    await flushPromises();
    expect(createWrongQuestionsExport).toHaveBeenCalledWith(
      ["wrong-1"],
      ["pdf"],
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
    expect(router.currentRoute.value.path).toBe("/workbooks");
  });

  it("支持选择 Markdown 或 Word，格式全不选时禁用并提示", async () => {
    const { wrapper } = await mountView();
    await flushPromises();
    await wrapper.findAll(".wrong-select input")[0]!.setValue(true);
    await wrapper.find('input[name="wrong_export_pdf"]').setValue(false);
    expect(wrapper.text()).toContain("请至少选择一种导出格式。");
    expect(exportButton(wrapper).attributes("disabled")).toBeDefined();

    await wrapper.find('input[name="wrong_export_docx"]').setValue(true);
    await wrapper.find('input[name="wrong_export_markdown"]').setValue(true);
    expect(wrapper.text()).not.toContain("请至少选择一种导出格式。");
    await exportButton(wrapper).trigger("click");
    await flushPromises();
    expect(createWrongQuestionsExport).toHaveBeenCalledWith(
      ["wrong-1"],
      ["docx", "markdown"],
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
  });

  it("全选本页与清空选择，应用筛选、切换标签页和移除错题后清空选择", async () => {
    const { wrapper } = await mountView();
    await flushPromises();
    const selectPage = () =>
      wrapper.findAll("button").find((button) =>
        ["全选本页", "取消全选本页"].includes(button.text()),
      )!;
    await selectPage().trigger("click");
    expect(wrapper.text()).toContain("已选 2 题");
    expect(selectPage().text()).toBe("取消全选本页");
    await selectPage().trigger("click");
    expect(wrapper.text()).toContain("已选 0 题");

    await wrapper.findAll(".wrong-select input")[0]!.setValue(true);
    await wrapper.findAll("button").find((button) => button.text() === "清空选择")!.trigger("click");
    expect(wrapper.text()).toContain("已选 0 题");

    await wrapper.findAll(".wrong-select input")[0]!.setValue(true);
    await wrapper.get("form.wrong-filters").trigger("submit");
    await flushPromises();
    expect(wrapper.text()).toContain("已选 0 题");

    await wrapper.findAll(".wrong-select input")[0]!.setValue(true);
    await wrapper.get("#today-review-tab").trigger("click");
    await flushPromises();
    expect(wrapper.find(".wrong-export-panel").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("导出所选错题");
    await wrapper.get("#wrong-tab").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("已选 0 题");

    await wrapper.findAll(".wrong-select input")[0]!.setValue(true);
    expect(wrapper.text()).toContain("已选 1 题");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "移出错题本")!
      .trigger("click");
    await confirmDialog();
    expect(removeWrong).toHaveBeenCalledWith("wrong-1");
    expect(wrapper.text()).toContain("已选 0 题");
  });

  it("跨分页保留选择并在当前页全选时去重", async () => {
    const pageOne = Array.from({ length: 20 }, (_, index) => makeWrong(`wrong-${index + 1}`));
    const pageTwo = [makeWrong("wrong-21"), makeWrong("wrong-22")];
    vi.mocked(listWrong)
      .mockResolvedValueOnce({ items: pageOne, total: 22, page: 1, size: 20 })
      .mockResolvedValueOnce({ items: pageTwo, total: 22, page: 2, size: 20 });
    const { wrapper } = await mountView();
    await flushPromises();
    await wrapper.findAll(".wrong-select input")[0]!.setValue(true);
    expect(wrapper.text()).toContain("已选 1 题");
    await wrapper.findAll("button").find((button) => button.text() === "下一页")!.trigger("click");
    await flushPromises();
    expect(listWrong).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }));
    expect(wrapper.text()).toContain("已选 1 题");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "全选本页")!
      .trigger("click");
    expect(wrapper.text()).toContain("已选 3 题");
  });

  it("达到 200 题上限后禁用未选错题与全选本页", async () => {
    const pageOne = Array.from({ length: 200 }, (_, index) => makeWrong(`wrong-${index + 1}`));
    const pageTwo = [makeWrong("wrong-201")];
    vi.mocked(listWrong)
      .mockResolvedValueOnce({ items: pageOne, total: 201, page: 1, size: 20 })
      .mockResolvedValueOnce({ items: pageTwo, total: 201, page: 2, size: 20 });
    const { wrapper } = await mountView();
    await flushPromises();
    await wrapper.findAll("button").find((button) => button.text() === "全选本页")!.trigger("click");
    expect(wrapper.text()).toContain("已选 200 题");
    expect(wrapper.text()).toContain("一次最多导出 200 道错题。");
    await wrapper.findAll("button").find((button) => button.text() === "下一页")!.trigger("click");
    await flushPromises();
    const pageTwoCheckbox = wrapper.findAll(".wrong-select input")[0]!;
    expect(pageTwoCheckbox.attributes("disabled")).toBeDefined();
    const selectAll = wrapper
      .findAll("button")
      .find((button) => button.text() === "全选本页" || button.text() === "取消全选本页")!;
    expect(selectAll.attributes("disabled")).toBeDefined();
  });

  it("导出失败时保留同一幂等键，选择或格式变化后换新键", async () => {
    vi.mocked(createWrongQuestionsExport).mockRejectedValue(
      new ApiError(409, "EXPORT_ACTIVE_EXISTS", "已有进行中的导出任务"),
    );
    const { wrapper } = await mountView();
    await flushPromises();
    await wrapper.findAll(".wrong-select input")[0]!.setValue(true);
    await exportButton(wrapper).trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("已有进行中的导出任务");
    await exportButton(wrapper).trigger("click");
    await flushPromises();
    const calls = vi.mocked(createWrongQuestionsExport).mock.calls;
    expect(calls[1]?.[2]).toBe(calls[0]?.[2]);

    await wrapper.find('input[name="wrong_export_markdown"]').setValue(true);
    await exportButton(wrapper).trigger("click");
    await flushPromises();
    const afterFormat = vi.mocked(createWrongQuestionsExport).mock.calls[2];
    expect(afterFormat?.[1]).toEqual(["pdf", "markdown"]);
    expect(afterFormat?.[2]).not.toBe(calls[0]?.[2]);

    await wrapper.findAll(".wrong-select input")[1]!.setValue(true);
    await exportButton(wrapper).trigger("click");
    await flushPromises();
    const afterSelection = vi.mocked(createWrongQuestionsExport).mock.calls[3];
    expect(afterSelection?.[0]).toEqual(["wrong-1", "wrong-2"]);
    expect(afterSelection?.[2]).not.toBe(afterFormat?.[2]);
  });

  it("错题不存在时清空选择并重新加载当前页且保留错误提示", async () => {
    vi.mocked(createWrongQuestionsExport).mockRejectedValueOnce(
      new ApiError(404, "WRONG_QUESTION_NOT_FOUND", "错题不存在"),
    );
    const { wrapper } = await mountView();
    await flushPromises();
    await wrapper.findAll(".wrong-select input")[0]!.setValue(true);
    await exportButton(wrapper).trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("错题不存在");
    expect(wrapper.text()).toContain("已选 0 题");
    expect(listWrong).toHaveBeenCalledTimes(2);
    expect(exportButton(wrapper).attributes("disabled")).toBeDefined();
  });
  it("带 tab=today 查询参数时默认进入今日复习并同步错题本数量", async () => {
    mockWrongPage(3);
    vi.mocked(todayReviews).mockResolvedValue({ items: [multipleReview] });
    const { wrapper } = await mountView("/wrong?tab=today");
    await flushPromises();
    expect(wrapper.get("#today-review-tab").attributes("aria-selected")).toBe("true");
    expect(wrapper.get("#wrong-tab").attributes("aria-selected")).toBe("false");
    expect(listWrong).toHaveBeenCalled();
    expect(wrapper.find(".wrong-review-hero__stats").text()).toContain("3");
    expect(wrapper.find("#wrong-tab").text()).toContain("3");
    expect(wrapper.text()).toContain(multipleReview.stem);
    wrapper.unmount();
  });

  it("今日复习标签下错题本数量加载失败不阻塞复习且计数显示占位", async () => {
    vi.mocked(todayReviews).mockResolvedValue({ items: [multipleReview] });
    vi.mocked(listWrong).mockRejectedValue(new Error("down"));
    const { wrapper } = await mountView("/wrong?tab=today");
    await flushPromises();
    expect(wrapper.get("#today-review-tab").attributes("aria-selected")).toBe("true");
    const heroStats = wrapper.find(".wrong-review-hero__stats").text();
    expect(heroStats).toContain("—");
    expect(heroStats).not.toContain("0");
    expect(wrapper.find("#wrong-tab").text()).toContain("—");
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.text()).toContain(multipleReview.stem);
    wrapper.unmount();
  });

  it("路由查询参数切换到 tab=today 时切换到今日复习", async () => {
    vi.mocked(todayReviews).mockResolvedValue({ items: [multipleReview] });
    const { wrapper, router } = await mountView("/wrong");
    await flushPromises();
    expect(wrapper.get("#wrong-tab").attributes("aria-selected")).toBe("true");
    await router.push("/wrong?tab=today");
    await flushPromises();
    expect(wrapper.get("#today-review-tab").attributes("aria-selected")).toBe("true");
    expect(wrapper.text()).toContain(multipleReview.stem);
    wrapper.unmount();
  });
});


function tutorHintState(questionId: string): TutorState {
  return {
    exercise_id: "exercise-wrong",
    question_id: questionId,
    mode: "hint",
    mode_label: "渐进提示",
    unlocked_level: 0,
    max_level: 3,
    next_hint_level: 1,
    can_request_hint: true,
    can_request_explain: false,
    hints: [],
    explain: null,
    followups: [],
    followup_used: 0,
    followup_limit: 5,
    usage: { used: 0, limit: 10, remaining: 10 },
    can_ask: false,
    ai_notice: "内容由 AI 生成，仅用于学习参考。",
  };
}

describe("错题页题内提示入口", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    mockWrongPage();
    vi.mocked(todayReviews).mockResolvedValue({ items: [] });
    vi.mocked(getQuestionTutor).mockImplementation(async (_exerciseId, questionId) =>
      tutorHintState(questionId),
    );
  });

  it("错题卡片挂载题内提示并携带该错题所属练习", async () => {
    const { wrapper } = await mountView();
    await flushPromises();
    const card = wrapper.find(".wrong-card");
    const toggle = card.find(".question-tutor__toggle");
    expect(toggle.exists()).toBe(true);
    await toggle.trigger("click");
    await flushPromises();

    expect(getQuestionTutor).toHaveBeenCalledWith("exercise-wrong", "question-1");
    expect(card.find(".question-tutor__panel").text()).toContain(
      "未提交练习仅提供渐进提示",
    );
    wrapper.unmount();
  });

  it("题目已下架的错题不挂载题内提示", async () => {
    mockWrongPage(1);
    vi.mocked(listWrong).mockResolvedValue({
      items: [{ ...wrongItem, question_available: false }],
      total: 1,
      page: 1,
      size: 20,
    });
    const { wrapper } = await mountView();
    await flushPromises();
    expect(wrapper.find(".question-tutor").exists()).toBe(false);
    wrapper.unmount();
  });

  it("今日复习提交前不挂载，提交后使用结果练习标识挂载", async () => {
    vi.mocked(todayReviews).mockResolvedValue({ items: [multipleReview] });
    vi.mocked(finishReview).mockResolvedValue(reviewResult);
    const { wrapper } = await mountView();
    await flushPromises();
    await wrapper.get("#today-review-tab").trigger("click");
    await flushPromises();
    expect(wrapper.find(".question-tutor").exists()).toBe(false);

    const checkboxes = wrapper.findAll<HTMLInputElement>('input[type="checkbox"]');
    await checkboxes[0]!.setValue(true);
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "提交复习")!
      .trigger("click");
    await flushPromises();

    const result = wrapper.find(".review-result");
    expect(result.exists()).toBe(true);
    const toggle = result.find(".question-tutor__toggle");
    expect(toggle.exists()).toBe(true);
    await toggle.trigger("click");
    await flushPromises();
    expect(getQuestionTutor).toHaveBeenCalledWith(
      "exercise-review-1",
      "question-1",
    );
    wrapper.unmount();
  });
});


describe("错题页问页页上下文", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    mockWrongPage(1);
    vi.mocked(todayReviews).mockResolvedValue({ items: [] });
  });

  it("选中错题时提供“分析这道题为什么错”上下文，离开页面清空", async () => {
    setActivePinia(createPinia());
    const { wrapper } = await mountView("/wrong");
    await flushPromises();
    const pet = usePetStore();
    expect(pet.askContext?.label).toBe("分析这道题为什么错");
    expect(pet.askContext?.prompt).toContain("请帮我分析这道错题为什么错");
    expect(pet.askContext?.prompt).toContain("题型：单选题");
    expect(pet.askContext?.prompt).toContain(wrongItem.stem.slice(0, 10));
    expect(pet.askContext?.prompt).toContain("正确答案：");
    wrapper.unmount();
    expect(pet.askContext).toBeNull();
  });
});
