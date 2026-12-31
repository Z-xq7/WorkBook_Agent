import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import ReviewDetailDrawer from "./ReviewDetailDrawer.vue";
import { reviewQuestion } from "./reviewFixture";

describe("review detail drawer", () => {
  it("pending detail offers publish edit reject and suspend", () => {
    const wrapper = mount(ReviewDetailDrawer, {
      props: {
        question: reviewQuestion,
        queue: "pending",
        mutating: false,
        error: "",
        notice: "",
      },
    });

    expect(wrapper.text()).toContain("break 结束整个循环");
    expect(wrapper.text()).toContain("4.6");
    expect(wrapper.find(".review-block--stem .question-stem").exists()).toBe(
      true,
    );
    expect(wrapper.find(".review-block--stem .review-block__label").text()).toBe(
      "题干",
    );
    expect(wrapper.find(".review-block--answer").text()).toContain("正确答案");
    expect(wrapper.find(".review-block--analysis").text()).toContain(
      "break 结束整个循环。",
    );
    expect(wrapper.find(".review-facts").text()).toContain("认知层次");
    expect(wrapper.find(".review-facts").text()).toContain("来源模型");
    expect(wrapper.find('[data-action="publish"]').exists()).toBe(true);
    expect(wrapper.find('[data-action="edit"]').exists()).toBe(true);
    expect(wrapper.find('[data-action="reject"]').exists()).toBe(true);
    expect(wrapper.find('[data-action="suspend"]').exists()).toBe(true);
  });

  it("revision detail shows saved restore target and actions", () => {
    const wrapper = mount(ReviewDetailDrawer, {
      props: {
        question: {
          ...reviewQuestion,
          status: "suspended",
          previous_status: "active",
          previous_visibility: "public",
        },
        queue: "revision",
        mutating: false,
        error: "",
        notice: "",
      },
    });

    expect(wrapper.text()).toContain("将恢复为：公共可用");
    expect(wrapper.find('[data-action="restore"]').exists()).toBe(true);
    expect(wrapper.find('[data-action="edit"]').exists()).toBe(true);
    expect(wrapper.find('[data-action="discard"]').exists()).toBe(true);
  });
});

