import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { AttributionResult } from "@/api/attribution";
import AttributionPanel from "./AttributionPanel.vue";

const base: AttributionResult = {
  version: 1,
  conclusion: "prerequisite_weak",
  suspect_kp_id: "point-base",
  current_kp_id: "point-current",
  bloom_level: "understand",
  thresholds: { intervention: 0.6, attribution: 0.4 },
  reason: "当前考点掌握度为 28%，前驱「循环基础」仅 20%，建议先补前驱。",
  computed_at: "2026-12-15T08:00:00+00:00",
  evidence: [
    {
      kp_id: "point-current",
      kp_name: "循环应用",
      role: "current",
      bloom_level: "understand",
      mastery: 0.28,
      mastery_degraded: false,
      recent_accuracy: 0.4,
      recent_sample_count: 5,
      relation_strength: null,
    },
    {
      kp_id: "point-base",
      kp_name: "循环基础",
      role: "prerequisite",
      bloom_level: "understand",
      mastery: 0.2,
      mastery_degraded: false,
      recent_accuracy: 0.6,
      recent_sample_count: 5,
      relation_strength: 0.9,
    },
  ],
};

const labels = {
  prerequisite_weak: "疑似前驱薄弱",
  self_weak: "当前考点薄弱",
  insufficient_data: "证据不足",
  not_triggered: "无需触发归因",
} as const;

describe("归因诊断面板", () => {
  it.each(Object.entries(labels))("展示结论 %s 和两个独立阈值", (conclusion, label) => {
    const wrapper = mount(AttributionPanel, {
      props: {
        attribution: {
          ...base,
          conclusion: conclusion as AttributionResult["conclusion"],
        },
      },
    });

    expect(wrapper.text()).toContain(label);
    expect(wrapper.text()).toContain("干预阈值 60%");
    expect(wrapper.text()).toContain("归因阈值 40%");
    expect(wrapper.text()).toContain(base.reason);
  });

  it("展开证据后展示角色、掌握度、近期正确率、关系强度和降级标记", async () => {
    const wrapper = mount(AttributionPanel, {
      props: {
        attribution: {
          ...base,
          evidence: [
            base.evidence[0]!,
            {
              ...base.evidence[1]!,
              mastery: 0.325,
              mastery_degraded: true,
            },
          ],
        },
      },
    });
    await wrapper.get("details summary").trigger("click");

    expect(wrapper.text()).toContain("当前考点");
    expect(wrapper.text()).toContain("前驱考点");
    expect(wrapper.text()).toContain("理解");
    expect(wrapper.text()).toContain("28%");
    expect(wrapper.text()).toContain("近期正确率 40%（5 次）");
    expect(wrapper.text()).toContain("关系强度 90%");
    expect(wrapper.text()).toContain("降级汇总");
  });

  it("空归因显示立即诊断并在诊断中禁用", async () => {
    const wrapper = mount(AttributionPanel, {
      props: {
        attribution: null,
        allowDiagnose: true,
        diagnosing: false,
      },
    });

    expect(wrapper.text()).toContain("尚未诊断");
    await wrapper.get(".attribution-panel__head button").trigger("click");
    expect(wrapper.emitted("diagnose")).toHaveLength(1);
    await wrapper.setProps({ diagnosing: true });
    expect(
      (wrapper.get(".attribution-panel__head button").element as HTMLButtonElement)
        .disabled,
    ).toBe(true);
  });

  it("诊断失败保留旧结果并显示可访问错误", () => {
    const wrapper = mount(AttributionPanel, {
      props: {
        attribution: base,
        error: "诊断暂时不可用",
        allowDiagnose: true,
      },
    });

    expect(wrapper.text()).toContain("疑似前驱薄弱");
    expect(wrapper.get('[role="alert"]').text()).toContain("诊断暂时不可用");
  });
});
