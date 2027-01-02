import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as exercisesApi from "@/api/exercises";
import * as feedbackApi from "@/api/feedback";
import { ApiError } from "@/api/http";
import type { MyFeedbackPage } from "@/api/feedback";
import * as knowledgeApi from "@/api/knowledge";
import type { KnowledgePoint } from "@/api/knowledge";
import * as masteryApi from "@/api/mastery";
import type { LearningActivity, LearningReport, LearningTrendPoint } from "@/api/mastery";
import * as recommendationsApi from "@/api/recommendations";
import * as todayPlanApi from "@/api/todayPlan";
import type { TodayPlan } from "@/api/todayPlan";
import * as wrongReviewApi from "@/api/wrongReview";
import { useAuthStore } from "@/stores/auth";
import { usePetStore } from "@/stores/pagePet";
import { DEFAULT_PREFERENCES, useUserSettingsStore } from "@/stores/userSettings";
import StudentHomeView from "./StudentHomeView.vue";

vi.mock("@/api/feedback", () => ({
  listMyFeedbacks: vi.fn(),
  markAllFeedbacksRead: vi.fn(),
}));
vi.mock("@/api/exercises", () => ({
  listExercises: vi.fn(),
}));
vi.mock("@/api/mastery", () => ({
  getMasteryOverview: vi.fn(),
  getLearningReport: vi.fn(),
  getLearningActivity: vi.fn(),
}));
vi.mock("@/api/recommendations", () => ({
  getRecommendations: vi.fn(),
}));
vi.mock("@/api/knowledge", () => ({
  listTree: vi.fn(),
}));
vi.mock("@/api/wrongReview", () => ({
  todayReviews: vi.fn(),
}));
vi.mock("@/api/todayPlan", () => ({
  getTodayPlan: vi.fn(),
}));

const TREND_DATES = [
  "2026-12-24",
  "2026-12-25",
  "2026-12-26",
  "2026-12-27",
  "2026-12-28",
  "2026-12-29",
  "2026-12-30",
];

interface ReportOptions {
  daily?: number[];
  practiceDays?: number;
  totalAnswered?: number;
  streakDays?: number;
}

function trendPoints(daily: number[]): LearningTrendPoint[] {
  return daily.map((answered, index) => ({
    date: TREND_DATES[index]!,
    answered,
    correct: answered,
    correct_rate: answered > 0 ? 1 : null,
  }));
}

function makeReport(options: ReportOptions = {}): LearningReport {
  const daily = options.daily ?? [0, 0, 0, 0, 0, 0, 0];
  const points = trendPoints(daily);
  const windowAnswered = daily.reduce((sum, value) => sum + value, 0);
  const totalAnswered = options.totalAnswered ?? windowAnswered;
  const practiceDays = options.practiceDays ?? (windowAnswered > 0 ? 1 : 0);
  return {
    scope: {
      days: 7,
      window_start: TREND_DATES[0]!,
      window_end: TREND_DATES[6]!,
      subject: null,
    },
    summary: {
      practice_days: practiceDays,
      total_answered: totalAnswered,
      overall_correct_rate: totalAnswered > 0 ? 1 : null,
      window_answered: windowAnswered,
      window_correct_rate: windowAnswered > 0 ? 1 : null,
      today_answered: daily[6] ?? 0,
      streak_days: options.streakDays ?? (totalAnswered > 0 ? 1 : 0),
    },
    trend: { points },
    wrong_digestion: {
      active: 0,
      mastered: 0,
      removed: 0,
      total: 0,
      rate: null,
    },
    comparison: {
      current: {
        start: TREND_DATES[0]!,
        end: TREND_DATES[6]!,
        answered: windowAnswered,
        correct: windowAnswered,
        correct_rate: windowAnswered > 0 ? 1 : null,
        active_days: practiceDays,
      },
      previous: {
        start: TREND_DATES[0]!,
        end: TREND_DATES[0]!,
        answered: 0,
        correct: 0,
        correct_rate: null,
        active_days: 0,
      },
      mastery_delta: null,
      weak_points: { entered: [], exited: [] },
    },
    difficulty_calibration: {
      sample_count: 0,
      mean_abs_deviation: null,
      tiers: [
        {
          difficulty: "basic",
          label: "基础",
          target_rate: 0.85,
          actual_rate: null,
          deviation: null,
          answered: 0,
        },
        {
          difficulty: "intermediate",
          label: "提高",
          target_rate: 0.65,
          actual_rate: null,
          deviation: null,
          answered: 0,
        },
        {
          difficulty: "advanced",
          label: "进阶",
          target_rate: 0.45,
          actual_rate: null,
          deviation: null,
          answered: 0,
        },
      ],
    },
  };
}

function activityFixture(daily: number[] = [0, 0, 0, 0, 0, 0, 0]): LearningActivity {
  const days = TREND_DATES.map((date, index) => {
    const answered = daily[index] ?? 0;
    return {
      date,
      answered,
      correct_rate: answered > 0 ? 1 : null,
    };
  });
  const total = days.reduce((sum, day) => sum + day.answered, 0);
  return {
    start: days[0]!.date,
    end: days[days.length - 1]!.date,
    days,
    total_answered: total,
    active_days: days.filter((day) => day.answered > 0).length,
    streak_days: total > 0 ? 1 : 0,
  };
}

function resetLearningMocks(): void {
  vi.mocked(exercisesApi.listExercises).mockResolvedValue({
    items: [],
    total: 0,
    page: 1,
    size: 4,
  } as never);
  vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue({
    subjects: [],
  } as never);
  vi.mocked(knowledgeApi.listTree).mockResolvedValue({
    subjects: [],
    relations: [],
  });
  vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
    items: [],
  } as never);
  vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue({ items: [] } as never);
  vi.mocked(masteryApi.getLearningReport).mockResolvedValue(makeReport());
  vi.mocked(masteryApi.getLearningActivity).mockResolvedValue(activityFixture());
  vi.mocked(todayPlanApi.getTodayPlan).mockRejectedValue(new Error("offline"));
}

function page(unread = 1): MyFeedbackPage {
  return {
    items:
      unread > 0
        ? [
            {
              id: "feedback-1",
              question_id: "question-1",
              question_stem_preview: "循环题：break 的作用？",
              exercise_id: "exercise-1",
              feedback_type: "wrong_answer",
              feedback_type_label: "答案错误",
              description: "答案应为 B",
              status: "adopted",
              status_label: "已采纳",
              resolution_kind: "question_edit",
              resolution_label: "已修改题目",
              resolution_note: "已修正答案",
              created_at: "2026-12-25T09:00:00Z",
              resolved_at: "2026-12-25T10:00:00Z",
              read_at: null,
              unread: true,
            },
          ]
        : [],
    total: unread,
    page: 1,
    size: 3,
    unread_count: unread,
  };
}