describe("review detail drawer feedback section", () => {
  const feedbacks = {
    question_id: "question-1",
    items: [
      {
        id: "feedback-1",
        feedback_type: "wrong_knowledge_point" as const,
        feedback_type_label: "知识点标记有误",
        description: "主考点应为循环嵌套",
        status: "pending" as const,
        status_label: "待处理",
        resolution_kind: null,
        resolution_label: null,
        resolution_note: null,
        student: { id: "student-1", login: "student@example.com" },
        resolved_by_login: null,
        created_at: "2026-12-25T09:00:00Z",
        resolved_at: null,
        read_at: null,
      },
      {
        id: "feedback-2",
        feedback_type: "wrong_answer" as const,
        feedback_type_label: "答案错误",
        description: "答案不对",
        status: "rejected" as const,
        status_label: "不采纳",
        resolution_kind: null,
        resolution_label: null,
        resolution_note: "题干表述明确",
        student: { id: "student-2", login: "student2@example.com" },
        resolved_by_login: "admin@example.com",
        created_at: "2026-12-25T08:00:00Z",
        resolved_at: "2026-12-25T08:30:00Z",
        read_at: null,
      },
    ],
    summary: { pending: 1, adopted: 0, rejected: 1, by_type: [] },
  };

  it("lists feedbacks, shows resolved results and emits actions with note", async () => {
    const wrapper = mount(ReviewDetailDrawer, {
      props: {
        question: {
          ...reviewQuestion,
          status: "suspended",
          visibility: "private",
          previous_status: "active",
          previous_visibility: "public",
        },
        queue: "revision",
        mutating: false,
        error: "",
        notice: "",
        feedbacks,
      },
    });

    expect(wrapper.text()).toContain("待处理 1 · 已采纳 0 · 不采纳 1");
    expect(wrapper.text()).toContain("知识点标记有误");
    expect(wrapper.text()).toContain("student@example.com");
    expect(wrapper.text()).toContain("主考点应为循环嵌套");
    expect(wrapper.text()).toMatch(/处理结果：不采纳\s*·\s*题干表述明确/);
    expect(wrapper.text()).toContain("admin@example.com");
    expect(wrapper.text()).toContain("恢复原态");

    const noteInput = wrapper.find(
      'input[aria-label="反馈处理说明 知识点标记有误"]',
    );
    await noteInput.setValue(" 已调整考点 ");
    await wrapper.find('[data-feedback-action="adopt-edit"]').trigger("click");
    expect(wrapper.emitted("adopt-edit")?.[0]).toEqual([
      "feedback-1",
      "已调整考点",
    ]);
    await wrapper.find('[data-feedback-action="adopt-knowledge"]').trigger("click");
    expect(wrapper.emitted("adopt-knowledge")?.[0]).toEqual([
      "feedback-1",
      "已调整考点",
    ]);
    await wrapper.find('[data-feedback-action="reject"]').trigger("click");
    expect(wrapper.emitted("reject-feedback")?.[0]).toEqual([
      "feedback-1",
      "已调整考点",
    ]);
  });

  it("shows feedback loading, empty and error retry states", async () => {
    const baseProps = {
      question: reviewQuestion,
      queue: "pending" as const,
      mutating: false,
      error: "",
      notice: "",
    };
    const loading = mount(ReviewDetailDrawer, {
      props: { ...baseProps, feedbackLoading: true },
    });
    expect(loading.text()).toContain("正在加载题目反馈");

    const empty = mount(ReviewDetailDrawer, {
      props: {
        ...baseProps,
        feedbacks: {
          question_id: "question-1",
          items: [],
          summary: { pending: 0, adopted: 0, rejected: 0, by_type: [] },
        },
      },
    });
    expect(empty.text()).toContain("暂无学生反馈");

    const failed = mount(ReviewDetailDrawer, {
      props: { ...baseProps, feedbackError: "反馈加载失败" },
    });
    expect(failed.find('[role="alert"]').text()).toContain("反馈加载失败");
    await failed.findAll("button").find((item) => item.text() === "重试")!.trigger("click");
    expect(failed.emitted("retry-feedbacks")).toHaveLength(1);
  });
});

describe("review detail drawer reference questions", () => {
  it("shows reference points and code for coding questions", () => {
    const wrapper = mount(ReviewDetailDrawer, {
      props: {
        question: {
          ...reviewQuestion,
          type: "coding",
          options: [],
          answer: {
            reference_points: ["接收列表参数", "筛选偶数", "返回累加和"],
            reference_answer: "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)",
          },
        },
        queue: "pending",
        mutating: false,
        error: "",
        notice: "",
      },
    });
    expect(wrapper.text()).toContain("参考要点");
    expect(wrapper.text()).toContain("参考代码");
    expect(wrapper.text()).not.toContain("正确答案");
    expect(wrapper.findAll(".reference-point-list li")).toHaveLength(3);
    expect(wrapper.find("pre.result-code-block").text()).toContain("def sum_even(nums):");
  });

  it("shows reference answer label for short answer questions", () => {
    const wrapper = mount(ReviewDetailDrawer, {
      props: {
        question: {
          ...reviewQuestion,
          type: "short_answer",
          options: [],
          answer: {
            reference_points: ["要点一", "要点二", "要点三"],
            reference_answer: "break 结束整个循环。",
          },
        },
        queue: "pending",
        mutating: false,
        error: "",
        notice: "",
      },
    });
    expect(wrapper.text()).toContain("参考答案");
    expect(wrapper.find(".reference-answer-text").text()).toBe("break 结束整个循环。");
    expect(wrapper.text()).not.toContain("正确答案");
  });
});
