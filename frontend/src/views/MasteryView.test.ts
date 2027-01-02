import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import * as knowledgeApi from "@/api/knowledge";
import * as masteryApi from "@/api/mastery";
import type {
  LearningActivity,
  LearningReport,
  LearningReportDays,
  LearningTrendPoint,
  MasteryHistory,
  MasteryOverview,
} from "@/api/mastery";
import * as recommendationsApi from "@/api/recommendations";
import MasteryView from "./MasteryView.vue";

const pushMock = vi.hoisted(() => vi.fn());

vi.mock("vue-router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("vue-router")>();
  return { ...actual, useRouter: () => ({ push: pushMock }) };
});

vi.mock("@/api/mastery", () => ({
  getMasteryOverview: vi.fn(),
  getMasteryHistory: vi.fn(),
  getLearningReport: vi.fn(),
  getLearningActivity: vi.fn(),
}));
vi.mock("@/api/knowledge", () => ({ listTree: vi.fn() }));
vi.mock("@/api/recommendations", () => ({ getRecommendations: vi.fn() }));

function mountView() {
  return mount(MasteryView, {
    global: {
      stubs: {
        RouterLink: RouterLinkStub,
      },
    },
  });
}

function overviewFixture(): MasteryOverview {
  return {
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
            chapter_id: "chapter-1",
            chapter_code: "ch1",
            chapter_name: "循环与遍历",
            chapter_sort_order: 1,
            overall: 0.4,
            answered_count: 2,
            is_recommendation_candidate: true,
            levels: [
              {
                bloom_level: "understand",
                value: 0.4,
                window_rate: 0.5,
                version: 1,
                answered_count: 2,
                is_saturated: false,
                is_recommendation_candidate: true,
                is_attribution_candidate: false,
                updated_at: "2026-12-25T08:00:00Z",
              },
            ],
          },
          {
            id: "point-2",
            code: "loops.for",
            name: "for 循环",
            chapter_id: "chapter-1",
            chapter_code: "ch1",
            chapter_name: "循环与遍历",
            chapter_sort_order: 1,
            overall: 0.8,
            answered_count: 3,
            is_recommendation_candidate: false,
            levels: [],
          },
          {
            id: "point-3",
            code: "loops.while",
            name: "while 循环",
            chapter_id: "chapter-2",
            chapter_code: "ch2",
            chapter_name: "条件与分支",
            chapter_sort_order: 2,
            overall: 0,
            answered_count: 0,
            is_recommendation_candidate: false,
            levels: [],
          },
        ],
      },
    ],
  };
}

function historyFixture(): MasteryHistory {
  return {
    items: [
      {
        id: "history-1",
        knowledge_point_id: "point-1",
        knowledge_point_name: "break 语句",
        bloom_level: "understand",
        before_value: 0.3,
        after_value: 0.6,
        window_rate: 0.7,
        is_positive: true,
        created_at: "2026-12-25T09:00:00Z",
      },
    ],
    total: 1,
    page: 1,
    size: 20,
  };
}

function emptyTrend(days: LearningReportDays): LearningTrendPoint[] {
  const end = new Date(Date.UTC(2026, 11, 26));
  return Array.from({ length: days }, (_, index) => {
    const date = new Date(end.getTime() - (days - 1 - index) * 86400000);
    return {
      date: date.toISOString().slice(0, 10),
      answered: 0,
      correct: 0,
      correct_rate: null,
    };
  });
}

interface ReportOverrides {
  days?: LearningReportDays;
  subject?: { id: string; name: string } | null;
  practiceDays?: number;
  totalAnswered?: number;
  overallCorrectRate?: number | null;
  windowAnswered?: number;
  windowCorrectRate?: number | null;
  todayAnswered?: number;
  streakDays?: number;
  trend?: LearningTrendPoint[];
  wrong?: Partial<LearningReport["wrong_digestion"]>;
  calibration?: LearningReport["difficulty_calibration"];
  comparison?: LearningReport["comparison"];
}

