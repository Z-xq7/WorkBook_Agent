import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import KnowledgeEditor from "@/components/knowledge/KnowledgeEditor.vue";
import type { KnowledgePoint } from "@/api/knowledge";


const point: KnowledgePoint = {
  id: "point-1",
  subject_id: "subject-1",
  chapter_id: "chapter-1",
  code: "loops.break",
  name: "break 语句",
  description: null,
  reference_difficulty: "basic",
  bloom_levels: ["remember", "apply"],
  sort_order: 1,
  is_active: true,
};

describe("knowledge management view controls", () => {
  it("renders only the four approved Chinese Bloom labels and limits selection to two", () => {
    const wrapper = mount(KnowledgeEditor, {
      props: {
        value: { kind: "point", record: point },
        submitting: false,
      },
    });

    const labels = wrapper.findAll(".bloom-option").map((item) => item.text());
    expect(labels).toEqual(["记忆", "理解", "应用", "分析"]);
    const inputs = wrapper.findAll<HTMLInputElement>(".bloom-option input");
    expect(inputs.filter((input) => input.element.disabled)).toHaveLength(2);
    expect(wrapper.text()).not.toContain("评价");
    expect(wrapper.text()).not.toContain("创造");
  });

  it("emits the canonical two-level selection on save", async () => {
    const wrapper = mount(KnowledgeEditor, {
      props: {
        value: { kind: "point", record: point },
        submitting: false,
      },
    });
    const inputs = wrapper.findAll<HTMLInputElement>(".bloom-option input");
    await inputs[0]!.setValue(false);
    await inputs[1]!.setValue(true);
    await wrapper.get("form").trigger("submit");

    expect(wrapper.emitted("save")?.[0]?.[0]).toMatchObject({
      bloom_levels: ["understand", "apply"],
    });
  });

  it("keeps at least one Bloom level selected", async () => {
    const singleLevelPoint = {
      ...point,
      bloom_levels: ["remember"] as KnowledgePoint["bloom_levels"],
    };
    const wrapper = mount(KnowledgeEditor, {
      props: {
        value: { kind: "point", record: singleLevelPoint },
        submitting: false,
      },
    });
    const inputs = wrapper.findAll<HTMLInputElement>(".bloom-option input");
    await inputs[0]!.setValue(false);
    await wrapper.get("form").trigger("submit");

    expect(wrapper.emitted("save")?.[0]?.[0]).toMatchObject({
      bloom_levels: ["remember"],
    });
  });
});
