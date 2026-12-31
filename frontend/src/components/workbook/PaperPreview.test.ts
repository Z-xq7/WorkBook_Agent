import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import PaperPreview from "./PaperPreview.vue";

describe("paper preview", () => {
  it("只展示传入的真实题量和配比", () => {
    const wrapper = mount(PaperPreview, {
      props: {
        subjectName: "Python 程序设计",
        paperKind: "自动组卷",
        count: 6,
        targetCount: 8,
        typeBreakdown: [
          { label: "单选题", count: 4 },
          { label: "判断题", count: 2 },
        ],
        difficultyBreakdown: [
          { label: "基础", count: 5 },
          { label: "提高", count: 1 },
          { label: "综合", count: 0 },
        ],
        strategyLabel: "掌握度驱动",
        scopeLabel: "全课程",
        statusLabel: "存在缺口",
        statusTone: "warning",
      },
    });

    expect(wrapper.text()).toContain("6 / 8 题");
    expect(wrapper.text()).toContain("单选题");
    expect(wrapper.text()).toContain("4");
    expect(wrapper.text()).toContain("判断");
    expect(wrapper.text()).toContain("掌握度驱动");
    expect(wrapper.text()).toContain("全课程");
  });

  it("未生成时不编造题型和难度配比", () => {
    const wrapper = mount(PaperPreview, {
      props: {
        subjectName: "Python 程序设计",
        paperKind: "自动组卷",
        count: 15,
        typeBreakdown: [],
        difficultyBreakdown: [],
        strategyLabel: "随机组卷",
        scopeLabel: "全课程",
      },
    });

    expect(wrapper.findAll(".paper-preview__breakdown li")).toHaveLength(0);
    expect(wrapper.text()).toContain("组卷后按实际题目统计");
    expect(wrapper.text()).not.toContain("50%");
  });
});