function makeReport(overrides: ReportOverrides = {}): LearningReport {
  const days = overrides.days ?? 30;
  const points = overrides.trend ?? emptyTrend(days);
  return {
    scope: {
      days,
      window_start: points[0].date,
      window_end: points[points.length - 1].date,
      subject: overrides.subject ?? null,
    },
    summary: {
      practice_days: overrides.practiceDays ?? 0,
      total_answered: overrides.totalAnswered ?? 0,
      overall_correct_rate:
        overrides.overallCorrectRate === undefined
          ? null
          : overrides.overallCorrectRate,
      window_answered:
        overrides.windowAnswered ??
        points.reduce((sum, point) => sum + point.answered, 0),
      window_correct_rate:
        overrides.windowCorrectRate === undefined
          ? null
          : overrides.windowCorrectRate,
      today_answered:
        overrides.todayAnswered ?? points[points.length - 1]?.answered ?? 0,
      streak_days: overrides.streakDays ?? ((overrides.practiceDays ?? 0) > 0 ? 1 : 0),
    },
    trend: { points },
    wrong_digestion: {
      active: 0,
      mastered: 0,
      removed: 0,
      total: 0,
      rate: null,
      ...overrides.wrong,
    },
    difficulty_calibration: overrides.calibration ?? {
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
    comparison: overrides.comparison ?? {
      current: {
        start: points[0].date,
        end: points[points.length - 1].date,
        answered: 0,
        correct: 0,
        correct_rate: null,
        active_days: 0,
      },
      previous: {
        start: points[0].date,
        end: points[0].date,
        answered: 0,
        correct: 0,
        correct_rate: null,
        active_days: 0,
      },
      mastery_delta: null,
      weak_points: { entered: [], exited: [] },
    },
  };
}

function filledWeekReport(): LearningReport {
  const trend: LearningTrendPoint[] = [
    { date: "2026-12-20", answered: 0, correct: 0, correct_rate: null },
    { date: "2026-12-21", answered: 2, correct: 1, correct_rate: 0.5 },
    { date: "2026-12-22", answered: 0, correct: 0, correct_rate: null },
    { date: "2026-12-23", answered: 3, correct: 3, correct_rate: 1 },
    { date: "2026-12-24", answered: 0, correct: 0, correct_rate: null },
    { date: "2026-12-25", answered: 1, correct: 0, correct_rate: 0 },
    { date: "2026-12-26", answered: 0, correct: 0, correct_rate: null },
  ];
  return makeReport({
    days: 7,
    subject: { id: "subject-1", name: "Python 程序设计" },
    practiceDays: 5,
    totalAnswered: 12,
    overallCorrectRate: 0.75,
    windowAnswered: 6,
    windowCorrectRate: 0.667,
    trend,
    wrong: { active: 3, mastered: 4, removed: 1, total: 8, rate: 0.571 },
    comparison: {
      current: {
        start: "2026-12-21",
        end: "2026-12-26",
        answered: 6,
        correct: 4,
        correct_rate: 0.667,
        active_days: 2,
      },
      previous: {
        start: "2026-12-15",
        end: "2026-12-20",
        answered: 2,
        correct: 1,
        correct_rate: 0.5,
        active_days: 1,
      },
      mastery_delta: 0.05,
      weak_points: {
        entered: [
          { kp_code: "loops.for", kp_name: "for 循环", before: 0.7, after: 0.5 },
        ],
        exited: [
          { kp_code: "func.def", kp_name: "函数定义", before: 0.5, after: 0.8 },
        ],
      },
    },
    calibration: {
      sample_count: 6,
      mean_abs_deviation: 0.1,
      tiers: [
        {
          difficulty: "basic",
          label: "基础",
          target_rate: 0.85,
          actual_rate: 0.667,
          deviation: 0.183,
          answered: 3,
        },
        {
          difficulty: "intermediate",
          label: "提高",
          target_rate: 0.65,
          actual_rate: 0.5,
          deviation: 0.15,
          answered: 2,
        },
        {
          difficulty: "advanced",
          label: "进阶",
          target_rate: 0.45,
          actual_rate: 1,
          deviation: 0.55,
          answered: 1,
        },
      ],
    },
  });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function activityFixture(overrides: Partial<LearningActivity> = {}): LearningActivity {
  const days = Array.from({ length: 14 }, (_, index) => {
    const day = index + 1;
    return {
      date: `2026-12-${String(day).padStart(2, "0")}`,
      answered: day === 12 ? 6 : day === 13 ? 0 : day === 14 ? 2 : 0,
      correct_rate: day === 12 ? 0.5 : day === 14 ? 1 : null,
    };
  });
  return {
    start: days[0]!.date,
    end: days[days.length - 1]!.date,
    days,
    total_answered: 8,
    active_days: 2,
    streak_days: 1,
    ...overrides,
  };
}

describe("学情报告页", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue(overviewFixture());
    vi.mocked(masteryApi.getMasteryHistory).mockResolvedValue(historyFixture());
    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(makeReport());
    vi.mocked(masteryApi.getLearningActivity).mockResolvedValue(activityFixture());
    vi.mocked(knowledgeApi.listTree).mockResolvedValue({
      subjects: [],
      relations: [],
    });
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      generated_at: "2026-12-30T00:00:00Z",
      items: [],
    });
  });

  it("「知识点掌握度」标题位于正确率趋势之后、平均掌握度之前并嵌入完整版知识地图", async () => {
    const wrapper = mountView();
    await flushPromises();

    const title = wrapper.find("#learning-map-title");
    expect(title.element.tagName).toBe("H2");
    expect(title.text()).toBe("知识点掌握度");
    const trend = wrapper.find(".learning-trend").element;
    const section = wrapper.find("#knowledge-map").element;
    const dashboard = wrapper.find(".mastery-dashboard").element;
    expect(
      trend.compareDocumentPosition(section) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      section.compareDocumentPosition(dashboard) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    const map = wrapper.find("#knowledge-map .knowledge-map");
    expect(map.exists()).toBe(true);
    expect(map.classes()).toContain("knowledge-map--full");
    expect(wrapper.find(".learning-map-board .learning-board__head").exists()).toBe(true);
    wrapper.unmount();
  });

  it("平均掌握度仅按已作答考点计算，并展示中文层次与历史", async () => {
    const wrapper = mountView();
    await flushPromises();

    const text = wrapper.text().replace(/\s+/g, " ");
    expect(text).toContain("学情报告");
    expect(text).toContain("60%");
    expect(text).toContain("共 3 个考点");
    expect(text).toContain("已作答 2 个 · 待加强 1 个 · 未学习 1 个");
    expect(wrapper.find(".mastery-overview-note").exists()).toBe(false);
    expect(wrapper.find(".mastery-summary__item--weak dd").text()).toBe("1");
    expect(wrapper.find(".mastery-summary__item--good dd").text()).toBe("1");
    expect(
      wrapper.findAll(".mastery-summary__item").at(-1)!.find("dd").text(),
    ).toBe("1");
    expect(wrapper.findAll(".mastery-card").length).toBe(2);
    const firstCard = wrapper.find(".mastery-chapter-card").text().replace(/\s+/g, " ");
    expect(firstCard).toContain("循环与遍历");
    expect(firstCard).toContain("第 1 章");
    expect(firstCard).toContain("2/2");
    expect(firstCard).toContain("已评估考点");
    expect(firstCard).toContain("60%");
    expect(wrapper.find(".mastery-chapter-card__details").exists()).toBe(false);
    await wrapper
      .find(".mastery-chapter-card__toggle")
      .trigger("click");
    expect(wrapper.find(".mastery-chapter-card__details").text()).toContain(
      "理解",
    );

    await wrapper
      .findAll("button")
      .find((button) => button.text().startsWith("查看历史"))!
      .trigger("click");
    await flushPromises();
    const drawer = wrapper.find('[role="dialog"]').text().replace(/\s+/g, " ");
    expect(drawer).toContain("理解 · 30% → 60%");
    expect(drawer).toContain("滑窗正确率 70%");
    expect(drawer).not.toContain("understand");
    wrapper.unmount();
  });

  it("章节掌握度按统一语义色分档，未评估章节不提供历史入口", async () => {
    const wrapper = mountView();
    await flushPromises();

    const cards = wrapper.findAll(".mastery-chapter-card");
    expect(cards).toHaveLength(2);
    expect(cards[0]!.find(".mastery-chapter-card__score").classes()).toContain(
      "mastery-tone--high",
    );
    expect(
      cards[0]!
        .findAll("button")
        .filter((button) => button.text().startsWith("查看历史")),
    ).toHaveLength(1);
    expect(
      cards[1]!
        .findAll("button")
        .some((button) => button.text().startsWith("查看历史")),
    ).toBe(false);

    await cards[0]!.find(".mastery-chapter-card__toggle").trigger("click");
    const expanded = wrapper.findAll(".mastery-chapter-card")[0]!;
    expect(
      expanded.find(".mastery-chapter-card__details .mastery-bar").classes(),
    ).toContain("mastery-tone--mid");
    expect(
      expanded
        .find(".mastery-chapter-card__details .mastery-chapter-card__history")
        .exists(),
    ).toBe(true);
    expect(
      expanded
        .find(".mastery-chapter-card__summary .mastery-chapter-card__history")
        .exists(),
    ).toBe(false);
    wrapper.unmount();
  });

  it("尚无已作答考点时平均掌握度显示占位符而不是 0%", async () => {
    const fixture = overviewFixture();
    fixture.subjects[0]!.knowledge_points = [
      {
        ...fixture.subjects[0]!.knowledge_points[2]!,
      },
    ];
    vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue(fixture);
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find(".mastery-ring--lg").text()).toContain("—");
    expect(wrapper.find(".mastery-ring--lg").attributes("aria-label")).toContain(
      "平均掌握度 暂无",
    );
    expect(wrapper.text()).toContain("已作答 0 个 · 待加强 0 个 · 未学习 1 个");
    expect(wrapper.text()).not.toContain("平均掌握度 0%");
    wrapper.unmount();
  });

  it("概览加载失败显示错误并可重试", async () => {
    vi.mocked(masteryApi.getMasteryOverview)
      .mockRejectedValueOnce(new ApiError(503, "REQUEST_FAILED", "掌握度暂时不可用"))
      .mockResolvedValueOnce(overviewFixture());
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find(".mastery-load-error [role=alert]").text()).toContain(
      "掌握度暂时不可用",
    );
    expect(wrapper.find(".mastery-card").exists()).toBe(false);
    expect(wrapper.find(".learning-metrics").exists()).toBe(true);
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "重试")!
      .trigger("click");
    await flushPromises();
    expect(masteryApi.getMasteryOverview).toHaveBeenCalledTimes(2);
    expect(wrapper.find(".mastery-load-error [role=alert]").exists()).toBe(false);
    expect(wrapper.findAll(".mastery-card").length).toBe(2);
    const firstCard = wrapper.find(".mastery-chapter-card").text().replace(/\s+/g, " ");
    expect(firstCard).toContain("循环与遍历");
    expect(firstCard).toContain("第 1 章");
    expect(firstCard).toContain("2/2");
    expect(firstCard).toContain("已评估考点");
    expect(firstCard).toContain("60%");
    wrapper.unmount();
  });

  it("掌握度历史加载失败在抽屉内显示错误且不影响概览", async () => {
    vi.mocked(masteryApi.getMasteryHistory).mockRejectedValueOnce(
      new ApiError(500, "SERVER_ERROR", "历史读取失败"),
    );
    const wrapper = mountView();
    await flushPromises();

    await wrapper
      .findAll("button")
      .find((button) => button.text().startsWith("查看历史"))!
      .trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="dialog"] [role="alert"]').text()).toContain(
      "历史读取失败",
    );
    expect(wrapper.findAll(".mastery-card").length).toBe(2);
    const firstCard = wrapper.find(".mastery-chapter-card").text().replace(/\s+/g, " ");
    expect(firstCard).toContain("循环与遍历");
    expect(firstCard).toContain("第 1 章");
    expect(firstCard).toContain("2/2");
    expect(firstCard).toContain("已评估考点");
    expect(firstCard).toContain("60%");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "关闭")!
      .trigger("click");
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    wrapper.unmount();
  });

  it("展示学情看板指标、周报对比、趋势数据点与学习入口", async () => {
    vi.mocked(masteryApi.getLearningReport).mockImplementation((days) =>
      Promise.resolve(days === 7 ? filledWeekReport() : makeReport({ days: 30 })),
    );
    const wrapper = mountView();
    await flushPromises();

    expect(masteryApi.getLearningReport).toHaveBeenCalledWith(30, undefined);
    await wrapper
      .findAll(".learning-range__btn")
      .find((button) => button.text() === "近 7 天")!
      .trigger("click");
    await flushPromises();
    expect(masteryApi.getLearningReport).toHaveBeenLastCalledWith(7, undefined);
    const board = wrapper.find(".learning-board");
    expect(board.exists()).toBe(true);
    // 课程下拉已移入看板标题行，原筛选栏不再重复出现。
    expect(
      board.find('.learning-board__head select[aria-label="选择课程"]').exists(),
    ).toBe(true);
    expect(wrapper.find(".mastery-filters select").exists()).toBe(false);

    const metrics = wrapper.findAll(".learning-metric");
    expect(metrics).toHaveLength(4);
    expect(metrics[0].text()).toContain("练习天数");
    expect(metrics[0].text()).toContain("5 天");
    expect(metrics[1].text()).toContain("累计作答");
    expect(metrics[1].text()).toContain("12 题");
    expect(metrics[1].text()).not.toContain("累计正确率");
    expect(metrics[2].text()).toContain("近 7 天正确率");
    expect(metrics[2].text()).toContain("67%");
    expect(metrics[2].text()).not.toContain("近 7 天作答");
    expect(metrics[3].text()).toContain("错题消化率");
    expect(metrics[3].text()).toContain("57%");
    expect(metrics[3].text()).not.toContain("已掌握");

    // 看板头部标题恢复「学习总览」；热力卡标签为「过去一年作答 N 题」并位于头部（近 7 天/近 30 天）上方。
    const boardHead = wrapper.find(".learning-board__head");
    expect(boardHead.find("h2").text()).toBe("学习总览");
    const controls = wrapper.find(".learning-board__controls");
    expect(controls.text()).toContain("近 7 天");
    expect(controls.text()).toContain("近 30 天");
    const activityCard = wrapper.find(".learning-activity");
    expect(activityCard.exists()).toBe(true);
    expect(activityCard.find(".learning-board__total").text()).toBe("过去一年作答 8 题");
    expect(activityCard.text()).not.toContain("每日作答");
    expect(activityCard.text()).toContain("作答 2 天");
    expect(activityCard.text()).toContain("连续打卡 1 天");
    expect(
      activityCard.element.compareDocumentPosition(boardHead.element) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      activityCard.element.compareDocumentPosition(controls.element) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    const metricsStrip = wrapper.find(".learning-metrics");
    expect(
      activityCard.element.compareDocumentPosition(metricsStrip.element) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(activityCard.findAll(".activity-heatmap__cell[data-date]")).toHaveLength(14);
    const activeCell = activityCard.find(
      '.activity-heatmap__cell[data-date="2026-12-12"]',
    );
    expect(activeCell.attributes("data-answered")).toBe("6");
    expect(activeCell.attributes("data-correct-rate")).toBe("0.5");
    expect(activeCell.classes()).toContain("activity-heatmap__cell--level-2");
    await activeCell.trigger("mouseenter");
    expect(activityCard.find(".activity-heatmap__tooltip").text()).toBe(
      "12 月 12 日 · 作答 6 题 · 正确率 50%",
    );
    await activeCell.trigger("click");
    expect(pushMock).toHaveBeenCalledWith({
      path: "/history",
      query: { date: "2026-12-12" },
    });
    expect(
      activityCard.find('.activity-heatmap__cell[data-date="2026-12-13"]').classes(),
    ).toContain("activity-heatmap__cell--level-0");

    const trendText = wrapper.find(".learning-trend").text().replace(/\s+/g, " ");
    expect(trendText).toContain("正确率趋势");
    expect(trendText).toContain("近 7 天作答 6 题，正确率 67%");
    const buttons = wrapper.findAll(".learning-range__btn");
    expect(buttons.map((button) => button.text())).toEqual(["近 7 天", "近 30 天"]);
    expect(buttons[0].attributes("aria-pressed")).toBe("true");
    expect(buttons[1].attributes("aria-pressed")).toBe("false");
    expect(buttons[0].attributes("disabled")).toBeUndefined();
    expect(buttons[1].attributes("disabled")).toBeUndefined();

    const svg = wrapper.find(".learning-trend__svg");
    expect(svg.attributes("role")).toBe("img");
    expect(svg.attributes("aria-label")).toBe(
      "近 7 天正确率趋势：作答 6 题，正确率 67%",
    );
    const circles = wrapper.findAll(".learning-trend__points circle");
    expect(circles).toHaveLength(3);
    expect(circles[0].find("title").text()).toBe(
      "2026-12-21：作答 2 题，正确率 50%",
    );
    expect(circles[1].find("title").text()).toBe(
      "2026-12-23：作答 3 题，正确率 100%",
    );
    expect(wrapper.find(".learning-trend__line").exists()).toBe(true);
    expect(
      wrapper.findAll(".learning-trend__axis text").map((node) => node.text()),
    ).toEqual([
      "12-20",
      "12-21",
      "12-22",
      "12-23",
      "12-24",
      "12-25",
      "12-26",
    ]);
    expect(wrapper.findAll(".learning-trend__chart ol li")).toHaveLength(3);

    // 难度标定观测已从学生端移除。
    expect(wrapper.find(".learning-calibration").exists()).toBe(false);
    expect(wrapper.find(".learning-calibration-empty").exists()).toBe(false);
    expect(trendText).not.toContain("难度校准");

    const weekly = wrapper.find(".learning-weekly");
    expect(weekly.exists()).toBe(true);
    expect(weekly.find("#learning-weekly-title").text()).toBe("本周与上周对比");
    const weeklyText = weekly.text().replace(/\s+/g, " ");
    expect(weeklyText).toContain("本期 12-21–12-26");
    expect(weeklyText).toContain("上期 12-15–12-20");
    expect(weeklyText).not.toContain("与本期开始前同一批考点比较");
    const weeklyMetrics = weekly.findAll(".learning-weekly__metric");
    expect(weeklyMetrics).toHaveLength(4);
    const answeredText = weeklyMetrics[0]!.text().replace(/\s+/g, " ");
    expect(answeredText).toContain("6 题");
    expect(answeredText).toContain("+4 题");
    expect(answeredText).toContain("上期");
    expect(answeredText).toContain("2");
    const answeredBars = weeklyMetrics[0]!.findAll(".learning-weekly__bar-row b");
    expect(answeredBars).toHaveLength(2);
    expect(answeredBars[0]!.attributes("style")).toContain("width: 100%");
    expect(answeredBars[1]!.attributes("style")).toContain("width: 33%");
    const rateText = weeklyMetrics[1]!.text().replace(/\s+/g, " ");
    expect(rateText).toContain("67%");
    expect(rateText).toContain("+17 个百分点");
    expect(rateText).toContain("上期");
    expect(rateText).toContain("50%");
    const daysText = weeklyMetrics[2]!.text().replace(/\s+/g, " ");
    expect(daysText).toContain("2 天");
    expect(daysText).toContain("+1 天");
    expect(daysText).toContain("上期");
    expect(daysText).toContain("本期2");
    const masteryMetric = weeklyMetrics[3]!;
    expect(masteryMetric.text().replace(/\s+/g, " ")).toContain("掌握度净变化");
    expect(masteryMetric.text().replace(/\s+/g, " ")).toContain("+5%");
    expect(masteryMetric.find(".learning-weekly__diverging").exists()).toBe(true);
    expect(masteryMetric.find(".learning-weekly__diverging.is-up").exists()).toBe(true);
    expect(
      masteryMetric.find(".learning-weekly__diverging i").attributes("style"),
    ).toContain("width: 3%");
    const moveLists = weekly.findAll(".learning-weekly__moves > div");
    expect(moveLists).toHaveLength(2);
    expect(moveLists[0]!.find("li strong").text()).toBe("for 循环");
    expect(moveLists[0]!.find("li span").text()).toBe("70% → 50%");
    expect(moveLists[1]!.find("li strong").text()).toBe("函数定义");
    expect(moveLists[1]!.find("li span").text()).toBe("50% → 80%");
    expect(moveLists[0]!.find(".learning-weekly__move-track").exists()).toBe(true);
    const range = moveLists[0]!.find(".learning-weekly__move-track i");
    expect(range.attributes("style")).toContain("left: 50%");
    expect(range.attributes("style")).toContain("width: 20%");

    const links = wrapper.findAllComponents(RouterLinkStub);
    expect(links.map((link) => link.props("to"))).toEqual(["/wrong", "/recommendations"]);
    expect(links[0].text().replace(/\s+/g, " ")).toContain("错题本");
    expect(links[0].text()).toContain("待复习 3 题");
    expect(links[1].text().replace(/\s+/g, " ")).toContain("薄弱点推荐");
    wrapper.unmount();
  });

  it("无作答、无错题与无对比基线时展示占位与空态", async () => {
    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(makeReport());
    const wrapper = mountView();
    await flushPromises();

    const metrics = wrapper.findAll(".learning-metric");
    expect(metrics[0].text()).toContain("0 天");
    expect(metrics[1].text()).toContain("0 题");
    expect(metrics[1].text()).not.toContain("暂无作答");
    expect(metrics[2].text()).toContain("近 30 天正确率");
    expect(metrics[2].text()).toContain("—");
    expect(metrics[2].text()).not.toContain("近 30 天作答");
    expect(metrics[3].text()).toContain("—");
    expect(metrics[3].text()).not.toContain("暂无错题");
    expect(wrapper.find(".learning-trend").text()).toContain(
      "近 30 天还没有作答记录",
    );
    expect(wrapper.find(".learning-trend__svg").exists()).toBe(false);
    const weekly = wrapper.find(".learning-weekly");
    expect(weekly.exists()).toBe(true);
    expect(weekly.text()).toContain("暂无对比基线");
    expect(weekly.text()).toContain("本期无新迁入");
    expect(weekly.text()).toContain("本期暂无脱离");
    expect(weekly.findAll(".learning-weekly__moves li")).toHaveLength(0);
    const links = wrapper.findAllComponents(RouterLinkStub);
    const wrongLink = links.find((link) => link.props("to") === "/wrong");
    expect(wrongLink?.text().replace(/\s+/g, " ")).toContain("错题本");
    expect(wrongLink?.text()).toContain("暂无待复习错题");
    wrapper.unmount();
  });

  it("切换课程与时间范围会重新请求，并丢弃过期响应", async () => {
    const first = deferred<LearningReport>();
    const second = deferred<LearningReport>();
    const third = deferred<LearningReport>();
    vi.mocked(masteryApi.getLearningReport)
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise)
      .mockReturnValueOnce(third.promise);
    const wrapper = mountView();
    await flushPromises();

    expect(masteryApi.getLearningReport).toHaveBeenNthCalledWith(1, 30, undefined);
    expect(wrapper.find(".learning-board").text()).toContain("正在加载学情看板…");
    // 切换按钮保留在看板标题行不卸载，加载中禁用，避免焦点丢失与连点。
    const pendingButtons = wrapper.findAll(".learning-range__btn");
    expect(pendingButtons).toHaveLength(2);
    expect(pendingButtons[0].attributes("disabled")).toBeDefined();
    expect(pendingButtons[1].attributes("disabled")).toBeDefined();

    const select = wrapper.find('.learning-board__head select[aria-label="选择课程"]');
    await select.setValue("subject-1");
    expect(masteryApi.getLearningReport).toHaveBeenNthCalledWith(
      2,
      30,
      "subject-1",
    );

    second.resolve(
      makeReport({
        days: 30,
        subject: { id: "subject-1", name: "Python 程序设计" },
        practiceDays: 3,
      }),
    );
    await flushPromises();
    expect(wrapper.find(".learning-metric").text()).toContain("3 天");
    expect(
      wrapper.findAll(".learning-range__btn")[0].attributes("disabled"),
    ).toBeUndefined();

    await wrapper
      .findAll(".learning-range__btn")
      .find((button) => button.text() === "近 7 天")!
      .trigger("click");
    expect(masteryApi.getLearningReport).toHaveBeenNthCalledWith(
      3,
      7,
      "subject-1",
    );
    expect(wrapper.find(".learning-board").text()).toContain("正在加载学情看板…");
    expect(
      wrapper.findAll(".learning-range__btn")[0].attributes("disabled"),
    ).toBeDefined();

    const seventh = filledWeekReport();
    third.resolve({
      ...seventh,
      summary: { ...seventh.summary, practice_days: 4 },
    });
    await flushPromises();
    expect(wrapper.find(".learning-metric").text()).toContain("4 天");
    expect(
      wrapper.findAll(".learning-range__btn")[0].attributes("aria-pressed"),
    ).toBe("true");

    // 迟到的旧请求响应与错误都不覆盖当前看板。
    first.reject(new ApiError(503, "REPORT_UNAVAILABLE", "过期的失败响应"));
    await flushPromises();
    expect(wrapper.find(".learning-metric").text()).toContain("4 天");
    expect(wrapper.find(".learning-board [role=alert]").exists()).toBe(false);
    wrapper.unmount();
  });

  it("过期请求的错误不覆盖当前看板", async () => {
    const first = deferred<LearningReport>();
    const second = deferred<LearningReport>();
    vi.mocked(masteryApi.getLearningReport)
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise);
    const wrapper = mountView();
    await flushPromises();

    const select = wrapper.find('.learning-board__head select[aria-label="选择课程"]');
    await select.setValue("subject-1");
    second.resolve(
      makeReport({ days: 30, subject: { id: "subject-1", name: "Python 程序设计" } }),
    );
    await flushPromises();
    await flushPromises();
    expect(wrapper.find(".learning-metrics").exists()).toBe(true);

    first.reject(new ApiError(503, "REPORT_UNAVAILABLE", "过期失败"));
    await flushPromises();
    expect(wrapper.find(".learning-board [role=alert]").exists()).toBe(false);
    expect(wrapper.find(".learning-metrics").exists()).toBe(true);
    wrapper.unmount();
  });

  it("看板加载失败显示告警并可重试，不影响考点卡片", async () => {
    vi.mocked(masteryApi.getLearningReport)
      .mockRejectedValueOnce(new ApiError(503, "REPORT_UNAVAILABLE", "学情看板暂时不可用"))
      .mockResolvedValueOnce(filledWeekReport());
    const wrapper = mountView();
    await flushPromises();

    const alert = wrapper.find(".learning-board [role=alert]");
    expect(alert.text()).toContain("学情看板暂时不可用");
    expect(wrapper.find(".learning-metrics").exists()).toBe(false);
    expect(wrapper.findAll(".mastery-card")).toHaveLength(2);

    const retry = wrapper
      .find(".learning-board")
      .findAll("button")
      .find((button) => button.text() === "重试")!;
    await retry.trigger("click");
    await flushPromises();
    expect(masteryApi.getLearningReport).toHaveBeenCalledTimes(2);
    expect(wrapper.find(".learning-board [role=alert]").exists()).toBe(false);
    expect(wrapper.find(".learning-metrics").exists()).toBe(true);
    expect(wrapper.findAll(".mastery-card")).toHaveLength(2);
    wrapper.unmount();
  });

  it("概览加载失败不影响学情看板展示", async () => {
    vi.mocked(masteryApi.getMasteryOverview).mockRejectedValueOnce(
      new ApiError(503, "REQUEST_FAILED", "掌握度暂时不可用"),
    );
    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(filledWeekReport());
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find(".mastery-load-error [role=alert]").text()).toContain(
      "掌握度暂时不可用",
    );
    expect(wrapper.find(".learning-metrics").exists()).toBe(true);
    expect(wrapper.findAll(".learning-metric")[0].text()).toContain("5 天");
    wrapper.unmount();
  });
});


