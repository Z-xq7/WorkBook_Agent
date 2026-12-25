import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as feedbackApi from "@/api/feedback";
import { ApiError } from "@/api/http";
import type { MyFeedbackPage } from "@/api/feedback";
import { useAuthStore } from "@/stores/auth";
import StudentHomeView from "./StudentHomeView.vue";

vi.mock("@/api/feedback", () => ({
  listMyFeedbacks: vi.fn(),
  markAllFeedbacksRead: vi.fn(),
}));

function page(unread = 1): MyFeedbackPage {
  return {
    items:
      unread > 0
        ? [
            {
              id: "feedback-1",
              question_id: "question-1",
              question_stem_preview: "循环题：break 的作用？",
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
            },
          ]
        : [],
    total: unread,
    page: 1,
    size: 3,
    unread_count: unread,
  };
}

function mountHome() {
  return mount(StudentHomeView, {
    global: {
      stubs: {
        RouterLink: {
          props: ["to"],
          template: "<a :data-to='to'><slot /></a>",
        },
      },
    },
  });
}

describe("学生首页反馈处理结果通知", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    const auth = useAuthStore();
    auth.user = {
      id: "student-1",
      login: "student@example.com",
      role: "student",
    };
    vi.resetAllMocks();
  });

  it("存在未读处理结果时展示通知卡并可全部标为已读", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(1));
    vi.mocked(feedbackApi.markAllFeedbacksRead).mockResolvedValue({ updated: 1 });
    const wrapper = mountHome();
    await flushPromises();

    expect(feedbackApi.listMyFeedbacks).toHaveBeenCalledWith({
      unreadOnly: true,
      page: 1,
      size: 3,
    });
    const notice = wrapper.find(".home-feedback-notice");
    expect(notice.exists()).toBe(true);
    expect(notice.text()).toContain("题目反馈处理结果");
    expect(notice.text()).toContain("1 条未读");
    expect(notice.text()).toContain("答案错误");
    expect(notice.text()).toContain("已修改题目");
    expect(notice.text()).toContain("循环题：break 的作用？");
    expect(notice.text()).toContain("已修正答案");
    expect(notice.find("a[data-to='/feedback']").exists()).toBe(true);

    await notice
      .findAll("button")
      .find((button) => button.text() === "全部标为已读")!
      .trigger("click");
    await flushPromises();
    expect(feedbackApi.markAllFeedbacksRead).toHaveBeenCalled();
    expect(wrapper.find(".home-feedback-notice").exists()).toBe(false);
    expect(wrapper.text()).toContain("开始生成练习");
  });

  it("无未读时不展示通知卡", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(0));
    const wrapper = mountHome();
    await flushPromises();
    expect(wrapper.find(".home-feedback-notice").exists()).toBe(false);
    expect(wrapper.text()).toContain("开始生成练习");
  });

  it("通知加载失败不影响首页其它入口", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks).mockRejectedValue(
      new Error("network down"),
    );
    const wrapper = mountHome();
    await flushPromises();
    expect(wrapper.find(".home-feedback-notice").exists()).toBe(false);
    expect(wrapper.text()).toContain("开始生成练习");
    expect(wrapper.text()).toContain("进入 AI 助手");
  });
});

describe("学生首页反馈通知全部已读失败", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    useAuthStore().user = {
      id: "student-1",
      login: "student@example.com",
      role: "student",
    };
    vi.resetAllMocks();
  });

  it("全部标为已读失败时保留通知卡并展示错误", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(1));
    vi.mocked(feedbackApi.markAllFeedbacksRead).mockRejectedValue(
      new ApiError(500, "SERVER_ERROR", "标记失败，请稍后重试"),
    );
    const wrapper = mountHome();
    await flushPromises();
    const notice = wrapper.find(".home-feedback-notice");
    await notice
      .findAll("button")
      .find((button) => button.text() === "全部标为已读")!
      .trigger("click");
    await flushPromises();
    expect(notice.exists()).toBe(true);
    expect(notice.find('[role="alert"]').text()).toContain(
      "标记失败，请稍后重试",
    );
    wrapper.unmount();
  });
});
