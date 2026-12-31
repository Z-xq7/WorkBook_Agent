import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import ReviewQueueTable from "./ReviewQueueTable.vue";
import { reviewQuestion } from "./reviewFixture";

describe("review queue table", () => {
  it("renders audit fields while keeping model and version out of the queue", () => {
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
    expect(wrapper.text()).not.toContain("deepseek-flash");
    expect(wrapper.text()).not.toContain("v1");
    expect(wrapper.find(".review-score").text()).toBe("4.60");
    expect(wrapper.find(".review-score").attributes("title")).toContain("质量分");
    expect(wrapper.find(".review-score").classes()).not.toContain("review-score--low");
    expect(wrapper.find(".review-stem").attributes("title")).toBe(
      reviewQuestion.stem,
    );
    expect(wrapper.text()).toContain("待公共化");
    expect(wrapper.find('td[data-label="状态"] .tag').exists()).toBe(false);
    expect(wrapper.find('td[data-label="状态"] .review-status').exists()).toBe(false);
    expect(
      wrapper.find('td[data-label="状态"] .visually-hidden').text(),
    ).toBe("待公共化");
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
    expect(wrapper.find('td[data-label="状态"] .review-status').text()).toBe("已停用");
    expect(wrapper.find('td[data-label="状态"] .tag').exists()).toBe(false);
  });
});

describe("review queue feedback badge", () => {
  it("shows pending feedback count only when greater than zero", () => {
    const withFeedback = mount(ReviewQueueTable, {
      props: {
        items: [{ ...reviewQuestion, feedback_count: 2 }],
        queue: "revision",
        selected: [],
        loading: false,
        total: 1,
        page: 1,
        size: 20,
      },
    });
    expect(withFeedback.text()).toContain("待处理反馈 2");

    const withoutFeedback = mount(ReviewQueueTable, {
      props: {
        items: [{ ...reviewQuestion, feedback_count: 0 }],
        queue: "revision",
        selected: [],
        loading: false,
        total: 1,
        page: 1,
        size: 20,
      },
    });
    expect(withoutFeedback.text()).not.toContain("待处理反馈");
  });
});