function reviewItems(count: number) {
  return {
    items: Array.from({ length: count }, (_, index) => ({
      plan_id: `plan-${index + 1}`,
      round: 1,
      due_date: "2026-12-30",
      wrong_id: `wrong-${index + 1}`,
      question_id: `question-${index + 1}`,
      type: "single_choice",
      stem: `循环题：break 的作用 ${index + 1}？`,
      options: [],
      blank_count: 1,
      difficulty: "basic",
      bloom_level: "understand",
      knowledge_point_codes: ["loops.break"],
    })),
  } as never;
}

function recommendationItem(kpName = "break 语句") {
  return {
    kp_id: "kp-1",
    kp_name: kpName,
    kp_code: "loops.break",
    subject_id: "subject-1",
    subject_name: "Python 程序设计",
    chapter_id: "chapter-1",
    chapter_name: "循环结构",
    bloom_level: "understand",
    mastery: 0.25,
    recommended_path: "prerequisite",
    paths: [],
  };
}

function exerciseItem(overrides: Record<string, unknown> = {}) {
  return {
    id: "exercise-1",
    subject: { id: "subject-1", code: "py", name: "Python 程序设计" },
    source: "generation",
    status: "submitted",
    item_count: 4,
    answered_count: 4,
    correct_count: 3,
    started_at: "2026-12-25T08:00:00Z",
    submitted_at: "2026-12-25T08:10:00Z",
    ...overrides,
  };
}

async function mountHome() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/:pathMatch(.*)*", component: { template: "<div />" } }],
  });
  await router.push("/");
  await router.isReady();
  const wrapper = mount(StudentHomeView, {
    global: {
      plugins: [router],
      stubs: {
        RouterLink: {
          props: ["to"],
          template: "<a :data-to='to'><slot /></a>",
        },
      },
    },
  });
  return { wrapper, router };
}

function setSettings(overrides: {
  displayName?: string;
  preferences?: Partial<typeof DEFAULT_PREFERENCES>;
} = {}): void {
  const store = useUserSettingsStore();
  store.settings = {
    account: { login: "student@example.com", role: "student" },
    profile: {
      nickname: overrides.displayName ?? null,
      display_name: overrides.displayName ?? "student",
      gender: "unspecified",
      age: null,
      email: null,
      student_no: null,
    },
    preferences: {
      ...DEFAULT_PREFERENCES,
      ...overrides.preferences,
    },
    deletion: null,
  };
  store.loaded = true;
}

function baseBeforeEach(): void {
  setActivePinia(createPinia());
  useAuthStore().user = {
    id: "student-1",
    login: "student@example.com",
    role: "student",
  };
  vi.resetAllMocks();
  resetLearningMocks();
  vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(0));
}

afterEach(() => {
  vi.useRealTimers();
});

describe("学生首页今日任务卡", () => {
  beforeEach(baseBeforeEach);

  it("有进行中练习时主按钮继续作答并跳到作答页", async () => {
    setSettings();
    vi.mocked(exercisesApi.listExercises).mockResolvedValue({
      items: [
        exerciseItem({
          id: "exercise-ongoing",
          status: "ongoing",
          item_count: 5,
          answered_count: 3,
          correct_count: null,
          submitted_at: null,
        }),
      ],
      total: 1,
      page: 1,
      size: 50,
    } as never);
    const { wrapper, router } = await mountHome();
    await flushPromises();

    expect(wrapper.find(".home-task-card__reason").text()).toBe(
      "继续完成「Python 程序设计 · 智能生成」，还剩 2 题",
    );
    const cta = wrapper.find(".home-task-card__cta");
    expect(cta.text()).toBe("继续作答");
    await cta.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/exercises/exercise-ongoing");
  });

  it("无进行中练习但今日有到期错题时优先复习", async () => {
    setSettings();
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue(reviewItems(2));
    const { wrapper, router } = await mountHome();
    await flushPromises();

    expect(wrapper.find(".home-task-card__reason").text()).toBe(
      "今天有 2 道错题到期待复习，先巩固错题",
    );
    expect(wrapper.find(".home-task-stat--review dd").text()).toContain("2");
    const cta = wrapper.find(".home-task-card__cta");
    expect(cta.text()).toBe("开始错题复习");
    await cta.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/wrong?tab=today");
  });

  it("无到期错题但有薄弱点推荐时进入推荐页查看路径", async () => {
    setSettings();
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      items: [recommendationItem("函数参数")],
    } as never);
    const { wrapper, router } = await mountHome();
    await flushPromises();

    expect(wrapper.find(".home-task-card__reason").text()).toBe(
      "先补强薄弱考点「函数参数」",
    );
    expect(wrapper.find(".home-weak").text()).toContain("函数参数");
    expect(wrapper.find(".home-weak__meter").classes()).toContain(
      "mastery-tone--low",
    );
    expect(wrapper.find(".home-weak__pct").classes()).toContain(
      "mastery-tone--low",
    );
    await wrapper.find(".home-task-card__cta").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/recommendations");
  });

  it("没有推荐时主按钮落到智能出题", async () => {
    setSettings();
    const { wrapper, router } = await mountHome();
    await flushPromises();

    expect(wrapper.find(".home-task-card__reason").text()).toBe(
      "按你的学情生成一组新练习",
    );
    await wrapper.find(".home-task-card__cta").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/generate");
  });

  it("请求失败的来源自动跳过对应分支", async () => {
    setSettings();
    vi.mocked(wrongReviewApi.todayReviews).mockRejectedValue(new Error("down"));
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      items: [recommendationItem("函数参数")],
    } as never);
    let mounted = await mountHome();
    await flushPromises();
    expect(mounted.wrapper.find(".home-task-card__reason").text()).toBe(
      "先补强薄弱考点「函数参数」",
    );
    mounted.wrapper.unmount();

    resetLearningMocks();
    vi.mocked(exercisesApi.listExercises).mockRejectedValue(new Error("down"));
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue(reviewItems(1));
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      items: [recommendationItem("函数参数")],
    } as never);
    mounted = await mountHome();
    await flushPromises();
    expect(mounted.wrapper.find(".home-task-card__reason").text()).toBe(
      "按你的学情生成一组新练习",
    );
    expect(mounted.wrapper.find(".home-task-card__error").text()).toContain(
      "学习数据加载失败",
    );
    mounted.wrapper.unmount();
  });

  it("初始加载未完成时主按钮禁用并显示准备文案", async () => {
    setSettings();
    vi.mocked(exercisesApi.listExercises).mockReturnValue(
      new Promise(() => {}) as never,
    );
    const { wrapper } = await mountHome();
    await flushPromises();
    const cta = wrapper.find(".home-task-card__cta");
    expect(cta.attributes("disabled")).toBeDefined();
    expect(cta.text()).toBe("正在准备今日任务…");
    wrapper.unmount();
  });

  it("展示真实今日进度、达成徽标与连续打卡天数", async () => {
    setSettings({ displayName: "祥奇同学", preferences: { daily_goal: 10 } });
    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(
      makeReport({
        daily: [0, 0, 0, 0, 0, 0, 4],
        totalAnswered: 4,
        practiceDays: 2,
        streakDays: 3,
      }),
    );
    let mounted = await mountHome();
    await flushPromises();
    expect(mounted.wrapper.find("#student-home-title").text()).toContain("祥奇同学");
    expect(mounted.wrapper.find(".home-task-stat--goal dd").text()).toBe("4 / 10 题");
    expect(
      mounted.wrapper.find(".home-task-goal-bar").attributes("aria-valuenow"),
    ).toBe("4");
    expect(
      mounted.wrapper.find(".home-task-goal-bar").attributes("aria-valuemax"),
    ).toBe("10");
    expect(
      mounted.wrapper.find(".home-task-goal-bar i").attributes("style"),
    ).toContain("width: 40%");
    expect(mounted.wrapper.find(".home-task-goal-badge").exists()).toBe(false);
    expect(mounted.wrapper.find(".home-task-stat--streak dd").text()).toBe("3 天");
    mounted.wrapper.unmount();

    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(
      makeReport({
        daily: [0, 0, 0, 0, 0, 2, 10],
        totalAnswered: 12,
        practiceDays: 3,
        streakDays: 4,
      }),
    );
    mounted = await mountHome();
    await flushPromises();
    expect(mounted.wrapper.find(".home-task-stat--goal dd").text()).toBe("10 / 10 题");
    expect(
      mounted.wrapper.find(".home-task-goal-bar i").attributes("style"),
    ).toContain("width: 100%");
    expect(mounted.wrapper.find(".home-task-goal-badge").text()).toBe("今日目标已达成");
    expect(mounted.wrapper.find(".home-task-stat--streak dd").text()).toBe("4 天");
    mounted.wrapper.unmount();
  });

  it("偏好未加载时连续打卡显示占位且不展示达成徽标", async () => {
    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(
      makeReport({
        daily: [0, 0, 0, 0, 0, 0, 20],
        totalAnswered: 20,
        practiceDays: 1,
        streakDays: 1,
      }),
    );
    const { wrapper } = await mountHome();
    await flushPromises();
    expect(wrapper.find(".home-task-stat--streak dd").text()).toBe("—");
    expect(wrapper.find(".home-task-goal-badge").exists()).toBe(false);
    expect(wrapper.find(".home-task-stat--goal dd").text()).toBe("20 / 15 题");
    wrapper.unmount();
  });

  it("待复习加载失败显示占位并在卡片底部提供重试", async () => {
    setSettings();
    vi.mocked(wrongReviewApi.todayReviews).mockRejectedValue(new Error("down"));
    const { wrapper } = await mountHome();
    await flushPromises();
    expect(wrapper.find(".home-task-stat--review dd").text()).toBe("—");
    expect(wrapper.find(".home-task-card__error").text()).toContain("学习数据加载失败");
    wrapper.unmount();
  });
});

