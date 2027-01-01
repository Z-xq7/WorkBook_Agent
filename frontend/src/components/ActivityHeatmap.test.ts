import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import ActivityHeatmap from "./ActivityHeatmap.vue";

function days(count: number, start = "2026-12-01") {
  const base = Date.parse(`${start}T00:00:00Z`);
  return Array.from({ length: count }, (_, index) => {
    const date = new Date(base + index * 86400000).toISOString().slice(0, 10);
    const answered = index === 0 ? 1 : index === 1 ? 5 : index === 2 ? 12 : index === 3 ? 25 : 0;
    return { date, answered };
  });
}

describe("ActivityHeatmap", () => {
  it("按周分列渲染格子、等级、月份标签与无障碍摘要", () => {
    const wrapper = mount(ActivityHeatmap, {
      props: { days: days(14), label: "近两周每日作答热力图" },
    });
    const cells = wrapper.findAll(".activity-heatmap__cell[data-date]");
    expect(cells).toHaveLength(14);
    expect(cells[0]!.classes()).toContain("activity-heatmap__cell--level-1");
    expect(cells[1]!.classes()).toContain("activity-heatmap__cell--level-2");
    expect(cells[2]!.classes()).toContain("activity-heatmap__cell--level-3");
    expect(cells[3]!.classes()).toContain("activity-heatmap__cell--level-4");
    expect(cells[4]!.classes()).toContain("activity-heatmap__cell--level-0");
    expect(cells[0]!.attributes("title")).toBe("2026-12-01 · 作答 1 题");
    expect(wrapper.findAll(".activity-heatmap__column").length).toBeGreaterThanOrEqual(2);
    expect(wrapper.findAll(".activity-heatmap__month").map((item) => item.text())).toEqual([
      "12月",
    ]);
    expect(wrapper.find(".activity-heatmap__legend").exists()).toBe(true);
    expect(wrapper.attributes("role")).toBe("img");
    expect(wrapper.attributes("aria-label")).toBe(
      "近两周每日作答热力图：共作答 43 题，作答 4 天",
    );
    // 周一为每周第一行：2026-12-01 是周二，因此第一天前面补 1 个空位。
    const firstColumn = wrapper.findAll(".activity-heatmap__column")[0]!;
    expect(firstColumn.findAll(".activity-heatmap__cell")).toHaveLength(7);
    expect(firstColumn.findAll(".activity-heatmap__cell--blank")).toHaveLength(1);
  });

  it("设置 weeks 时只保留最近 N * 7 天的数据", () => {
    const wrapper = mount(ActivityHeatmap, {
      props: { days: days(30), weeks: 2 },
    });
    const cells = wrapper.findAll(".activity-heatmap__cell[data-date]");
    expect(cells).toHaveLength(14);
    expect(cells[0]!.attributes("data-date")).toBe("2026-12-17");
    expect(cells[13]!.attributes("data-date")).toBe("2026-12-30");
    expect(wrapper.attributes("aria-label")).toBe("每日作答热力图：共作答 0 题，作答 0 天");
  });
});
