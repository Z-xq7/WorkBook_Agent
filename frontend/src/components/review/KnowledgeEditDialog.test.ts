import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { KnowledgePoint } from "@/api/knowledge";
import KnowledgeEditDialog from "./KnowledgeEditDialog.vue";
import { reviewQuestion } from "./reviewFixture";

const points: KnowledgePoint[] = [
  {
    id: "point-1",
    subject_id: "subject-1",
    chapter_id: "chapter-1",
    code: "loops.break",
    name: "break 语句",
    description: null,
    reference_difficulty: "basic",
    bloom_levels: ["understand"],
    sort_order: 0,
    is_active: true,
  },
  {
    id: "point-2",
    subject_id: "subject-1",
    chapter_id: "chapter-1",
    code: "loops.continue",
    name: "continue 语句",
    description: null,
    reference_difficulty: "basic",
    bloom_levels: ["understand", "apply"],
    sort_order: 1,
    is_active: true,
  },
  {
    id: "point-3",
    subject_id: "subject-1",
    chapter_id: "chapter-1",
    code: "loops.old",
    name: "停用考点",
    description: null,
    reference_difficulty: "basic",
    bloom_levels: ["remember"],
    sort_order: 2,
    is_active: false,
  },
];

function mountDialog() {
  return mount(KnowledgeEditDialog, {
    props: {
      open: true,
      question: reviewQuestion,
      points,
      mutating: false,
      serverError: "",
    },
    global: {
      stubs: {
        RouterLink: { template: "<a><slot /></a>" },
      },
    },
  });
}

describe("题目考点调整弹窗", () => {
  it("预填当前主考点与关联考点，提交完整考点补丁", async () => {
    const wrapper = mountDialog();
    expect(
      (wrapper.find('select[name="primary-knowledge-point"]').element as HTMLSelectElement)
        .value,
    ).toBe("point-1");
    expect(
      (wrapper.find('input[name="knowledge-point-point-1"]').element as HTMLInputElement)
        .checked,
    ).toBe(true);
    expect(
      (wrapper.find('input[name="knowledge-point-point-3"]').element as HTMLInputElement)
        .disabled,
    ).toBe(true);

    await wrapper.find('input[name="knowledge-point-point-2"]').setValue(true);
    await wrapper.find('select[name="primary-knowledge-point"]').setValue("point-2");
    await wrapper.find("form").trigger("submit");

    expect(wrapper.emitted("submit")?.[0]?.[0]).toEqual({
      primary_knowledge_point_id: "point-2",
      knowledge_point_ids: ["point-1", "point-2"],
    });
    expect(wrapper.text()).toContain("前往知识体系管理");
  });

  it("取消主考点时清空主考点并提示必选", async () => {
    const wrapper = mountDialog();
    await wrapper.find('input[name="knowledge-point-point-1"]').setValue(false);
    await wrapper.find("form").trigger("submit");

    expect(wrapper.emitted("submit")).toBeUndefined();
    expect(wrapper.get('[role="alert"]').text()).toContain("请选择主考点");
  });

  it("展示服务端错误并保留当前选择", async () => {
    const wrapper = mount(KnowledgeEditDialog, {
      props: {
        open: true,
        question: reviewQuestion,
        points,
        mutating: false,
        serverError: "所选考点已停用",
      },
      global: {
        stubs: { RouterLink: { template: "<a><slot /></a>" } },
      },
    });
    expect(wrapper.get('[role="alert"]').text()).toContain("所选考点已停用");
    await wrapper.find('input[name="knowledge-point-point-2"]').setValue(true);
    expect(
      (wrapper.find('input[name="knowledge-point-point-2"]').element as HTMLInputElement)
        .checked,
    ).toBe(true);
  });
});

describe("题目考点调整弹窗加载失败", () => {
  it("shows points load error and emits retry", async () => {
    const wrapper = mount(KnowledgeEditDialog, {
      props: {
        open: true,
        question: reviewQuestion,
        points: [],
        mutating: false,
        serverError: "",
        pointsError: "课程考点加载失败，请稍后重试",
      },
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    expect(wrapper.get('[role="alert"]').text()).toContain("课程考点加载失败");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "重试加载考点")!
      .trigger("click");
    expect(wrapper.emitted("retry-points")).toHaveLength(1);
  });
});