describe("学生首页学习热力卡", () => {
  beforeEach(() => {
    baseBeforeEach();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-30T04:00:00Z"));
  });

  it("把今日已答与待复习数量发布给桌宠挂牌", async () => {
    setSettings();
    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(
      makeReport({ daily: [0, 0, 0, 0, 0, 0, 6] }),
    );
    vi.mocked(masteryApi.getLearningActivity).mockResolvedValue(
      activityFixture([0, 0, 0, 0, 0, 0, 6]),
    );
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue({
      items: [{ plan_id: "plan-1" }, { plan_id: "plan-2" }],
    } as never);
    const { wrapper } = await mountHome();
    await flushPromises();
    const pet = usePetStore();
    expect(pet.todayAnswered).toBe(6);
    expect(pet.todayReviewCount).toBe(2);
    wrapper.unmount();
  });

  it("三段并列：近 16 周热力、近 7 天作答与正确率、本周打卡", async () => {
    setSettings();
    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(
      makeReport({
        daily: [0, 1, 2, 5, 0, 0, 10],
        totalAnswered: 18,
        practiceDays: 4,
        streakDays: 2,
      }),
    );
    vi.mocked(masteryApi.getLearningActivity).mockResolvedValue(
      activityFixture([0, 1, 2, 5, 0, 0, 10]),
    );
    const { wrapper, router } = await mountHome();
    await flushPromises();
    expect(masteryApi.getLearningReport).toHaveBeenCalledWith(7);
    expect(wrapper.find(".home-week__icon svg").exists()).toBe(true);
    expect(wrapper.find(".home-week__heading p").exists()).toBe(false);

    // 三段顺序：热力 → 近 7 天趋势 → 本周打卡。
    const blocks = wrapper.findAll(".home-week__block");
    expect(
      blocks.map((block) =>
        block.classes().find((name) => name.startsWith("home-week__block--")),
      ),
    ).toEqual([
      "home-week__block--heat",
      "home-week__block--trend",
      "home-week__block--checkin",
    ]);

    // 近 16 周热力：格子随段宽 14px，点击仍下钻练习记录日期。
    expect(
      wrapper.find(".home-week__block--heat .home-week__block-meta").text(),
    ).toBe("共作答 18 题");
    const heatmap = wrapper.find(".home-week-heatmap .activity-heatmap");
    expect(heatmap.exists()).toBe(true);
    expect(heatmap.attributes("role")).toBe("group");
    expect(heatmap.attributes("aria-label")).toContain("近 16 周每日作答热力图");
    expect(heatmap.attributes("aria-label")).toContain("共作答 18 题");
    expect(heatmap.find(".activity-heatmap__legend").exists()).toBe(true);
    const cells = wrapper.findAll(
      ".home-week-heatmap .activity-heatmap__cell[data-date]",
    );
    expect(cells.map((cell) => cell.attributes("data-answered"))).toEqual([
      "0",
      "1",
      "2",
      "5",
      "0",
      "0",
      "10",
    ]);
    expect(cells[6]!.classes()).toContain("activity-heatmap__cell--level-3");
    expect(cells[0]!.classes()).toContain("activity-heatmap__cell--level-0");
    const lastCell = wrapper.find(
      '.home-week-heatmap .activity-heatmap__cell[data-date="2026-12-30"]',
    );
    await lastCell.trigger("mouseenter");
    expect(wrapper.find(".activity-heatmap__tooltip").text()).toBe(
      "12 月 30 日 · 作答 10 题 · 正确率 100%",
    );
    await lastCell.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/history");
    expect(router.currentRoute.value.query.date).toBe("2026-12-30");

    // 近 7 天作答柱 + 正确率折线：有作答日画柱，连续有正确率日连线。
    expect(
      wrapper
        .find(".home-week__block--trend .home-week__block-meta")
        .text()
        .replace(/\s+/g, " "),
    ).toBe("近 7 天作答 18 题 · 正确率 100%");
    const trendSvg = wrapper.find(".home-week-trend__svg");
    expect(trendSvg.attributes("role")).toBe("img");
    expect(trendSvg.attributes("aria-label")).toBe(
      "近 7 天作答与正确率：作答 18 题，正确率 100%",
    );
    expect(wrapper.findAll(".home-week-trend__bar-mark")).toHaveLength(4);
    expect(
      wrapper
        .findAll(".home-week-trend__value-label")
        .map((label) => label.text()),
    ).toEqual(["1", "2", "5", "10"]);
    expect(wrapper.findAll(".home-week-trend__rate-dot")).toHaveLength(4);
    expect(wrapper.findAll(".home-week-trend__rate-line")).toHaveLength(1);
    const dayLabels = wrapper.findAll(".home-week-trend__day-label");
    expect(dayLabels.map((label) => label.text())).toEqual([
      "四",
      "五",
      "六",
      "日",
      "一",
      "二",
      "今天",
    ]);
    expect(dayLabels[6]!.classes()).toContain("is-today");
    const hits = wrapper.findAll(".home-week-trend__hit");
    expect(hits).toHaveLength(7);
    expect(hits[0]!.attributes("aria-label")).toBe("周四，未作答");
    expect(hits[6]!.attributes("aria-label")).toBe(
      "周三，作答 10 题，正确率 100%",
    );
    expect(hits[0]!.find(".home-week-trend__tip").text()).toBe("周四 · 未作答");
    expect(hits[6]!.find(".home-week-trend__tip").text()).toBe(
      "周三 · 10 题 · 100%",
    );

    // 本周打卡：7 个圆点 + 连续打卡 + 今日目标环。
    const dots = wrapper.findAll(".home-week-dot");
    expect(dots).toHaveLength(7);
    expect(dots.map((dot) => dot.text())).toEqual([
      "一",
      "二",
      "三",
      "四",
      "五",
      "六",
      "日",
    ]);
    expect(dots.filter((dot) => dot.classes().includes("is-done"))).toHaveLength(1);
    expect(dots[2]!.classes()).toEqual(expect.arrayContaining(["is-done", "is-today"]));
    expect(dots[3]!.classes()).toContain("is-future");
    expect(wrapper.find(".home-week-dots").attributes("aria-label")).toContain(
      "周三已作答 10 题",
    );
    expect(wrapper.find(".home-week-streak").text().replace(/\s+/g, " ")).toBe(
      "连续打卡 2 天",
    );
    expect(wrapper.find(".home-week-goal").attributes("aria-label")).toBe(
      "今日目标 10 / 15 题，已完成 67%",
    );
    expect(wrapper.find(".home-week-goal__ring b").text()).toBe("10/15");
    expect(
      wrapper.find(".home-week-goal__fill").attributes("stroke-dasharray"),
    ).toMatch(/^84\.2 /);
    wrapper.unmount();

    // 数据随接口变化：热力汇总与格子同步更新。
    vi.mocked(masteryApi.getLearningActivity).mockResolvedValue(
      activityFixture([3, 0, 0, 0, 0, 0, 6]),
    );
    const second = await mountHome();
    await flushPromises();
    expect(
      second.wrapper.find(".home-week__block--heat .home-week__block-meta").text(),
    ).toBe("共作答 9 题");
    const secondCells = second.wrapper.findAll(
      ".home-week-heatmap .activity-heatmap__cell[data-date]",
    );
    expect(secondCells.map((cell) => cell.attributes("data-answered"))).toEqual([
      "3",
      "0",
      "0",
      "0",
      "0",
      "0",
      "6",
    ]);
    second.wrapper.unmount();
  });

  it("固定显示近 16 周：按整周列裁剪，不随容器宽度扩展", async () => {
    setSettings();
    const days = Array.from({ length: 365 }, (_, index) => {
      const date = new Date(Date.UTC(2025, 11, 31) + index * 86400000);
      // 窗口外的 2025-12-31 也记 99 题，用来验证段头汇总只统计近 16 周。
      const answered = index === 364 ? 8 : index === 0 ? 99 : 0;
      return {
        date: date.toISOString().slice(0, 10),
        answered,
        correct_rate: answered > 0 ? 0.75 : null,
      };
    });
    vi.mocked(masteryApi.getLearningActivity).mockResolvedValue({
      start: days[0]!.date,
      end: days[days.length - 1]!.date,
      days,
      total_answered: 107,
      active_days: 2,
      streak_days: 1,
    });
    const { wrapper } = await mountHome();
    await flushPromises();
    expect(
      wrapper.find(".home-week__block--heat .home-week__block-meta").text(),
    ).toBe("共作答 8 题");
    const cells = wrapper.findAll(
      ".home-week-heatmap .activity-heatmap__cell[data-date]",
    );
    // 2026-12-30 是周三，末列所在周的周一是 12-28，向前 15 周为 09-14，共 16 列 108 个日期格。
    expect(cells).toHaveLength(108);
    expect(cells[0]!.attributes("data-date")).toBe("2026-09-14");
    expect(cells[cells.length - 1]!.attributes("data-date")).toBe("2026-12-30");
    expect(
      wrapper.findAll(".home-week-heatmap .activity-heatmap__column"),
    ).toHaveLength(16);
    expect(
      wrapper
        .find('.home-week-heatmap .activity-heatmap__cell[data-date="2026-09-13"]')
        .exists(),
    ).toBe(false);
    expect(
      wrapper.find(".home-week-heatmap .activity-heatmap").attributes("aria-label"),
    ).toContain("近 16 周每日作答热力图");
    wrapper.unmount();
  });

  it("没有任何作答时三段分别显示空态说明", async () => {
    setSettings();
    const { wrapper } = await mountHome();
    await flushPromises();
    expect(
      wrapper.find(".home-week__block--heat .home-week-card__empty").text(),
    ).toBe("还没有作答记录");
    expect(wrapper.find(".home-week-heatmap .activity-heatmap").exists()).toBe(false);
    expect(wrapper.findAll(".home-week-empty")).toHaveLength(2);
    expect(
      wrapper.find(".home-week__block--trend .home-week-card__empty").text(),
    ).toBe("近 7 天还没有作答记录");
    expect(
      wrapper
        .find(".home-week__block--trend .home-week__block-meta")
        .text()
        .replace(/\s+/g, " "),
    ).toBe("近 7 天作答 0 题 · 正确率 —");
    expect(wrapper.find(".home-week-trend__svg").exists()).toBe(false);
    expect(wrapper.find(".home-week-dots .home-week-dot.is-done").exists()).toBe(false);
    expect(wrapper.find(".home-week-goal__ring b").text()).toBe("0/15");
    wrapper.unmount();
  });

  it("热力加载失败时显示独立提示并可重试", async () => {
    setSettings();
    vi.mocked(masteryApi.getLearningActivity).mockRejectedValueOnce(new Error("down"));
    const { wrapper } = await mountHome();
    await flushPromises();
    expect(wrapper.find(".home-week-card__activity-error").text()).toContain(
      "每日作答热力加载失败",
    );
    // 学情报告正常时近 7 天趋势与本周打卡仍展示。
    expect(
      wrapper
        .find(".home-week__block--trend .home-week__block-meta")
        .text()
        .replace(/\s+/g, " "),
    ).toBe("近 7 天作答 0 题 · 正确率 —");
    expect(wrapper.find(".home-week-checkin").exists()).toBe(true);
    expect(wrapper.find(".home-week-card [role='alert']").exists()).toBe(false);
    vi.mocked(masteryApi.getLearningActivity).mockResolvedValue(
      activityFixture([0, 0, 0, 0, 0, 0, 2]),
    );
    await wrapper
      .find(".home-week-card__activity-error button")
      .trigger("click");
    await flushPromises();
    expect(wrapper.find(".home-week-card__activity-error").exists()).toBe(false);
    expect(wrapper.find(".home-week-heatmap .activity-heatmap").exists()).toBe(true);
    wrapper.unmount();
  });

  it("报告加载中显示加载提示，失败显示错误并可重试", async () => {
    setSettings();
    vi.mocked(masteryApi.getLearningReport).mockReturnValue(
      new Promise(() => {}) as never,
    );
    let mounted = await mountHome();
    await flushPromises();
    expect(mounted.wrapper.find(".home-week-card__loading").text()).toBe(
      "正在加载近 7 天数据…",
    );
    mounted.wrapper.unmount();

    vi.mocked(masteryApi.getLearningReport).mockRejectedValue(new Error("down"));
    mounted = await mountHome();
    await flushPromises();
    expect(mounted.wrapper.find(".home-week-card [role='alert']").text()).toContain(
      "近 7 天数据加载失败，请重试",
    );
    expect(
      mounted.wrapper.find(".home-week__block--trend .home-week-card__empty").text(),
    ).toBe("近 7 天数据加载失败");
    expect(
      mounted.wrapper.find(".home-week__block--checkin .home-week-card__empty").text(),
    ).toBe("本周打卡加载失败");
    expect(mounted.wrapper.find(".home-task-stat--goal dd").text()).toBe("—");
    expect(mounted.wrapper.find(".home-task-stat--streak dd").text()).toBe("—");
    // 报告失败不阻塞主按钮，仍可按其余数据路由。
    expect(
      mounted.wrapper.find(".home-task-card__cta").attributes("disabled"),
    ).toBeUndefined();
    expect(mounted.wrapper.find(".home-task-card__reason").text()).toBe(
      "按你的学情生成一组新练习",
    );

    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(
      makeReport({ daily: [0, 0, 0, 0, 0, 0, 3], totalAnswered: 3, streakDays: 1 }),
    );
    vi.mocked(masteryApi.getLearningActivity).mockResolvedValue(
      activityFixture([0, 0, 0, 0, 0, 0, 3]),
    );
    await mounted.wrapper
      .find(".home-week-card")
      .findAll("button")
      .find((button) => button.text() === "重试")!
      .trigger("click");
    await flushPromises();
    expect(mounted.wrapper.find(".home-week-card [role='alert']").exists()).toBe(false);
    expect(
      mounted.wrapper
        .find(".home-week__block--trend .home-week__block-meta")
        .text()
        .replace(/\s+/g, " "),
    ).toBe("近 7 天作答 3 题 · 正确率 100%");
    expect(mounted.wrapper.find(".home-week-heatmap .activity-heatmap").exists()).toBe(
      true,
    );
    expect(mounted.wrapper.find(".home-week-goal__ring b").text()).toBe("3/15");
    expect(mounted.wrapper.find(".home-task-stat--goal dd").text()).toBe("3 / 15 题");
    mounted.wrapper.unmount();
  });
});

