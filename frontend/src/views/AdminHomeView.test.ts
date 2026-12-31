import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as knowledgeApi from "@/api/knowledge";
import * as presetApi from "@/api/presetPapers";
import * as questionStatsApi from "@/api/questionStats";
import * as reviewApi from "@/api/review";
import AdminHomeView from "./AdminHomeView.vue";

vi.mock("@/api/knowledge", () => ({
  listTree: vi.fn(),
}));
vi.mock("@/api/review", () => ({
  listReviewQueue: vi.fn(),
}));
vi.mock("@/api/presetPapers", () => ({
  listAdminPresetPapers: vi.fn(),
}));
vi.mock("@/api/questionStats", () => ({
  getQuestionStats: vi.fn(),
}));

function stats(
  poolTotal: number,
  pendingPublic: number,
  pendingFeedback = 0,
) {
  return {
    overview: {
      pool_total: poolTotal,
      pending_public: pendingPublic,
      revision_backlog: 0,
      pending_feedback: pendingFeedback,
    },
  } as never;
}

function mountHome() {
  return mount(AdminHomeView, {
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

describe("管理首页", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(knowledgeApi.listTree).mockResolvedValue({
      subjects: [
        {
          id: "subject-a",
          code: "py-a",
          name: "课程 A",
          is_active: true,
          chapters: [
            {
              id: "chapter-a1",
              code: "a1",
              name: "章节一",
              is_active: true,
              knowledge_points: [
                { id: "kp-1", code: "a1.1", name: "考点一", is_active: true },
                { id: "kp-2", code: "a1.2", name: "考点二", is_active: false },
              ],
            },
            {
              id: "chapter-a2",
              code: "a2",
              name: "停用章节",
              is_active: false,
              knowledge_points: [
                { id: "kp-3", code: "a2.1", name: "考点三", is_active: true },
              ],
            },
          ],
        },
        {
          id: "subject-b",
          code: "py-b",
          name: "课程 B",
          is_active: true,
          chapters: [
            {
              id: "chapter-b1",
              code: "b1",
              name: "章节二",
              is_active: true,
              knowledge_points: [
                { id: "kp-4", code: "b1.1", name: "考点四", is_active: true },
              ],
            },
          ],
        },
        {
          id: "subject-off",
          code: "py-off",
          name: "停用课程",
          is_active: false,
          chapters: [
            {
              id: "chapter-off",
              code: "o1",
              name: "章节",
              is_active: true,
              knowledge_points: [
                {
                  id: "kp-off",
                  code: "o1.1",
                  name: "停用课程考点",
                  is_active: true,
                },
              ],
            },
          ],
        },
      ],
      relations: [],
    } as never);
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue({
      counts: { pending: 12, revision: 3 },
    } as never);
    vi.mocked(presetApi.listAdminPresetPapers).mockImplementation(
      async (params) =>
        ({ total: params?.status === "maintenance" ? 5 : 4 }) as never,
    );
    vi.mocked(questionStatsApi.getQuestionStats).mockImplementation(
      async (subjectId: string) =>
        subjectId === "subject-a" ? stats(30, 6, 2) : stats(10, 2, 1),
    );
  });

  it("展示三张待办卡片、三张概览卡片并保留其他管理入口", async () => {
    const wrapper = mountHome();
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("管理首页");
    expect(wrapper.get(".admin-todo__head").text()).toContain("待办事项");
    const todoCards = wrapper.findAll(".admin-todo-card");
    expect(todoCards).toHaveLength(3);
    expect(todoCards[0]!.text()).toContain("待审核题目");
    expect(todoCards[0]!.text()).toContain("12");
    expect(todoCards[0]!.text()).toContain("复核池 3 道");
    expect(todoCards[0]!.text()).toContain("去审核 →");
    expect(todoCards[0]!.attributes("data-to")).toBe("/admin/review");
    expect(todoCards[1]!.text()).toContain("待处理反馈");
    expect(todoCards[1]!.text()).toContain("3");
    expect(todoCards[1]!.text()).toContain("去处理 →");
    expect(todoCards[1]!.attributes("data-to")).toBe(
      "/admin/review?queue=revision",
    );
    expect(todoCards[2]!.text()).toContain("维护中预置卷");
    expect(todoCards[2]!.text()).toContain("5");
    expect(todoCards[2]!.text()).toContain("去查看 →");
    expect(todoCards[2]!.attributes("data-to")).toBe(
      "/admin/preset-papers?status=maintenance",
    );
    const statsSection = wrapper.get(".admin-stats-section");
    expect(statsSection.get(".admin-section-title").text()).toBe("数据概览");
    expect(statsSection.findAll(".admin-stat-card")).toHaveLength(3);
    expect(statsSection.findAll(".admin-stat-card__label").map((item) => item.text())).toEqual([
      "知识体系",
      "题库总量",
      "预置练习卷",
    ]);
    expect(presetApi.listAdminPresetPapers).toHaveBeenCalledWith({
      page: 1,
      size: 1,
      status: "maintenance",
    });
    expect(wrapper.find('a[data-to="/admin/question-stats"]').text()).toBe(
      "查看题库统计",
    );
    expect(
      wrapper
        .findAll('a[data-to="/admin/review"]')
        .some((link) => link.text() === "进入审核队列 →"),
    ).toBe(true);
    expect(wrapper.find('a[data-to="/admin/knowledge"]').exists()).toBe(true);
    expect(wrapper.find('a[data-to="/admin/preset-papers"]').exists()).toBe(
      true,
    );
    expect(wrapper.text()).toContain("题目审核与治理");
    expect(wrapper.text()).not.toContain("题库治理：处理待公共化题目");
    expect(wrapper.text()).not.toMatch(/余额|免费|付费/);
    wrapper.unmount();
  });

  it("按全部启用课程汇总题库与考点，不混入停用课程和停用考点", async () => {
    const wrapper = mountHome();
    await flushPromises();

    expect(questionStatsApi.getQuestionStats).toHaveBeenCalledTimes(2);
    expect(questionStatsApi.getQuestionStats).toHaveBeenCalledWith("subject-a");
    expect(questionStatsApi.getQuestionStats).toHaveBeenCalledWith("subject-b");
    const text = wrapper.text().replace(/\s+/g, " ");
    // 考点：课程 A 仅 1 个启用考点（章节停用或考点停用不计）+ 课程 B 1 个；停用课程不计。
    expect(text).toContain("2个考点 · 2 门启用课程");
    // 题库：30 + 10；待公共化：6 + 2；待处理反馈按启用课程汇总：2 + 1。
    expect(text).toContain("40道题目 · 待公共化 8 道");
    expect(text).toContain("4份预置卷");
    const todoCards = wrapper.findAll(".admin-todo-card");
    expect(todoCards[0]!.text()).toContain("复核池 3 道");
    expect(todoCards[1]!.find(".admin-todo-card__value").text()).toBe("3");
    expect(todoCards[2]!.find(".admin-todo-card__value").text()).toBe("5");
    wrapper.unmount();
  });

  it("任一启用课程统计失败时题库汇总显示占位符而非部分数字", async () => {
    vi.mocked(questionStatsApi.getQuestionStats).mockImplementation(
      async (subjectId: string) => {
        if (subjectId === "subject-a") return stats(30, 6);
        throw new Error("stats unavailable");
      },
    );
    const wrapper = mountHome();
    await flushPromises();
    const text = wrapper.text().replace(/\s+/g, " ");
    expect(text).toContain("—道题目 · 待公共化 — 道");
    expect(text).not.toContain("30 道题目");
    const todoCards = wrapper.findAll(".admin-todo-card");
    expect(todoCards[1]!.find(".admin-todo-card__value").text()).toBe("—");
    wrapper.unmount();
  });

  it("知识树加载失败时统计卡显示占位符", async () => {
    vi.mocked(knowledgeApi.listTree).mockRejectedValue(new Error("tree down"));
    const wrapper = mountHome();
    await flushPromises();
    const text = wrapper.text().replace(/\s+/g, " ");
    expect(text).toContain("—个考点 · — 门启用课程");
    expect(text).toContain("—道题目 · 待公共化 — 道");
    expect(questionStatsApi.getQuestionStats).not.toHaveBeenCalled();
    const todoCards = wrapper.findAll(".admin-todo-card");
    expect(todoCards[0]!.find(".admin-todo-card__value").text()).toBe("12");
    expect(todoCards[1]!.find(".admin-todo-card__value").text()).toBe("—");
    expect(todoCards[2]!.find(".admin-todo-card__value").text()).toBe("5");
    wrapper.unmount();
  });

  it("待办清空时显示已清空标签，不再显示数字高亮", async () => {
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue({
      counts: { pending: 0, revision: 0 },
    } as never);
    vi.mocked(presetApi.listAdminPresetPapers).mockResolvedValue({
      total: 0,
    } as never);
    vi.mocked(questionStatsApi.getQuestionStats).mockResolvedValue(
      stats(0, 0, 0),
    );
    const wrapper = mountHome();
    await flushPromises();

    const todoCards = wrapper.findAll(".admin-todo-card");
    expect(todoCards).toHaveLength(3);
    for (const card of todoCards) {
      expect(card.classes()).toContain("admin-todo-card--clear");
      expect(card.find(".admin-todo-card__value").text()).toBe("0");
      expect(card.find(".admin-todo-card__clear-tag").text()).toBe("已清空");
    }
    wrapper.unmount();
  });

  it("维护中预置卷查询失败只影响该待办卡", async () => {
    vi.mocked(presetApi.listAdminPresetPapers).mockImplementation(
      async (params) => {
        if (params?.status === "maintenance") {
          throw new Error("maintenance unavailable");
        }
        return { total: 4 } as never;
      },
    );
    const wrapper = mountHome();
    await flushPromises();

    const todoCards = wrapper.findAll(".admin-todo-card");
    expect(todoCards[2]!.find(".admin-todo-card__value").text()).toBe("—");
    expect(todoCards[2]!.find(".admin-todo-card__clear-tag").exists()).toBe(false);
    expect(todoCards[0]!.find(".admin-todo-card__value").text()).toBe("12");
    expect(todoCards[1]!.find(".admin-todo-card__value").text()).toBe("3");
    wrapper.unmount();
  });
});
