import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import * as masteryApi from "@/api/mastery";
import type { MasteryHistory, MasteryOverview } from "@/api/mastery";
import MasteryView from "./MasteryView.vue";

vi.mock("@/api/mastery", () => ({
  getMasteryOverview: vi.fn(),
  getMasteryHistory: vi.fn(),
}));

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

describe("学情报告页", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue(overviewFixture());
    vi.mocked(masteryApi.getMasteryHistory).mockResolvedValue(historyFixture());
  });

  it("平均掌握度仅按已作答考点计算，并展示中文层次与历史", async () => {
    const wrapper = mount(MasteryView);
    await flushPromises();

    const text = wrapper.text().replace(/\s+/g, " ");
    expect(text).toContain("学情报告");
    expect(text).toContain("60%");
    expect(text).toContain("平均掌握度按已作答考点计算：已作答 2 / 3 个考点。");
    expect(
      wrapper.find(".mastery-summary__item--weak dd").text(),
    ).toBe("1");
    expect(
      wrapper.find(".mastery-summary__item--good dd").text(),
    ).toBe("1");
    expect(
      wrapper
        .findAll(".mastery-summary__item")
        .at(-1)!
        .find("dd")
        .text(),
    ).toBe("1");
    expect(wrapper.findAll(".mastery-card").length).toBe(2);
    const firstCard = wrapper.find(".mastery-chapter-card").text().replace(/\s+/g, " ");
    expect(firstCard).toContain("循环与遍历");
    expect(firstCard).toContain("第 1 章");
    expect(firstCard).toContain("2 个考点");
    expect(firstCard).toContain("60%");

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

  it("尚无已作答考点时平均掌握度显示占位符而不是 0%", async () => {
    const fixture = overviewFixture();
    fixture.subjects[0]!.knowledge_points = [
      {
        ...fixture.subjects[0]!.knowledge_points[2]!,
      },
    ];
    vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue(fixture);
    const wrapper = mount(MasteryView);
    await flushPromises();

    expect(wrapper.find(".mastery-ring--lg").text()).toContain("—");
    expect(wrapper.find(".mastery-ring--lg").attributes("aria-label")).toContain(
      "平均掌握度 暂无",
    );
    expect(wrapper.text()).toContain("已作答 0 / 1 个考点");
    expect(wrapper.text()).not.toContain("平均掌握度 0%");
    wrapper.unmount();
  });

  it("概览加载失败显示错误并可重试", async () => {
    vi.mocked(masteryApi.getMasteryOverview)
      .mockRejectedValueOnce(new ApiError(503, "REQUEST_FAILED", "掌握度暂时不可用"))
      .mockResolvedValueOnce(overviewFixture());
    const wrapper = mount(MasteryView);
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain("掌握度暂时不可用");
    expect(wrapper.find(".mastery-card").exists()).toBe(false);
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "重试")!
      .trigger("click");
    await flushPromises();
    expect(masteryApi.getMasteryOverview).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.findAll(".mastery-card").length).toBe(2);
    const firstCard = wrapper.find(".mastery-chapter-card").text().replace(/\s+/g, " ");
    expect(firstCard).toContain("循环与遍历");
    expect(firstCard).toContain("第 1 章");
    expect(firstCard).toContain("2 个考点");
    expect(firstCard).toContain("60%");
    wrapper.unmount();
  });

  it("掌握度历史加载失败在抽屉内显示错误且不影响概览", async () => {
    vi.mocked(masteryApi.getMasteryHistory).mockRejectedValueOnce(
      new ApiError(500, "SERVER_ERROR", "历史读取失败"),
    );
    const wrapper = mount(MasteryView);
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
    expect(firstCard).toContain("2 个考点");
    expect(firstCard).toContain("60%");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "关闭")!
      .trigger("click");
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    wrapper.unmount();
  });
});