describe("学生首页通知横幅", () => {
  beforeEach(baseBeforeEach);

  it("未读反馈优先于提醒与到期错题，且仅渲染一条横幅", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-26T00:00:00Z"));
    setSettings({
      preferences: {
        daily_reminder_enabled: true,
        daily_reminder_time: "07:30",
        review_due_notice_enabled: true,
      },
    });
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(1));
    vi.mocked(feedbackApi.markAllFeedbacksRead).mockResolvedValue({ updated: 1 });
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue(reviewItems(1));
    const { wrapper } = await mountHome();
    await flushPromises();

    expect(feedbackApi.listMyFeedbacks).toHaveBeenCalledWith({
      unreadOnly: true,
      page: 1,
      size: 3,
    });
    expect(wrapper.findAll(".home-notice")).toHaveLength(1);
    const notice = wrapper.find(".home-feedback-notice");
    expect(notice.exists()).toBe(true);
    expect(notice.text()).toContain("题目反馈处理结果");
    expect(notice.text()).toContain("1 条未读");
    expect(notice.text()).toContain("答案错误");
    expect(notice.text()).toContain("已修改题目");
    expect(notice.text()).toContain("循环题：break 的作用？");
    expect(notice.text()).toContain("已修正答案");
    expect(notice.find("a[data-to='/feedback']").exists()).toBe(true);
    expect(wrapper.find(".home-reminder").exists()).toBe(false);
    expect(wrapper.find(".home-review-notice").exists()).toBe(false);

    await notice
      .findAll("button")
      .find((button) => button.text() === "全部标为已读")!
      .trigger("click");
    await flushPromises();
    expect(feedbackApi.markAllFeedbacksRead).toHaveBeenCalled();
    expect(wrapper.find(".home-feedback-notice").exists()).toBe(false);
    // 标为已读后按优先级切到到点提醒（含到期错题文案）。
    const reminder = wrapper.find(".home-reminder");
    expect(wrapper.findAll(".home-notice")).toHaveLength(1);
    expect(reminder.exists()).toBe(true);
    expect(reminder.text()).toContain("今日还有 1 道错题待复习");
    expect(reminder.find("a[data-to='/wrong?tab=today']").exists()).toBe(true);
    wrapper.unmount();
  });

  it("关闭首页反馈通知后不展示反馈横幅", async () => {
    setSettings({ preferences: { feedback_notice_enabled: false } });
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(1));
    const { wrapper } = await mountHome();
    await flushPromises();
    expect(feedbackApi.listMyFeedbacks).toHaveBeenCalledWith({
      unreadOnly: true,
      page: 1,
      size: 3,
    });
    expect(wrapper.find(".home-feedback-notice").exists()).toBe(false);
    wrapper.unmount();
  });

  it("全部标为已读失败时保留反馈横幅并展示错误", async () => {
    setSettings();
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(1));
    vi.mocked(feedbackApi.markAllFeedbacksRead).mockRejectedValue(
      new ApiError(500, "SERVER_ERROR", "标记失败，请稍后重试"),
    );
    const { wrapper } = await mountHome();
    await flushPromises();
    const notice = wrapper.find(".home-feedback-notice");
    await notice
      .findAll("button")
      .find((button) => button.text() === "全部标为已读")!
      .trigger("click");
    await flushPromises();
    expect(notice.exists()).toBe(true);
    expect(notice.find('[role="alert"]').text()).toContain(
      "标记失败，请稍后重试",
    );
    wrapper.unmount();
  });

  it("每日提醒仅在开启且北京时间到点后展示", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-26T00:00:00Z"));
    setSettings({
      preferences: { daily_reminder_enabled: true, daily_reminder_time: "07:30" },
    });
    let mounted = await mountHome();
    await flushPromises();
    const reminder = mounted.wrapper.find(".home-reminder");
    expect(reminder.exists()).toBe(true);
    expect(reminder.text()).toContain("已到练习时间（07:30），开始今天的练习吧");
    expect(reminder.find("a[data-to='/generate']").exists()).toBe(true);
    mounted.wrapper.unmount();

    setSettings({
      preferences: { daily_reminder_enabled: true, daily_reminder_time: "09:00" },
    });
    mounted = await mountHome();
    await flushPromises();
    expect(mounted.wrapper.find(".home-reminder").exists()).toBe(false);
    mounted.wrapper.unmount();

    setSettings({
      preferences: {
        daily_reminder_enabled: false,
        daily_reminder_time: "07:30",
      },
    });
    mounted = await mountHome();
    await flushPromises();
    expect(mounted.wrapper.find(".home-reminder").exists()).toBe(false);
    mounted.wrapper.unmount();
  });

  it("页面保持打开跨过每日提醒时间时刷新提醒", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-25T22:59:00Z"));
    setSettings({
      preferences: { daily_reminder_enabled: true, daily_reminder_time: "07:00" },
    });
    const { wrapper } = await mountHome();
    await flushPromises();
    expect(wrapper.find(".home-reminder").exists()).toBe(false);
    await vi.advanceTimersByTimeAsync(60_000);
    await flushPromises();
    expect(wrapper.find(".home-reminder").exists()).toBe(true);
    wrapper.unmount();
  });

  it("任务卡已是错题复习时不再重复到期错题横幅；有进行中练习时横幅仍有价值", async () => {
    setSettings({ preferences: { review_due_notice_enabled: true } });
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue(reviewItems(1));
    let mounted = await mountHome();
    await flushPromises();
    // 任务卡本身就是“开始错题复习”，顶部横幅不再重复同一件事。
    expect(mounted.wrapper.find(".home-review-notice").exists()).toBe(false);
    expect(mounted.wrapper.find(".home-task-card__cta").text()).toBe("开始错题复习");
    expect(mounted.wrapper.findAll(".home-notice")).toHaveLength(0);
    mounted.wrapper.unmount();

    // 有进行中练习时任务卡指向继续作答，此时到期错题横幅仍有独立信息价值。
    vi.mocked(exercisesApi.listExercises).mockResolvedValue({
      items: [
        exerciseItem({
          id: "exercise-ongoing",
          status: "ongoing",
          item_count: 5,
          answered_count: 3,
          correct_count: null,
          submitted_at: null,
        }),
      ],
      total: 1,
      page: 1,
      size: 50,
    } as never);
    mounted = await mountHome();
    await flushPromises();
    const notice = mounted.wrapper.find(".home-review-notice");
    expect(notice.exists()).toBe(true);
    expect(notice.text()).toContain("今日有 1 道错题到期待复习");
    expect(notice.find("a[data-to='/wrong?tab=today']").exists()).toBe(true);
    expect(mounted.wrapper.findAll(".home-notice")).toHaveLength(1);
    mounted.wrapper.unmount();

    // 关闭错题提醒开关后横幅隐藏，任务卡仍显示待复习数据。
    setSettings({ preferences: { review_due_notice_enabled: false } });
    mounted = await mountHome();
    await flushPromises();
    expect(mounted.wrapper.find(".home-review-notice").exists()).toBe(false);
    expect(mounted.wrapper.find(".home-task-stat--review dd").text()).toContain("1");
    mounted.wrapper.unmount();
  });

  it("错题提醒开关关闭时到点提醒不提错题", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-26T00:00:00Z"));
    setSettings({
      preferences: {
        daily_reminder_enabled: true,
        daily_reminder_time: "07:30",
        review_due_notice_enabled: false,
      },
    });
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue(reviewItems(1));
    const { wrapper } = await mountHome();
    await flushPromises();
    const reminder = wrapper.find(".home-reminder");
    expect(reminder.exists()).toBe(true);
    expect(reminder.text()).toContain("开始今天的练习吧");
    expect(reminder.text()).not.toContain("错题");
    expect(reminder.find("a[data-to='/generate']").exists()).toBe(true);
    expect(wrapper.find(".home-review-notice").exists()).toBe(false);
    wrapper.unmount();
  });

  it("偏好未加载时不闪现到期错题与提醒横幅", async () => {
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue(reviewItems(1));
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(1));
    const { wrapper } = await mountHome();
    await flushPromises();
    expect(wrapper.find(".home-review-notice").exists()).toBe(false);
    expect(wrapper.find(".home-reminder").exists()).toBe(false);
    wrapper.unmount();
  });
});

