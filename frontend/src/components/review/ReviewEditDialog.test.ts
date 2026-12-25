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