describe("学情看板稀疏趋势与移动端刻度", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue(overviewFixture());
    vi.mocked(masteryApi.getMasteryHistory).mockResolvedValue(historyFixture());
    vi.mocked(masteryApi.getLearningActivity).mockResolvedValue(activityFixture());
    vi.mocked(knowledgeApi.listTree).mockResolvedValue({
      subjects: [],
      relations: [],
    });
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      generated_at: "2026-12-30T00:00:00Z",
      items: [],
    });
  });

  it("仅 1 个有效作答日期也统一绘制折线图而不是文字摘要", async () => {
    const points = emptyTrend(7);
    points[6] = { date: points[6]!.date, answered: 3, correct: 2, correct_rate: 2 / 3 };
    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(
      makeReport({
        days: 7,
        trend: points,
        practiceDays: 1,
        totalAnswered: 3,
        overallCorrectRate: 2 / 3,
        windowCorrectRate: 2 / 3,
        todayAnswered: 3,
        streakDays: 1,
      }),
    );
    const wrapper = mountView();
    await flushPromises();
    const trend = wrapper.find(".learning-trend");
    expect(trend.find(".learning-trend__sparse").exists()).toBe(false);
    const svg = trend.find(".learning-trend__svg");
    expect(svg.exists()).toBe(true);
    const circles = trend.findAll(".learning-trend__points circle");
    expect(circles).toHaveLength(1);
    expect(circles[0]!.find("title").text()).toBe("2026-12-26：作答 3 题，正确率 67%");
    expect(trend.find(".learning-trend__line").exists()).toBe(false);
    expect(trend.findAll(".learning-trend__axis text")).toHaveLength(7);
    wrapper.unmount();
  });

  it("移动端减少横轴刻度数量而不是压缩全部标签", async () => {
    const original = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { value: 375, configurable: true });
    const points = emptyTrend(7);
    points[0] = { date: points[0]!.date, answered: 2, correct: 1, correct_rate: 0.5 };
    points[3] = { date: points[3]!.date, answered: 2, correct: 2, correct_rate: 1 };
    points[6] = { date: points[6]!.date, answered: 2, correct: 1, correct_rate: 0.5 };
    vi.mocked(masteryApi.getLearningReport).mockResolvedValue(
      makeReport({
        days: 7,
        trend: points,
        practiceDays: 3,
        totalAnswered: 6,
        overallCorrectRate: 2 / 3,
        windowCorrectRate: 2 / 3,
        todayAnswered: 2,
        streakDays: 1,
      }),
    );
    try {
      const wrapper = mountView();
      await flushPromises();
      const ticks = wrapper
        .findAll(".learning-trend__axis text")
        .map((node) => node.text());
      expect(ticks).toHaveLength(3);
      expect(ticks[0]).toBe(points[0]!.date.slice(5));
      expect(ticks[2]).toBe(points[6]!.date.slice(5));
      wrapper.unmount();
    } finally {
      Object.defineProperty(window, "innerWidth", { value: original, configurable: true });
    }
  });
});
