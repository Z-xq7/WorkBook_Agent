import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { LearningTrendPoint } from "@/api/mastery";
import HomeWeekTrend from "./HomeWeekTrend.vue";

const DATES = [
  "2026-12-28",
  "2026-12-29",
  "2026-12-30",
  "2026-12-31",
  "2027-01-01",
  "2027-01-02",
  "2027-01-03",
];

function point(
  index: number,
  answered: number,
  correctRate: number | null,
): LearningTrendPoint {
  return {
    date: DATES[index]!,
    answered,
    correct: correctRate === null ? 0 : Math.round(answered * correctRate),
    correct_rate: correctRate,
  };
}

describe("HomeWeekTrend", () => {
  it("按作答数画柱、按连续有正确率的日期分段画折线并输出悬停文案", () => {
    const wrapper = mount(HomeWeekTrend, {
      props: {
        windowEnd: "2027-01-03",
        points: [
          point(0, 0, null),
          point(1, 4, 0.25),
          point(2, 0, null),
          point(3, 8, 0.5),
          point(4, 6, 1),
          point(5, 0, null),
          point(6, 2, 0),
        ],
      },
    });
    expect(wrapper.find(".home-week-trend__svg").attributes("aria-label")).toBe(
      "近 7 天作答与正确率：作答 20 题，正确率 55%",
    );
    expect(wrapper.findAll(".home-week-trend__bar-mark")).toHaveLength(4);
    expect(
      wrapper.findAll(".home-week-trend__value-label").map((node) => node.text()),
    ).toEqual(["4", "8", "6", "2"]);
    // 周二、周日各自孤立不连线；周四—周五连续两点形成唯一折线段。
    expect(wrapper.findAll(".home-week-trend__rate-dot")).toHaveLength(4);
    expect(wrapper.findAll(".home-week-trend__rate-line")).toHaveLength(1);
    expect(
      wrapper.findAll(".home-week-trend__day-label").map((node) => node.text()),
    ).toEqual(["一", "二", "三", "四", "五", "六", "今天"]);
    expect(wrapper.find(".home-week-trend__day-label.is-today").text()).toBe("今天");
    expect(wrapper.find(".home-week-trend__bar-mark.is-today").exists()).toBe(true);

    const hits = wrapper.findAll(".home-week-trend__hit");
    expect(hits).toHaveLength(7);
    expect(hits[0]!.attributes("aria-label")).toBe("周一，未作答");
    expect(hits[1]!.attributes("aria-label")).toBe("周二，作答 4 题，正确率 25%");
    expect(hits[1]!.find(".home-week-trend__tip").text()).toBe("周二 · 4 题 · 25%");
    expect(hits[0]!.find(".home-week-trend__tip").text()).toBe("周一 · 未作答");
    expect(hits[6]!.find(".home-week-trend__tip").text()).toBe("周日 · 2 题 · 0%");
  });

  it("全部未作答时只保留坐标轴与命中区", () => {
    const wrapper = mount(HomeWeekTrend, {
      props: {
        windowEnd: DATES[6]!,
        points: DATES.map((_, index) => point(index, 0, null)),
      },
    });
    expect(wrapper.find(".home-week-trend__svg").attributes("aria-label")).toBe(
      "近 7 天作答与正确率：暂无作答记录",
    );
    expect(wrapper.findAll(".home-week-trend__bar-mark")).toHaveLength(0);
    expect(wrapper.findAll(".home-week-trend__rate-dot")).toHaveLength(0);
    expect(wrapper.findAll(".home-week-trend__rate-line")).toHaveLength(0);
    expect(wrapper.findAll(".home-week-trend__value-label")).toHaveLength(0);
    expect(wrapper.findAll(".home-week-trend__hit")).toHaveLength(7);
  });
});
