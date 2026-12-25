import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import * as knowledgeApi from "@/api/knowledge";
import type { KnowledgeTree, Subject } from "@/api/knowledge";
import * as statsApi from "@/api/questionStats";
import type { QuestionStats } from "@/api/questionStats";
import QuestionStatsView from "./QuestionStatsView.vue";

vi.mock("@/api/knowledge", () => ({
  listTree: vi.fn(),
}));

vi.mock("@/api/questionStats", () => ({
  getQuestionStats: vi.fn(),
}));

function subject(
  id: string,
  name: string,
  overrides: Partial<Subject> = {},
): Subject {
  return {
    id,
    code: id,
    name,
    description: null,
    sort_order: 0,
    is_active: true,
    ...overrides,
  };
}

function tree(subjects: Subject[]): KnowledgeTree {
  return { subjects, relations: [] };
}

function stats(
  subjectId: string,
  overrides: Partial<QuestionStats> = {},
): QuestionStats {
  return {
    subject: {
      id: subjectId,
      code: subjectId,
      name: `课程 ${subjectId}`,
      is_active: true,
    },
    overview: {
      pool_total: 7,
      pending_public: 3,
      revision_backlog: 3,
      pending_feedback: 2,
    },
    status_distribution: [
      { status: "generating", label: "生成中", count: 1 },
      { status: "auto_passed", label: "待公共化", count: 3 },
      { status: "active", label: "公共可用", count: 3 },
      { status: "suspended", label: "已停用", count: 1 },
      { status: "discarded", label: "已废弃", count: 1 },
    ],
    difficulty_distribution: [
      { difficulty: "basic", label: "基础", count: 4 },
      { difficulty: "intermediate", label: "提高", count: 2 },
      { difficulty: "advanced", label: "进阶", count: 1 },
    ],
    source_distribution: [
      { source: "ai", label: "AI 生成", count: 5 },
      { source: "human", label: "人工录入", count: 1 },
      { source: "import", label: "导入", count: 1 },
    ],
    knowledge_points: [
      {
        id: "kp-1",
        code: "funcs.def",
        name: "函数定义",
        chapter_id: "chapter-1",
        chapter_name: "函数基础",
        is_active: true,
        count: 4,
      },
      {
        id: "kp-2",
        code: "loops.empty",
        name: "空考点",
        chapter_id: "chapter-2",
        chapter_name: "循环结构",
        is_active: false,
        count: 0,
      },
    ],
    feedback_top: [
      {
        question_id: "question-1",
        stem_preview: "以下关于循环的说法正确的是……",
        type: "single_choice",
        type_label: "单选题",
        status: "active",
        status_label: "公共可用",
        visibility: "public",
        feedback_count: 3,
        pending_feedback_count: 1,
        top_feedback_type: "wrong_answer",
        top_feedback_type_label: "答案错误",
        latest_feedback_at: "2026-02-10T09:00:00Z",
      },
      {
        question_id: "question-2",
        stem_preview: "没有主要反馈类型的题目",
        type: "judge",
        type_label: "判断题",
        status: "suspended",
        status_label: "已停用",
        visibility: "private",
        feedback_count: 1,
        pending_feedback_count: 0,
        top_feedback_type: null,
        top_feedback_type_label: null,
        latest_feedback_at: "not-a-date",
      },
    ],
    ...overrides,
  };
}

function emptyStats(subjectId: string): QuestionStats {
  return stats(subjectId, {
    overview: {
      pool_total: 0,
      pending_public: 0,
      revision_backlog: 0,
      pending_feedback: 0,
    },
    status_distribution: [
      { status: "generating", label: "生成中", count: 0 },
      { status: "auto_passed", label: "待公共化", count: 0 },
      { status: "active", label: "公共可用", count: 0 },
      { status: "suspended", label: "已停用", count: 0 },
      { status: "discarded", label: "已废弃", count: 0 },
    ],
    difficulty_distribution: [
      { difficulty: "basic", label: "基础", count: 0 },
      { difficulty: "intermediate", label: "提高", count: 0 },
      { difficulty: "advanced", label: "进阶", count: 0 },
    ],
    source_distribution: [
      { source: "ai", label: "AI 生成", count: 0 },
      { source: "human", label: "人工录入", count: 0 },
      { source: "import", label: "导入", count: 0 },
    ],
    knowledge_points: [],
    feedback_top: [],
  });
}

function mountView() {
  return mount(QuestionStatsView, {
    global: {
      stubs: {
        RouterLink: {
          props: ["to"],
          template: "<a :data-to='to'><slot /></a>",
        },
      },
    },
  });
}