describe("学生首页北京时间与数据加载", () => {
  beforeEach(baseBeforeEach);

  it("问候语与日期按北京时间而非设备本地时间", async () => {
    vi.useFakeTimers();
    // UTC 2026-12-29 16:30 = 北京时间 2026-12-30 00:30（跨日）。
    vi.setSystemTime(new Date("2026-12-29T16:30:00Z"));
    setSettings({ displayName: "祥奇同学" });
    let mounted = await mountHome();
    await flushPromises();
    const title = mounted.wrapper.find("#student-home-title").text();
    expect(title).toContain("晚上好，祥奇同学");
    expect(title).not.toContain("👋");
    expect(mounted.wrapper.find(".home-hero__date").text()).toContain("12月30日");
    expect(mounted.wrapper.find(".home-hero__date").text()).toContain("星期三");
    mounted.wrapper.unmount();

    vi.setSystemTime(new Date("2026-12-30T10:30:00Z"));
    mounted = await mountHome();
    await flushPromises();
    expect(mounted.wrapper.find("#student-home-title").text()).toContain("晚上好");
    mounted.wrapper.unmount();
  });

  it("页面停留跨过北京零点后自动刷新今日数据", async () => {
    vi.useFakeTimers();
    // 北京时间 2026-12-25 23:59:40。
    vi.setSystemTime(new Date("2026-12-25T15:59:40Z"));
    setSettings();
    const { wrapper } = await mountHome();
    await flushPromises();
    expect(exercisesApi.listExercises).toHaveBeenCalledTimes(1);
    expect(masteryApi.getLearningReport).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(30_000);
    await flushPromises();
    expect(exercisesApi.listExercises).toHaveBeenCalledTimes(2);
    expect(masteryApi.getLearningReport).toHaveBeenCalledTimes(2);

    // 同一天内继续走动不重复拉取。
    await vi.advanceTimersByTimeAsync(30_000);
    await flushPromises();
    expect(exercisesApi.listExercises).toHaveBeenCalledTimes(2);
    wrapper.unmount();
  });

  it("接口失败时展示错误与重试，不显示误导性空状态", async () => {
    setSettings();
    vi.mocked(exercisesApi.listExercises).mockRejectedValue(new Error("down"));
    vi.mocked(masteryApi.getMasteryOverview).mockRejectedValue(new Error("down"));
    vi.mocked(recommendationsApi.getRecommendations).mockRejectedValue(
      new Error("down"),
    );
    vi.mocked(wrongReviewApi.todayReviews).mockRejectedValue(new Error("down"));
    vi.mocked(masteryApi.getLearningReport).mockRejectedValue(new Error("down"));
    const { wrapper } = await mountHome();
    await flushPromises();

    const text = wrapper.text();
    expect(text).toContain("学习数据加载失败");
    expect(text).toContain("薄弱点推荐加载失败，请重试。");
    expect(text).toContain("最近练习加载失败");
    expect(text).toContain("近 7 天数据加载失败，请重试");
    expect(text).not.toContain("还没有练习记录");
    expect(text).not.toContain("今日复习数量加载失败");
    expect(wrapper.findAll('[role="alert"]').length).toBeGreaterThanOrEqual(3);

    resetLearningMocks();
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "重试")!
      .trigger("click");
    await flushPromises();
    expect(exercisesApi.listExercises).toHaveBeenCalledTimes(2);
    const after = wrapper.text();
    expect(after).not.toContain("最近练习加载失败");
    expect(after).not.toContain("学情概览加载失败");
    expect(after).toContain("还没有练习记录");
    expect(after).toContain("还没有作答记录");
    wrapper.unmount();
  });

  it("最近练习使用统一的中文来源标签（含自动组卷）", async () => {
    setSettings();
    vi.mocked(exercisesApi.listExercises).mockResolvedValue({
      items: [
        exerciseItem({
          id: "exercise-workbook",
          source: "workbook",
        }),
        exerciseItem({
          id: "exercise-variant",
          source: "variant",
          status: "ongoing",
          item_count: 2,
          answered_count: 1,
          correct_count: null,
          submitted_at: null,
        }),
      ],
      total: 2,
      page: 1,
      size: 4,
    } as never);
    const { wrapper } = await mountHome();
    await flushPromises();
    const text = wrapper.find(".home-recent").text();
    expect(text).toContain("自动组卷");
    expect(text).toContain("错题变式");
    expect(text).not.toContain("workbook");
    expect(text).not.toContain("variant");
    const dots = wrapper.findAll(".home-recent__dot");
    expect(dots[0]!.classes()).toContain("home-recent__dot--submitted");
    expect(dots[1]!.classes()).toContain("home-recent__dot--ongoing");
    wrapper.unmount();
  });

  it("最近练习加载中显示加载提示而不是空记录提示", async () => {
    setSettings();
    vi.mocked(exercisesApi.listExercises).mockReturnValue(
      new Promise(() => {}) as never,
    );
    vi.mocked(masteryApi.getMasteryOverview).mockReturnValue(
      new Promise(() => {}) as never,
    );
    const { wrapper } = await mountHome();
    await flushPromises();
    const text = wrapper.find(".home-board").text();
    expect(text).toContain("正在加载最近练习…");
    expect(text).toContain("正在加载薄弱点推荐…");
    expect(text).not.toContain("还没有练习记录");
    wrapper.unmount();
  });

  it("保留薄弱点推荐与最近练习，并移除掌握度概览", async () => {
    setSettings();
    vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue({
      subjects: [
        {
          id: "subject-1",
          code: "py",
          name: "Python 程序设计",
          knowledge_points: [
            {
              id: "point-1",
              code: "loops.break",
              name: "break 语句",
              chapter_id: "chapter-1",
              chapter_code: "loops",
              chapter_name: "循环结构",
              chapter_sort_order: 1,
              overall: 0.5,
              answered_count: 2,
              is_recommendation_candidate: true,
              levels: [],
            },
          ],
        },
      ],
    } as never);
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      items: [recommendationItem("break 语句")],
    } as never);
    const { wrapper } = await mountHome();
    await flushPromises();

    expect(wrapper.find(".home-mastery").exists()).toBe(false);
    expect(wrapper.find(".home-weak").text()).toContain("break 语句");
    expect(wrapper.find(".home-recent").exists()).toBe(true);
    expect(wrapper.find(".home-today").exists()).toBe(false);
    expect(wrapper.find(".home-kpi-card").exists()).toBe(false);
    expect(wrapper.find(".home-quick").exists()).toBe(false);
    expect(wrapper.find(".home-assistant").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("开始生成练习");
    expect(wrapper.text()).not.toContain("挑选一套练习");
    expect(wrapper.findAll(".primary-action, .primary-link")).toHaveLength(1);

    expect(wrapper.find(".home-secondary-links").exists()).toBe(false);
    wrapper.unmount();
  });

  it("学习热力之后、双栏之前展示精简版知识地图并带完整地图入口", async () => {
    setSettings();
    const point = (id: string, name: string, code: string): KnowledgePoint => ({
      id,
      subject_id: "subject-1",
      chapter_id: "chapter-1",
      code,
      name,
      description: null,
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 0,
      is_active: true,
    });
    vi.mocked(knowledgeApi.listTree).mockResolvedValue({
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
                point("point-1", "break 语句", "loops.break"),
                point("point-2", "for 循环", "loops.for"),
              ],
            },
          ],
        },
      ],
      relations: [
        {
          id: "r1",
          subject_id: "subject-1",
          prerequisite_id: "point-2",
          knowledge_point_id: "point-1",
          prerequisite_code: "loops.for",
          knowledge_point_code: "loops.break",
          strength: "1.00",
          created_by: "admin",
          created_at: "2026-12-01T00:00:00Z",
        },
      ],
    });
    vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue({
      subjects: [
        {
          id: "subject-1",
          code: "python",
          name: "Python 程序设计",
          knowledge_points: [
            {
              id: "point-1",
              code: "loops.break",
              name: "break 语句",
              overall: 0.4,
              answered_count: 2,
              is_recommendation_candidate: true,
              levels: [],
            },
            {
              id: "point-2",
              code: "loops.for",
              name: "for 循环",
              overall: 0.8,
              answered_count: 3,
              is_recommendation_candidate: false,
              levels: [],
            },
          ],
        },
      ],
    } as never);
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      generated_at: "2026-12-30T00:00:00Z",
      items: [
        {
          ...recommendationItem("break 语句"),
          kp_id: "point-1",
          subject_id: "subject-1",
          recommended_path: "prerequisite",
          paths: [
            {
              path: "prerequisite",
              applicable: true,
              recommended: true,
              reason: "前置「for 循环」薄弱",
              scope_kp_id: "point-2",
              scope_kp_name: "for 循环",
              bloom_level: "understand",
              count: 10,
            },
          ],
        },
      ],
    } as never);
    const { wrapper } = await mountHome();
    await flushPromises();

    const map = wrapper.find(".knowledge-map");
    expect(map.exists()).toBe(true);
    expect(map.classes()).toContain("knowledge-map--compact");
    expect(map.find(".knowledge-map__title").text()).toBe("知识地图");
    expect(map.find(".knowledge-map__subject").text()).toBe("Python 程序设计");
    expect(
      map
        .findAll("a")
        .some((link) => link.attributes("data-to") === "/mastery#knowledge-map"),
    ).toBe(true);

    const week = wrapper.find(".home-week-card").element;
    const board = wrapper.find(".home-board").element;
    expect(
      week.compareDocumentPosition(map.element) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      map.element.compareDocumentPosition(board) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    expect(
      map.findAll(".knowledge-map__node").map((node) => node.attributes("data-node-id")),
    ).toEqual(["point-1", "point-2"]);
    expect(map.find(".knowledge-map__node--weak").text()).toContain("break 语句");
    expect(map.find(".knowledge-map__route-step").text()).toContain("for 循环");
    expect(map.findAll(".knowledge-map__edge")).toHaveLength(1);
    expect(map.findAll(".knowledge-map__edge.is-route")).toHaveLength(1);

    await map.find('.knowledge-map__node[data-node-id="point-1"]').trigger("click");
    await flushPromises();
    const dialog = document.body.querySelector('[role="dialog"]');
    expect(dialog?.textContent).toContain("break 语句");
    expect(dialog?.textContent).toContain("学习路线建议 · 第 2 步 · 攻当前");
    wrapper.unmount();
  });
});


