import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import PracticeBlueprint from "./PracticeBlueprint.vue";
import type { PracticeBlueprintSummary } from "./practiceBlueprint";

const summary: PracticeBlueprintSummary = {
  subjectName: "Python 程序设计",
  selectedPointNames: ["for 循环", "while 循环"],
  totalCount: 8,
  typeCounts: [
    { label: "单选题", count: 5 },
    { label: "多选题", count: 3 },
  ],
  difficultyLabel: "提高",
  bloomLabels: ["理解", "应用"],
  ready: true,
};

describe("practice blueprint", () => {
  it("用真实配置显示蓝图，并把提交按钮放在蓝图底部", () => {
    const wrapper = mount(PracticeBlueprint, {
      props: {
        blueprint: summary,
        creating: false,
        conflictTaskId: null,
      },
    });

    expect(wrapper.text()).toContain("Python 程序设计");
    expect(wrapper.text()).toContain("8");
    expect(wrapper.text()).toContain("单选题");
    expect(wrapper.text()).toContain("多选题");
    expect(wrapper.text()).toContain("提高");
    const submit = wrapper.get('button[type="submit"]');
    expect(submit.attributes("form")).toBe("generation-form");
    expect(submit.attributes("disabled")).toBeUndefined();
  });

  it("配置未完成时禁用生成，并保留已有任务入口", async () => {
    const wrapper = mount(PracticeBlueprint, {
      props: {
        blueprint: { ...summary, selectedPointNames: [], ready: false },
        creating: false,
        conflictTaskId: "task-current",
      },
    });

    expect(wrapper.get('button[type="submit"]').attributes("disabled")).toBeDefined();
    expect(wrapper.text()).toContain("从左侧选择章节或考点");
    const existing = wrapper.get('[data-testid="view-existing-task"]');
    await existing.trigger("click");
    expect(wrapper.emitted("view-existing")).toHaveLength(1);
  });
});
