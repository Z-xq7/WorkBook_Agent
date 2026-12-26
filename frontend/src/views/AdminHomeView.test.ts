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

function stats(poolTotal: number, pendingPublic: number) {
  return {
    overview: {
      pool_total: poolTotal,
      pending_public: pendingPublic,
      revision_backlog: 0,
      pending_feedback: 0,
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
    vi.mocked(presetApi.listAdminPresetPapers).mockResolvedValue({
      total: 4,
    } as never);
    vi.mocked(questionStatsApi.getQuestionStats).mockImplementation(
      async (subjectId: string) =>
        subjectId === "subject-a" ? stats(30, 6) : stats(10, 2),
    );
  });

  it("展示题库统计入口并保留其他管理入口", async () => {
    const wrapper = mountHome();
    await flushPromises();
    expect(wrapper.get("h1").text()).toBe("管理首页");
    expect(wrapper.find('a[data-to="/admin/question-stats"]').text()).toBe(
      "查看题库统计",
    );
    expect(wrapper.find('a[data-to="/admin/review"]').text()).toBe(
      "进入审核队列 →",
    );
    expect(wrapper.find('a[data-to="/admin/knowledge"]').exists()).toBe(true);
    expect(wrapper.find('a[data-to="/admin/preset-papers"]').exists()).toBe(
      true,
    );
    expect(wrapper.text()).toContain("题库治理");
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
    // 题库：30 + 10；待公共化：6 + 2；待审核与复核池来自全库队列。
    expect(text).toContain("40道题目 · 待公共化 8 道");
    expect(text).toContain("12道待公共化 · 复核池 3 道");
    expect(text).toContain("4份预置卷");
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
    wrapper.unmount();
  });
});