describe("学生首页今日计划与新手引导", () => {
  beforeEach(() => {
    baseBeforeEach();
    window.localStorage.clear();
  });

  function makePlan(overrides: Partial<TodayPlan> = {}): TodayPlan {
    return {
      date: "2026-12-30",
      primary: {
        action: "recommendation",
        label: "生成薄弱点练习",
        reason: "先补强薄弱考点「循环嵌套」",
        path: "/recommendations",
        exercise_id: null,
        kp_code: "loops.nested",
        kp_name: "循环嵌套",
      },
      today_answered: 3,
      daily_goal: 15,
      goal_reached: false,
      streak_days: 2,
      due_review_count: 0,
      ongoing: null,
      weak_point: { kp_code: "loops.nested", kp_name: "循环嵌套", path_label: "攻当前" },
      status: "in_progress",
      onboarding: {
        completed: false,
        steps: [
          { key: "generate", title: "生成第一套练习", done: true, path: "/generate" },
          {
            key: "practice",
            title: "练习模式逐题作答并看错题解析",
            done: false,
            path: "/history",
          },
          { key: "review", title: "完成一次今日错题复习", done: false, path: "/wrong?tab=today" },
        ],
      },
      ...overrides,
    };
  }

  it("任务卡优先使用后端今日计划的主行动、文案与去向", async () => {
    setSettings();
    // 本地数据会推导出「继续作答」，后端口径优先（此处为到期复习）。
    vi.mocked(exercisesApi.listExercises).mockResolvedValue({
      items: [exerciseItem({ id: "ex-local", status: "ongoing" })],
      total: 1,
      page: 1,
      size: 50,
    } as never);
    vi.mocked(todayPlanApi.getTodayPlan).mockResolvedValue(
      makePlan({
        primary: {
          action: "review_wrong",
          label: "开始错题复习",
          reason: "今天有 4 道错题到期待复习，先巩固错题",
          path: "/wrong?tab=today",
          exercise_id: null,
          kp_code: null,
          kp_name: null,
        },
        due_review_count: 4,
        today_answered: 7,
      }),
    );
    const { wrapper, router } = await mountHome();
    await flushPromises();

    expect(wrapper.find(".home-task-card__reason").text()).toBe(
      "今天有 4 道错题到期待复习，先巩固错题",
    );
    const cta = wrapper.find(".home-task-card__cta");
    expect(cta.text()).toBe("开始错题复习");
    await cta.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/wrong?tab=today");

    // 桌宠挂牌使用后端计划数据。
    const pet = usePetStore();
    expect(pet.todayAnswered).toBe(7);
    expect(pet.todayReviewCount).toBe(4);
    wrapper.unmount();
  });

  it("展示新手三步、自动勾选已完成步骤并可关闭记忆", async () => {
    setSettings();
    vi.mocked(todayPlanApi.getTodayPlan).mockResolvedValue(makePlan());
    const { wrapper } = await mountHome();
    await flushPromises();

    const card = wrapper.find(".home-onboarding");
    expect(card.exists()).toBe(true);
    expect(card.find("h2").text()).toBe("新手三步");
    const steps = card.findAll(".home-onboarding__step");
    expect(steps).toHaveLength(3);
    expect(steps[0]!.classes()).toContain("is-done");
    expect(steps[0]!.find(".home-onboarding__state").text()).toBe("已完成");
    expect(steps[1]!.classes()).not.toContain("is-done");
    expect(steps[1]!.find(".home-onboarding__state").text()).toBe("去完成");
    expect(steps[1]!.find("a").attributes("data-to")).toBe("/history");

    await card.find(".home-onboarding__dismiss").trigger("click");
    expect(wrapper.find(".home-onboarding").exists()).toBe(false);
    expect(window.localStorage.getItem("workbook.onboarding.dismissed")).toBe("1");
    wrapper.unmount();
  });

  it("三步全部完成时展示完成态，已关闭引导的用户不再看到卡片", async () => {
    setSettings();
    const plan = makePlan({
      onboarding: {
        completed: true,
        steps: [
          { key: "generate", title: "生成第一套练习", done: true, path: "/generate" },
          {
            key: "practice",
            title: "练习模式逐题作答并看错题解析",
            done: true,
            path: "/history",
          },
          { key: "review", title: "完成一次今日错题复习", done: true, path: "/wrong?tab=today" },
        ],
      },
    });
    vi.mocked(todayPlanApi.getTodayPlan).mockResolvedValue(plan);
    const first = await mountHome();
    await flushPromises();
    expect(first.wrapper.find(".home-onboarding__hint").text()).toContain(
      "三步已完成",
    );
    expect(
      first.wrapper.findAll(".home-onboarding__step.is-done"),
    ).toHaveLength(3);
    first.wrapper.unmount();

    window.localStorage.setItem("workbook.onboarding.dismissed", "1");
    const second = await mountHome();
    await flushPromises();
    expect(second.wrapper.find(".home-onboarding").exists()).toBe(false);
    second.wrapper.unmount();
  });

  it("今日计划接口失败时回退本地分支推导", async () => {
    setSettings();
    vi.mocked(todayPlanApi.getTodayPlan).mockRejectedValue(new Error("offline"));
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue(reviewItems(2));
    const { wrapper } = await mountHome();
    await flushPromises();

    expect(wrapper.find(".home-task-card__cta").text()).toBe("开始错题复习");
    expect(wrapper.find(".home-onboarding").exists()).toBe(false);
    wrapper.unmount();
  });
});
