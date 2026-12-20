import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import ReviewQueueTable from "./ReviewQueueTable.vue";
import { reviewQuestion } from "./reviewFixture";

describe("review queue table", () => {
  it("renders quality stem primary point model version and status", () => {
    const wrapper = mount(ReviewQueueTable, {
      props: {
        items: [reviewQuestion],
        queue: "pending",
        selected: [],
        loading: false,
        total: 1,
        page: 1,
        size: 20,
      },
    });

    expect(wrapper.text()).toContain("4.60");
    expect(wrapper.text()).toContain(reviewQuestion.stem);
    expect(wrapper.text()).toContain("break 语句");
    expect(wrapper.text()).toContain("deepseek-flash");
    expect(wrapper.text()).toContain("v1");
    expect(wrapper.text()).toContain("待公共化");
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(true);
  });

  it("revision rows have no creation checkboxes", () => {
    const wrapper = mount(ReviewQueueTable, {
      props: {
        items: [{ ...reviewQuestion, status: "suspended" }],
        queue: "revision",
        selected: [],
        loading: false,
        total: 1,
        page: 1,
        size: 20,
      },
    });

    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false);
    expect(wrapper.text()).toContain("复核池");
  });
});
