import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as feedbackApi from "@/api/feedback";
import type { FeedbackItem, MyFeedbackPage } from "@/api/feedback";
import { ApiError } from "@/api/http";
import FeedbackView from "./FeedbackView.vue";

vi.mock("@/api/feedback", () => ({
  listMyFeedbacks: vi.fn(),
  markAllFeedbacksRead: vi.fn(),
  markFeedbackRead: vi.fn(),
}));

function item(overrides: Partial<FeedbackItem> = {}): FeedbackItem {
  return {
    id: "feedback-1",
    question_id: "question-1",
    question_stem_preview: "关于循环结构的说法哪项正确？",
    exercise_id: "exercise-1",
    feedback_type: "wrong_answer",
    feedback_type_label: "答案错误",
    description: "答案应为 B",
    status: "adopted",
    status_label: "已采纳",
    resolution_kind: "question_edit",
    resolution_label: "已修改题目",
    resolution_note: "已修正答案",
    created_at: "2026-12-25T09:00:00Z",
    resolved_at: "2026-12-25T10:00:00Z",
    read_at: null,
    unread: true,
    ...overrides,
  };
}

function page(
  items: FeedbackItem[],
  overrides: Partial<MyFeedbackPage> = {},
): MyFeedbackPage {
  return {
    items,
    total: items.length,
    page: 1,
    size: 10,
    unread_count: items.filter((entry) => entry.unread).length,
    ...overrides,
  };
}

describe("我的反馈页", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("展示反馈列表、处理结果与未读数，并支持单条和全部标记已读", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(
      page([
        item(),
        item({
          id: "feedback-2",
          feedback_type: "other",
          feedback_type_label: "其他",
          description: "题干少了条件",
          status: "pending",
          status_label: "待处理",
          resolution_kind: null,
          resolution_label: null,
          resolution_note: null,
          resolved_at: null,
          unread: false,
        }),
        item({
          id: "feedback-3",
          feedback_type: "duplicate",
          feedback_type_label: "与已做题重复",
          description: "与上一题重复",
          status: "rejected",
          status_label: "不采纳",
          resolution_kind: null,
          resolution_label: null,
          resolution_note: "不构成重复",
          resolved_at: "2026-12-25T10:30:00Z",
          unread: true,
        }),
      ]),
    );
    vi.mocked(feedbackApi.markFeedbackRead).mockResolvedValue({
      id: "feedback-1",
      read_at: "2026-12-25T11:00:00Z",
    });
    vi.mocked(feedbackApi.markAllFeedbacksRead).mockResolvedValue({ updated: 1 });
    const wrapper = mount(FeedbackView);
    await flushPromises();

    expect(feedbackApi.listMyFeedbacks).toHaveBeenCalledWith({
      page: 1,
      size: 10,
    });
    const text = wrapper.text();
    expect(text).toContain("2 条未读结果");
    expect(text).toContain("关于循环结构的说法哪项正确？");
    expect(text).toContain("答案错误");
    expect(text).toMatch(/处理结果：已修改题目\s*·\s*已修正答案/);
    expect(text).toContain("待处理");
    expect(text).toContain("新结果");

    const readOne = wrapper
      .findAll("button")
      .find((button) => button.text() === "标为已读")!;
    await readOne.trigger("click");
    await flushPromises();
    expect(feedbackApi.markFeedbackRead).toHaveBeenCalledWith("feedback-1");
    expect(wrapper.text()).toContain("1 条未读结果");
    expect(wrapper.findAll(".feedback-item--unread")).toHaveLength(1);

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "全部标为已读")!
      .trigger("click");
    await flushPromises();
    expect(feedbackApi.markAllFeedbacksRead).toHaveBeenCalled();
    wrapper.unmount();
  });

  it("无反馈时展示空状态并保留刷新入口", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page([]));
    const wrapper = mount(FeedbackView);
    await flushPromises();
    expect(wrapper.text()).toContain("还没有提交过题目反馈");
    expect(wrapper.find(".feedback-toolbar").exists()).toBe(true);
    const refresh = wrapper
      .findAll("button")
      .find((button) => button.text() === "刷新");
    expect(refresh).toBeDefined();
    expect(refresh!.attributes("disabled")).toBeUndefined();
    expect(
      wrapper
        .findAll(".feedback-toolbar button")
        .find((button) => button.text() === "全部标为已读")!
        .attributes("disabled"),
    ).toBeDefined();
    expect(wrapper.find(".feedback-empty .empty-state__icon").exists()).toBe(
      true,
    );
    wrapper.unmount();
  });

  it("加载失败展示错误并可重试，刷新按钮保持可用", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks)
      .mockRejectedValueOnce(new ApiError(500, "SERVER_ERROR", "加载失败"))
      .mockResolvedValueOnce(page([item()]));
    const wrapper = mount(FeedbackView);
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("加载失败");
    expect(wrapper.text()).not.toContain("还没有提交过题目反馈");
    expect(wrapper.find(".feedback-toolbar").exists()).toBe(true);
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "重试")!
      .trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("答案错误");
    wrapper.unmount();
  });

  it("空态点击刷新会重新拉取反馈", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks)
      .mockResolvedValueOnce(page([]))
      .mockResolvedValueOnce(page([item()]));
    const wrapper = mount(FeedbackView);
    await flushPromises();
    expect(wrapper.text()).toContain("还没有提交过题目反馈");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "刷新")!
      .trigger("click");
    await flushPromises();
    expect(feedbackApi.listMyFeedbacks).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain("答案错误");
    wrapper.unmount();
  });
});
