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