describe("题库统计页", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("默认选中第一门启用课程并展示概览、分布、考点与反馈 Top", async () => {
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(
      tree([
        subject("subject-disabled", "停用课程", { is_active: false }),
        subject("subject-active", "统计测试课程"),
      ]),
    );
    vi.mocked(statsApi.getQuestionStats).mockResolvedValue(
      stats("subject-active"),
    );
    const wrapper = mountView();
    await flushPromises();

    expect(knowledgeApi.listTree).toHaveBeenCalledWith(true);
    expect(statsApi.getQuestionStats).toHaveBeenCalledWith("subject-active");
    const select = wrapper.get<HTMLSelectElement>('select[aria-label="统计课程"]');
    expect(select.element.value).toBe("subject-active");

    const kpis = wrapper.findAll(".stats-kpi");
    expect(kpis).toHaveLength(4);
    expect(kpis[0]!.text()).toContain("有效题库题目");
    expect(kpis[0]!.text()).toContain("7");
    expect(kpis[1]!.text()).toContain("待公共化");
    expect(kpis[1]!.text()).toContain("3");
    expect(kpis[2]!.text()).toContain("复核池积压");
    expect(kpis[3]!.text()).toContain("待处理反馈");
    expect(kpis[3]!.text()).toContain("2");

    const text = wrapper.text();
    expect(text).toMatch(/基础\s*4 题 ·\s*57%/);
    expect(text).toMatch(/提高\s*2 题 ·\s*29%/);
    expect(text).toMatch(/进阶\s*1 题 ·\s*14%/);
    expect(text).toMatch(/AI 生成\s*5 题 ·\s*71%/);
    expect(text).toMatch(/人工录入\s*1 题 ·\s*14%/);
    expect(text).toMatch(/导入\s*1 题 ·\s*14%/);
    expect(text).toContain("全部未删除题目 9 道");
    expect(text).toMatch(/生成中\s*1 题 · 11%/);

    const kpRows = wrapper.findAll(".stats-kp-row");
    expect(kpRows).toHaveLength(2);
    expect(kpRows[0]!.text()).toContain("函数定义");
    expect(kpRows[0]!.text()).toContain("funcs.def");
    expect(kpRows[0]!.text()).toContain("函数基础");
    expect(kpRows[0]!.text()).toContain("4 题");
    expect(kpRows[1]!.text()).toContain("已停用");
    expect(kpRows[1]!.text()).toContain("0 题");
    expect(wrapper.find(".stats-kp-row__metric .stats-bar > span").attributes("style")).toContain(
      "width: 100%",
    );
    expect(wrapper.findAll(".stats-kp-row__metric .stats-bar > span")[1]!.attributes("style")).toContain(
      "width: 0%",
    );
    expect(wrapper.text()).toContain(
      "同一题可关联多个考点，考点题目数之和可能大于有效题库总数。",
    );

    const topItems = wrapper.findAll(".stats-top-item");
    expect(topItems).toHaveLength(2);
    expect(topItems[0]!.text()).toContain("1");
    expect(topItems[0]!.text()).toContain("以下关于循环的说法正确的是……");
    expect(topItems[0]!.text()).toContain("单选题");
    expect(topItems[0]!.text()).toContain("公共可用");
    expect(topItems[0]!.text()).toContain("反馈 3 条");
    expect(topItems[0]!.text()).toContain("待处理 1 条");
    expect(topItems[0]!.text()).toContain("主要类型：答案错误");
    expect(topItems[0]!.text()).toContain("最近反馈：");
    expect(topItems[1]!.text()).toContain("主要类型：暂无");
    expect(topItems[1]!.text()).toContain("最近反馈：not-a-date");
    expect(wrapper.find('a[data-to="/admin/review"]').exists()).toBe(true);
    expect(wrapper.text()).not.toMatch(/余额|免费|付费/);
    wrapper.unmount();
  });

  it("切换课程加载新统计并忽略过期响应", async () => {
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(
      tree([subject("subject-a", "课程甲"), subject("subject-b", "课程乙")]),
    );
    let resolveA: (value: QuestionStats) => void = () => {};
    vi.mocked(statsApi.getQuestionStats).mockImplementation((subjectId) => {
      if (subjectId === "subject-a") {
        return new Promise((resolve) => {
          resolveA = resolve;
        });
      }
      return Promise.resolve(
        stats("subject-b", {
          overview: {
            pool_total: 8,
            pending_public: 1,
            revision_backlog: 2,
            pending_feedback: 4,
          },
        }),
      );
    });
    const wrapper = mountView();
    await flushPromises();
    expect(statsApi.getQuestionStats).toHaveBeenCalledWith("subject-a");
    expect(wrapper.text()).toContain("正在加载题库统计…");

    await wrapper
      .get('select[aria-label="统计课程"]')
      .setValue("subject-b");
    await flushPromises();
    expect(statsApi.getQuestionStats).toHaveBeenLastCalledWith("subject-b");
    expect(wrapper.findAll(".stats-kpi")[0]!.text()).toContain("8");
    expect(wrapper.find(".stats-kpi-grid").text()).toContain("4");

    resolveA(
      stats("subject-a", {
        overview: {
          pool_total: 99,
          pending_public: 9,
          revision_backlog: 9,
          pending_feedback: 9,
        },
      }),
    );
    await flushPromises();
    expect(wrapper.find(".stats-kpi-grid").text()).toContain("8");
    expect(wrapper.find(".stats-kpi-grid").text()).not.toContain("99");
    wrapper.unmount();
  });

  it("过期请求失败不覆盖当前课程", async () => {
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(
      tree([subject("subject-a", "课程甲"), subject("subject-b", "课程乙")]),
    );
    let rejectA: (reason: unknown) => void = () => {};
    vi.mocked(statsApi.getQuestionStats).mockImplementation((subjectId) => {
      if (subjectId === "subject-a") {
        return new Promise((_resolve, reject) => {
          rejectA = reject;
        });
      }
      return Promise.resolve(stats("subject-b"));
    });
    const wrapper = mountView();
    await flushPromises();
    await wrapper
      .get('select[aria-label="统计课程"]')
      .setValue("subject-b");
    await flushPromises();
    expect(wrapper.find(".stats-content").exists()).toBe(true);

    rejectA(new ApiError(500, "INTERNAL_ERROR", "过期的错误"));
    await flushPromises();
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.find(".stats-content").exists()).toBe(true);
    wrapper.unmount();
  });

  it("统计加载失败显示错误并可重试，不保留旧课程数据", async () => {
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(
      tree([subject("subject-a", "课程甲"), subject("subject-b", "课程乙")]),
    );
    vi.mocked(statsApi.getQuestionStats)
      .mockResolvedValueOnce(
        stats("subject-a", {
          overview: {
            pool_total: 11,
            pending_public: 1,
            revision_backlog: 1,
            pending_feedback: 1,
          },
        }),
      )
      .mockRejectedValueOnce(
        new ApiError(500, "INTERNAL_ERROR", "题库统计暂时不可用"),
      )
      .mockResolvedValueOnce(stats("subject-b"));
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find(".stats-kpi-grid").text()).toContain("11");

    await wrapper
      .get('select[aria-label="统计课程"]')
      .setValue("subject-b");
    await flushPromises();
    const alert = wrapper.get('[role="alert"]');
    expect(alert.text()).toContain("题库统计暂时不可用");
    expect(wrapper.find(".stats-content").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("11");
    expect(wrapper.text()).not.toContain("暂无有效题目");

    await alert.get("button").trigger("click");
    await flushPromises();
    expect(statsApi.getQuestionStats).toHaveBeenCalledTimes(3);
    expect(statsApi.getQuestionStats).toHaveBeenLastCalledWith("subject-b");
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.findAll(".stats-kpi__value")[0]!.text()).toBe("7");
    wrapper.unmount();
  });

  it("课程列表加载失败可重试并自动加载默认课程统计", async () => {
    vi.mocked(knowledgeApi.listTree)
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce(tree([subject("subject-a", "课程甲")]));
    vi.mocked(statsApi.getQuestionStats).mockResolvedValue(
      stats("subject-a"),
    );
    const wrapper = mountView();
    await flushPromises();
    expect(statsApi.getQuestionStats).not.toHaveBeenCalled();
    const alert = wrapper.get('[role="alert"]');
    expect(alert.text()).toContain("课程列表加载失败，请稍后重试");

    await alert.get("button").trigger("click");
    await flushPromises();
    expect(knowledgeApi.listTree).toHaveBeenCalledTimes(2);
    expect(statsApi.getQuestionStats).toHaveBeenCalledWith("subject-a");
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.get<HTMLSelectElement>("select").element.value).toBe(
      "subject-a",
    );
    expect(wrapper.find(".stats-content").exists()).toBe(true);
    wrapper.unmount();
  });

  it("无课程时展示提示与知识体系入口且不请求统计", async () => {
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(tree([]));
    const wrapper = mountView();
    await flushPromises();
    expect(statsApi.getQuestionStats).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("暂无课程");
    expect(wrapper.find('a[data-to="/admin/knowledge"]').exists()).toBe(true);
    expect(wrapper.find(".stats-content").exists()).toBe(false);
    expect(wrapper.get("select").attributes("disabled")).toBeDefined();
    wrapper.unmount();
  });

  it("无启用课程时默认第一门课程；空数据展示各区域空状态", async () => {
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(
      tree([
        subject("subject-1", "课程一", { is_active: false }),
        subject("subject-2", "课程二", { is_active: false }),
      ]),
    );
    vi.mocked(statsApi.getQuestionStats).mockResolvedValue(
      emptyStats("subject-1"),
    );
    const wrapper = mountView();
    await flushPromises();
    expect(statsApi.getQuestionStats).toHaveBeenCalledWith("subject-1");
    expect(wrapper.get<HTMLSelectElement>("select").element.value).toBe(
      "subject-1",
    );
    const text = wrapper.text();
    expect(text.match(/暂无有效题目/g)).toHaveLength(2);
    const statusPanel = wrapper.get(
      'section[aria-labelledby="stats-status-title"]',
    );
    expect(statusPanel.text()).toContain("全部未删除题目 0 道");
    expect(statusPanel.text()).toContain("暂无题目");
    expect(text).toContain("该课程暂无考点");
    expect(text).toContain("暂无题目反馈");
    expect(text).not.toContain("同一题可关联多个考点");
    expect(wrapper.findAll(".stats-kpi__value").map((item) => item.text())).toEqual(
      ["0", "0", "0", "0"],
    );
    wrapper.unmount();
  });

  it("刷新统计时显示加载状态，刷新失败清空旧数据并可重试", async () => {
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(
      tree([subject("subject-a", "课程甲")]),
    );
    let rejectRefresh: (reason: unknown) => void = () => {};
    vi.mocked(statsApi.getQuestionStats)
      .mockResolvedValueOnce(
        stats("subject-a", {
          overview: {
            pool_total: 11,
            pending_public: 1,
            revision_backlog: 1,
            pending_feedback: 1,
          },
        }),
      )
      .mockImplementationOnce(
        () =>
          new Promise((_resolve, reject) => {
            rejectRefresh = reject;
          }),
      )
      .mockResolvedValueOnce(stats("subject-a"));
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find(".stats-kpi-grid").text()).toContain("11");

    const refreshButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "刷新统计")!;
    await refreshButton.trigger("click");
    expect(refreshButton.text()).toBe("正在刷新…");
    expect(refreshButton.attributes("disabled")).toBeDefined();
    expect(wrapper.find(".stats-kpi-grid").text()).toContain("11");

    rejectRefresh(new ApiError(500, "INTERNAL_ERROR", "刷新统计失败"));
    await flushPromises();
    const alert = wrapper.get('[role="alert"]');
    expect(alert.text()).toContain("刷新统计失败");
    expect(wrapper.find(".stats-content").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("11");
    expect(wrapper.text()).not.toContain("暂无有效题目");

    await alert.get("button").trigger("click");
    await flushPromises();
    expect(statsApi.getQuestionStats).toHaveBeenCalledTimes(3);
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.findAll(".stats-kpi__value")[0]!.text()).toBe("7");
    wrapper.unmount();
  });

  it("仅有生成中或已废弃题目时展示状态分布且有效题库分布为空", async () => {
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(
      tree([subject("subject-a", "课程甲")]),
    );
    const onlyExcluded = stats("subject-a", {
      overview: {
        pool_total: 0,
        pending_public: 0,
        revision_backlog: 0,
        pending_feedback: 0,
      },
      status_distribution: [
        { status: "generating", label: "生成中", count: 2 },
        { status: "auto_passed", label: "待公共化", count: 0 },
        { status: "active", label: "公共可用", count: 0 },
        { status: "suspended", label: "已停用", count: 0 },
        { status: "discarded", label: "已废弃", count: 1 },
      ],
      difficulty_distribution: [
        { difficulty: "basic", label: "基础", count: 0 },
        { difficulty: "intermediate", label: "提高", count: 0 },
        { difficulty: "advanced", label: "进阶", count: 0 },
      ],
      source_distribution: [
        { source: "ai", label: "AI 生成", count: 0 },
        { source: "human", label: "人工录入", count: 0 },
        { source: "import", label: "导入", count: 0 },
      ],
      knowledge_points: [],
      feedback_top: [],
    });
    vi.mocked(statsApi.getQuestionStats).mockResolvedValue(onlyExcluded);
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.text().match(/暂无有效题目/g)).toHaveLength(2);
    const statusPanel = wrapper.get(
      'section[aria-labelledby="stats-status-title"]',
    );
    expect(statusPanel.text()).toContain("全部未删除题目 3 道");
    expect(statusPanel.text()).toContain("生成中");
    expect(statusPanel.text()).toMatch(/2 题 · 67%/);
    expect(statusPanel.text()).toMatch(/1 题 · 33%/);
    expect(statusPanel.text()).not.toContain("暂无题目");
    expect(wrapper.findAll(".stats-kpi__value")[0]!.text()).toBe("0");
    wrapper.unmount();
  });
});
