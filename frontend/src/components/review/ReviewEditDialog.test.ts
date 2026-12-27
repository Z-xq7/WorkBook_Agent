import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import ReviewEditDialog from "./ReviewEditDialog.vue";
import { reviewQuestion } from "./reviewFixture";

describe("review edit dialog", () => {
  it("submits whitelisted complete patch and preserves identity", async () => {
    const wrapper = mount(ReviewEditDialog, {
      props: {
        open: true,
        question: reviewQuestion,
        mutating: false,
        serverError: "",
      },
    });
    await wrapper.find('textarea[name="stem"]').setValue("修改后的题干");
    await wrapper.find('input[name="option-A"]').setValue("新生选项");
    await wrapper.find("form").trigger("submit");

    const payload = wrapper.emitted("submit")?.[0]?.[0] as Record<string, unknown>;
    expect(payload).toMatchObject({
      stem: "修改后的题干",
      answer: { correct_keys: ["A"] },
      difficulty: "basic",
      bloom_level: "understand",
    });
    expect(payload.options).toHaveLength(4);
    expect(payload).not.toHaveProperty("status");
    expect(payload).not.toHaveProperty("owner_id");
    expect(payload).not.toHaveProperty("version");
  });

  it("requires unique answer and explanation with visible validation", async () => {
    const wrapper = mount(ReviewEditDialog, {
      props: {
        open: true,
        question: reviewQuestion,
        mutating: false,
        serverError: "",
      },
    });
    await wrapper.find('textarea[name="analysis"]').setValue("");
    await wrapper.find("form").trigger("submit");

    expect(wrapper.emitted("submit")).toBeUndefined();
    expect(wrapper.get('[role="alert"]').text()).toContain("解析");
  });
});

describe("review edit dialog feedback labels", () => {
  it("supports custom heading and submit label", () => {
    const wrapper = mount(ReviewEditDialog, {
      props: {
        open: true,
        question: reviewQuestion,
        mutating: false,
        serverError: "",
        heading: "按反馈修改题目",
        submitLabel: "保存修改并采纳",
      },
    });
    expect(wrapper.text()).toContain("按反馈修改题目");
    expect(wrapper.find('button[type="submit"]').text()).toBe("保存修改并采纳");
  });
});

describe("review edit dialog reference questions", () => {
  const codingQuestion = {
    ...reviewQuestion,
    type: "coding" as const,
    options: [],
    answer: {
      reference_points: ["接收列表参数", "筛选偶数", "返回累加和"],
      reference_answer: "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)",
    },
  };

  it("edits reference points and code without option fields", async () => {
    const wrapper = mount(ReviewEditDialog, {
      props: { open: true, question: codingQuestion, mutating: false, serverError: "" },
    });
    expect(wrapper.find('input[name="option-A"]').exists()).toBe(false);
    expect(wrapper.find('select[name="answer"]').exists()).toBe(false);
    expect(
      wrapper.find('textarea[name="reference-answer"]').classes(),
    ).toContain("review-code-textarea");

    await wrapper
      .find('textarea[name="reference-points"]')
      .setValue("接收列表参数\n筛选偶数\n返回累加和\n处理空列表");
    await wrapper.find('textarea[name="reference-answer"]').setValue(
      "def sum_even(nums):\n    return sum((n for n in nums if n % 2 == 0), 0)",
    );
    await wrapper.find("form").trigger("submit");

    const payload = wrapper.emitted("submit")?.[0]?.[0] as Record<string, unknown>;
    expect(payload).toMatchObject({
      options: [],
      answer: {
        reference_points: ["接收列表参数", "筛选偶数", "返回累加和", "处理空列表"],
        reference_answer:
          "def sum_even(nums):\n    return sum((n for n in nums if n % 2 == 0), 0)",
      },
    });
  });

  it("validates reference point count and required reference answer", async () => {
    const wrapper = mount(ReviewEditDialog, {
      props: {
        open: true,
        question: {
          ...codingQuestion,
          answer: {
            reference_points: ["只有一条", "两条"],
            reference_answer: "def sum_even(nums):\n    return 0",
          },
        },
        mutating: false,
        serverError: "",
      },
    });
    await wrapper.find("form").trigger("submit");
    expect(wrapper.emitted("submit")).toBeUndefined();
    expect(wrapper.get('[role="alert"]').text()).toContain("3–5 条参考要点");

    await wrapper
      .find('textarea[name="reference-points"]')
      .setValue("接收列表参数\n筛选偶数\n返回累加和");
    await wrapper.find('textarea[name="reference-answer"]').setValue("   ");
    await wrapper.find("form").trigger("submit");
    expect(wrapper.emitted("submit")).toBeUndefined();
    expect(wrapper.get('[role="alert"]').text()).toContain("请填写参考代码");
  });

  it("shows reference answer label for short answer questions", () => {
    const wrapper = mount(ReviewEditDialog, {
      props: {
        open: true,
        question: {
          ...reviewQuestion,
          type: "short_answer",
          options: [],
          answer: {
            reference_points: ["要点一", "要点二", "要点三"],
            reference_answer: "参考答案内容",
          },
        },
        mutating: false,
        serverError: "",
      },
    });
    expect(wrapper.text()).toContain("参考答案");
    expect(wrapper.find("textarea[name='reference-answer']").classes()).not.toContain(
      "review-code-textarea",
    );
    expect(
      (wrapper.find('textarea[name="reference-points"]').element as HTMLTextAreaElement)
        .value,
    ).toBe("要点一\n要点二\n要点三");
  });
});
