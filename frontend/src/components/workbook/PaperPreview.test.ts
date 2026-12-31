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

  it("未生成时不编造题型和难度配比，且占位提示只出现一次", () => {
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
    expect(wrapper.text()).toContain("待预览");
    expect(wrapper.findAll(".paper-preview__empty")).toHaveLength(1);
    expect(wrapper.find(".paper-preview__empty").text()).toBe(
      "预览后显示真实配比",
    );
    expect(wrapper.text()).not.toContain("组卷后按实际统计");
    expect(wrapper.text()).not.toContain("50%");
  });

  it("手动编排语境使用待选题与加入题目提示", () => {
    const wrapper = mount(PaperPreview, {
      props: {
        subjectName: "Python 程序设计",
        paperKind: "题型专练",
        count: 0,
        typeBreakdown: [],
        difficultyBreakdown: [],
        strategyLabel: "预置题库编排",
        scopeLabel: "单选题",
        context: "manual",
      },
    });

    expect(wrapper.text()).toContain("待选题");
    expect(wrapper.text()).not.toContain("待预览");
    expect(wrapper.find(".paper-preview__empty").text()).toBe(
      "加入题目后显示真实配比",
    );
  });

  it("预置卷详情语境只展示真实结果，不出现待生成类占位", () => {
    const wrapper = mount(PaperPreview, {
      props: {
        subjectName: "Python 程序设计",
        paperKind: "题型专练",
        count: 0,
        typeBreakdown: [],
        difficultyBreakdown: [],
        strategyLabel: "预置题库",
        scopeLabel: "单选题",
        context: "detail",
      },
    });

    expect(wrapper.text()).toContain("0 题");
    expect(wrapper.find(".paper-preview__empty").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("待预览");
    expect(wrapper.text()).not.toContain("待选题");
    expect(wrapper.text()).not.toContain("待生成");
  });
});


describe("PaperPreview loading skeleton", () => {
  it("加载时展示与卷面结构一致的骨架占位", () => {
    const wrapper = mount(PaperPreview, {
      props: {
        subjectName: "Python 程序设计",
        paperKind: "自动组卷",
        count: 15,
        typeBreakdown: [],
        difficultyBreakdown: [],
        strategyLabel: "随机组卷",
        scopeLabel: "全课程",
        loading: true,
      },
    });
    expect(wrapper.find(".paper-preview__skeleton").exists()).toBe(true);
    expect(wrapper.find(".paper-preview__count").exists()).toBe(false);
    expect(wrapper.find(".paper-preview__facts").exists()).toBe(false);
  });
});
