import { mount } from "@vue/test-utils";
import { nextTick } from "vue";
import { describe, expect, it } from "vitest";

import ActivityHeatmap from "./ActivityHeatmap.vue";

function days(count: number, start = "2026-12-01") {
  const base = Date.parse(`${start}T00:00:00Z`);
  const rates = [0.5, 0.8, 0.75, 0.4];
  return Array.from({ length: count }, (_, index) => {
    const date = new Date(base + index * 86400000).toISOString().slice(0, 10);
    const answered = index === 0 ? 1 : index === 1 ? 5 : index === 2 ? 12 : index === 3 ? 25 : 0;
    return { date, answered, correct_rate: answered > 0 ? (rates[index] ?? 0.5) : null };
  });
}

describe("ActivityHeatmap", () => {
  it("按周分列渲染格子、等级、月份标签与无障碍摘要", () => {
    const wrapper = mount(ActivityHeatmap, {
      props: { days: days(14), label: "近两周每日作答热力图" },
    });
    const cells = wrapper.findAll(".activity-heatmap__cell[data-date]");
    expect(cells).toHaveLength(14);
    expect(cells[0]!.element.tagName).toBe("BUTTON");
    expect(cells[0]!.classes()).toContain("activity-heatmap__cell--level-1");
    expect(cells[1]!.classes()).toContain("activity-heatmap__cell--level-2");
    expect(cells[2]!.classes()).toContain("activity-heatmap__cell--level-3");
    expect(cells[3]!.classes()).toContain("activity-heatmap__cell--level-4");
    expect(cells[4]!.classes()).toContain("activity-heatmap__cell--level-0");
    expect(cells[0]!.attributes("aria-label")).toBe(
      "12 月 1 日，作答 1 题，正确率 50%",
    );
    expect(cells[4]!.attributes("aria-label")).toBe("12 月 5 日，未作答");
    expect(wrapper.findAll(".activity-heatmap__column").length).toBeGreaterThanOrEqual(2);
    expect(wrapper.findAll(".activity-heatmap__month").map((item) => item.text())).toEqual([
      "12月",
    ]);
    expect(wrapper.find(".activity-heatmap__legend").exists()).toBe(true);
    expect(wrapper.attributes("role")).toBe("group");
    expect(wrapper.attributes("aria-label")).toBe(
      "近两周每日作答热力图：共作答 43 题，作答 4 天",
    );
    // 周一为每周第一行：2026-12-01 是周二，因此第一天前面补 1 个空位。
    const firstColumn = wrapper.findAll(".activity-heatmap__column")[0]!;
    expect(firstColumn.findAll(".activity-heatmap__cell")).toHaveLength(7);
    expect(firstColumn.findAll(".activity-heatmap__cell--blank")).toHaveLength(1);
  });

  it("设置 weeks 时按整周列裁剪为最近 N 周且不产生多余尾列", () => {
    const wrapper = mount(ActivityHeatmap, {
      props: { days: days(30), weeks: 2 },
    });
    const cells = wrapper.findAll(".activity-heatmap__cell[data-date]");
    // 2026-12-30 是周三，向前取 2 列（12-21 周一至 12-30 周三）共 10 个日期格。
    expect(cells).toHaveLength(10);
    expect(cells[0]!.attributes("data-date")).toBe("2026-12-21");
    expect(cells[9]!.attributes("data-date")).toBe("2026-12-30");
    expect(wrapper.findAll(".activity-heatmap__column")).toHaveLength(2);
    expect(wrapper.attributes("aria-label")).toBe("每日作答热力图：共作答 0 题，作答 0 天");
  });

  it("悬停与聚焦展示纸感 tooltip，离开后隐藏", async () => {
    const wrapper = mount(ActivityHeatmap, {
      props: { days: days(14) },
    });
    const first = wrapper.find('.activity-heatmap__cell[data-date="2026-12-02"]');
    await first.trigger("mouseenter");
    expect(wrapper.find(".activity-heatmap__tooltip").text()).toBe(
      "12 月 2 日 · 作答 5 题 · 正确率 80%",
    );
    await wrapper.find(".activity-heatmap").trigger("mouseleave");
    expect(wrapper.find(".activity-heatmap__tooltip").exists()).toBe(false);

    const empty = wrapper.find('.activity-heatmap__cell[data-date="2026-12-05"]');
    await empty.trigger("focus");
    expect(wrapper.find(".activity-heatmap__tooltip").text()).toBe("12 月 5 日 · 未作答");
  });

  it("点击格子派发日期，支持方向键按周与按日移动焦点", async () => {
    const wrapper = mount(ActivityHeatmap, {
      props: { days: days(14) },
      attachTo: document.body,
    });
    const last = wrapper.find('.activity-heatmap__cell[data-date="2026-12-14"]');
    expect(last.attributes("tabindex")).toBe("0");
    expect(
      wrapper.find('.activity-heatmap__cell[data-date="2026-12-13"]').attributes("tabindex"),
    ).toBe("-1");
    await wrapper.find('.activity-heatmap__cell[data-date="2026-12-12"]').trigger("click");
    expect(wrapper.emitted("select")).toEqual([["2026-12-12"]]);

    (last.element as HTMLElement).focus();
    await wrapper.find(".activity-heatmap").trigger("keydown", { key: "ArrowLeft" });
    await nextTick();
    expect(
      wrapper.find('.activity-heatmap__cell[data-date="2026-12-07"]').attributes("tabindex"),
    ).toBe("0");
    expect((document.activeElement as HTMLElement).dataset.date).toBe("2026-12-07");

    await wrapper.find(".activity-heatmap").trigger("keydown", { key: "ArrowUp" });
    await nextTick();
    expect((document.activeElement as HTMLElement).dataset.date).toBe("2026-12-06");

    await wrapper.find(".activity-heatmap").trigger("keydown", { key: "ArrowDown" });
    await nextTick();
    expect((document.activeElement as HTMLElement).dataset.date).toBe("2026-12-07");

    await wrapper.find(".activity-heatmap").trigger("keydown", { key: "ArrowRight" });
    await nextTick();
    expect((document.activeElement as HTMLElement).dataset.date).toBe("2026-12-14");
    wrapper.unmount();
  });
});
