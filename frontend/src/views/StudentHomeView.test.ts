import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as exercisesApi from "@/api/exercises";
import * as feedbackApi from "@/api/feedback";
import { ApiError } from "@/api/http";
import type { MyFeedbackPage } from "@/api/feedback";
import * as masteryApi from "@/api/mastery";
import * as recommendationsApi from "@/api/recommendations";
import * as wrongReviewApi from "@/api/wrongReview";
import { useAuthStore } from "@/stores/auth";
import { DEFAULT_PREFERENCES, useUserSettingsStore } from "@/stores/userSettings";
import StudentHomeView from "./StudentHomeView.vue";

vi.mock("@/api/feedback", () => ({
  listMyFeedbacks: vi.fn(),
  markAllFeedbacksRead: vi.fn(),
}));
vi.mock("@/api/exercises", () => ({
  listExercises: vi.fn(),
}));
vi.mock("@/api/mastery", () => ({
  getMasteryOverview: vi.fn(),
}));
vi.mock("@/api/recommendations", () => ({
  getRecommendations: vi.fn(),
}));
vi.mock("@/api/wrongReview", () => ({
  todayReviews: vi.fn(),
}));

function resetLearningMocks(): void {
  vi.mocked(exercisesApi.listExercises).mockResolvedValue({
    items: [],
    total: 0,
    page: 1,
    size: 4,
  } as never);
  vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue({
    subjects: [],
  } as never);
  vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
    items: [],
  } as never);
  vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue({ items: [] } as never);
}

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
    resetLearningMocks();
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
    resetLearningMocks();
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

describe("学生首页学习数据加载状态", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    useAuthStore().user = {
      id: "student-1",
      login: "student@example.com",
      role: "student",
    };
    vi.resetAllMocks();
    resetLearningMocks();
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(0));
  });

  it("数据接口失败时展示错误与重试，不显示误导性空状态", async () => {
    vi.mocked(exercisesApi.listExercises).mockRejectedValue(new Error("down"));
    vi.mocked(masteryApi.getMasteryOverview).mockRejectedValue(new Error("down"));
    vi.mocked(recommendationsApi.getRecommendations).mockRejectedValue(
      new Error("down"),
    );
    vi.mocked(wrongReviewApi.todayReviews).mockRejectedValue(new Error("down"));
    const wrapper = mountHome();
    await flushPromises();

    const text = wrapper.text();
    expect(text).toContain("今日复习数量加载失败，请重试。");
    expect(text).toContain("薄弱点推荐加载失败，请重试。");
    expect(text).toContain("最近练习加载失败");
    expect(text).toContain("学情概览加载失败");
    expect(text).not.toContain("还没有练习记录");
    expect(text).not.toContain("完成练习后，这里会展示你的掌握度");
    expect(wrapper.findAll('[role="alert"]').length).toBeGreaterThanOrEqual(2);

    resetLearningMocks();
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "重试")!
      .trigger("click");
    await flushPromises();
    expect(exercisesApi.listExercises).toHaveBeenCalledTimes(2);
    const after = wrapper.text();
    expect(after).not.toContain("最近练习加载失败");
    expect(after).not.toContain("学情概览加载失败");
    expect(after).toContain("还没有练习记录");
    wrapper.unmount();
  });

  it("最近练习使用统一的中文来源标签（含自动组卷）", async () => {
    vi.mocked(exercisesApi.listExercises).mockResolvedValue({
      items: [
        {
          id: "exercise-workbook",
          subject: { id: "subject-1", code: "py", name: "Python 程序设计" },
          source: "workbook",
          status: "submitted",
          item_count: 4,
          answered_count: 4,
          correct_count: 3,
          started_at: "2026-12-25T08:00:00Z",
          submitted_at: "2026-12-25T08:10:00Z",
        },
        {
          id: "exercise-variant",
          subject: { id: "subject-1", code: "py", name: "Python 程序设计" },
          source: "variant",
          status: "ongoing",
          item_count: 2,
          answered_count: 1,
          correct_count: null,
          started_at: "2026-12-25T09:00:00Z",
          submitted_at: null,
        },
      ],
      total: 2,
      page: 1,
      size: 4,
    } as never);
    const wrapper = mountHome();
    await flushPromises();
    const text = wrapper.text();
    expect(text).toContain("自动组卷");
    expect(text).toContain("错题变式");
    expect(text).not.toContain("workbook");
    expect(text).not.toContain("variant");
    wrapper.unmount();
  });

  it("加载中显示加载提示而不是空记录提示", async () => {
    vi.mocked(exercisesApi.listExercises).mockReturnValue(
      new Promise(() => {}) as never,
    );
    vi.mocked(masteryApi.getMasteryOverview).mockReturnValue(
      new Promise(() => {}) as never,
    );
    const wrapper = mountHome();
    await flushPromises();
    const text = wrapper.text();
    expect(text).toContain("正在加载最近练习…");
    expect(text).toContain("正在加载学情概览…");
    expect(text).not.toContain("还没有练习记录");
    wrapper.unmount();
  });
});


describe("学生首页用户偏好", () => {
  function setSettings(overrides: {
    displayName?: string;
    preferences?: Partial<typeof DEFAULT_PREFERENCES>;
  }): void {
    const store = useUserSettingsStore();
    store.settings = {
      account: { login: "student@example.com", role: "student" },
      profile: {
        nickname: overrides.displayName ?? null,
        display_name: overrides.displayName ?? "student",
        gender: "unspecified",
        age: null,
        email: null,
        student_no: null,
      },
      preferences: {
        ...DEFAULT_PREFERENCES,
        default_export_formats: [...DEFAULT_PREFERENCES.default_export_formats],
        ...overrides.preferences,
      },
      deletion: null,
    };
    store.loaded = true;
  }

  beforeEach(() => {
    setActivePinia(createPinia());
    const auth = useAuthStore();
    auth.user = {
      id: "student-1",
      login: "student@example.com",
      role: "student",
    };
    vi.resetAllMocks();
    resetLearningMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("uses the saved display name and daily goal in the plan card", async () => {
    setSettings({ displayName: "祥奇同学", preferences: { daily_goal: 25 } });
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(0));
    const wrapper = mountHome();
    await flushPromises();
    expect(wrapper.find("#student-home-title").text()).toContain("祥奇同学");
    expect(wrapper.find(".home-plan-panel__goal").text()).toBe("每日目标 25 题");
  });

  it("hides the feedback notice card when feedback notifications are disabled", async () => {
    setSettings({ preferences: { feedback_notice_enabled: false } });
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(1));
    const wrapper = mountHome();
    await flushPromises();
    expect(feedbackApi.listMyFeedbacks).toHaveBeenCalledWith({
      unreadOnly: true,
      page: 1,
      size: 3,
    });
    expect(wrapper.find(".home-feedback-notice").exists()).toBe(false);
  });

  it("shows the reminder only when enabled and the Beijing time has been reached", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-26T00:00:00Z"));
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(0));

    setSettings({
      preferences: { daily_reminder_enabled: true, daily_reminder_time: "07:30" },
    });
    let wrapper = mountHome();
    await flushPromises();
    const reminder = wrapper.find(".home-reminder");
    expect(reminder.exists()).toBe(true);
    expect(reminder.text()).toContain("07:30");
    expect(reminder.find('[data-to="/generate"]').exists()).toBe(true);
    wrapper.unmount();

    setSettings({
      preferences: { daily_reminder_enabled: true, daily_reminder_time: "09:00" },
    });
    wrapper = mountHome();
    await flushPromises();
    expect(wrapper.find(".home-reminder").exists()).toBe(false);
    wrapper.unmount();

    setSettings({
      preferences: {
        daily_reminder_enabled: false,
        daily_reminder_time: "07:30",
      },
    });
    wrapper = mountHome();
    await flushPromises();
    expect(wrapper.find(".home-reminder").exists()).toBe(false);
    wrapper.unmount();
  });
  it("refreshes the reminder when the scheduled time arrives while the page stays open", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-25T22:59:00Z"));
    setSettings({
      preferences: { daily_reminder_enabled: true, daily_reminder_time: "07:00" },
    });
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(0));
    const wrapper = mountHome();
    await flushPromises();
    expect(wrapper.find(".home-reminder").exists()).toBe(false);
    await vi.advanceTimersByTimeAsync(60_000);
    await flushPromises();
    expect(wrapper.find(".home-reminder").exists()).toBe(true);
    wrapper.unmount();
  });

  it("shows the review due notice when wrong questions are due today", async () => {
    setSettings({ preferences: { review_due_notice_enabled: true } });
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(0));
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue({
      items: [
        {
          plan_id: "plan-1",
          round: 1,
          due_date: "2026-12-26",
          wrong_id: "wrong-1",
          question_id: "question-1",
          type: "single_choice",
          stem: "循环题：break 的作用？",
          options: [],
          blank_count: 1,
          difficulty: "basic",
          bloom_level: "understand",
          knowledge_point_codes: ["loops.break"],
        },
      ],
    } as never);
    const wrapper = mountHome();
    await flushPromises();
    const notice = wrapper.find(".home-review-notice");
    expect(notice.exists()).toBe(true);
    expect(notice.text()).toContain("今日有 1 道错题到期待复习");
    expect(notice.find('[data-to="/wrong"]').exists()).toBe(true);
    expect(wrapper.find(".home-today").text()).toContain("循环题：break 的作用？");
    wrapper.unmount();
  });

  it("hides the review due notice when the preference is disabled or nothing is due", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(0));
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue({
      items: [
        {
          plan_id: "plan-1",
          round: 1,
          due_date: "2026-12-26",
          wrong_id: "wrong-1",
          question_id: "question-1",
          type: "single_choice",
          stem: "循环题：break 的作用？",
          options: [],
          blank_count: 1,
          difficulty: "basic",
          bloom_level: "understand",
          knowledge_point_codes: ["loops.break"],
        },
      ],
    } as never);
    setSettings({ preferences: { review_due_notice_enabled: false } });
    let wrapper = mountHome();
    await flushPromises();
    expect(wrapper.find(".home-review-notice").exists()).toBe(false);
    expect(wrapper.find(".home-today").text()).toContain("循环题：break 的作用？");
    wrapper.unmount();

    setSettings({ preferences: { review_due_notice_enabled: true } });
    resetLearningMocks();
    wrapper = mountHome();
    await flushPromises();
    expect(wrapper.find(".home-review-notice").exists()).toBe(false);
    wrapper.unmount();
  });

  it("does not flash the review due notice before preferences are loaded", async () => {
    useUserSettingsStore().loaded = false;
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue({
      items: [
        {
          plan_id: "plan-1",
          round: 1,
          due_date: "2026-12-26",
          wrong_id: "wrong-1",
          question_id: "question-1",
          type: "single_choice",
          stem: "循环题：break 的作用？",
          options: [],
          blank_count: 1,
          difficulty: "basic",
          bloom_level: "understand",
          knowledge_point_codes: ["loops.break"],
        },
      ],
    } as never);
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(0));
    const wrapper = mountHome();
    await flushPromises();
    expect(wrapper.find(".home-review-notice").exists()).toBe(false);
    wrapper.unmount();
  });

  it("prioritizes wrong question review in the daily reminder when reviews are due", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-26T00:00:00Z"));
    setSettings({
      preferences: {
        daily_reminder_enabled: true,
        daily_reminder_time: "07:30",
        review_due_notice_enabled: true,
      },
    });
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(0));
    vi.mocked(wrongReviewApi.todayReviews).mockResolvedValue({
      items: [
        {
          plan_id: "plan-1",
          round: 1,
          due_date: "2026-12-26",
          wrong_id: "wrong-1",
          question_id: "question-1",
          type: "single_choice",
          stem: "循环题：break 的作用？",
          options: [],
          blank_count: 1,
          difficulty: "basic",
          bloom_level: "understand",
          knowledge_point_codes: ["loops.break"],
        },
      ],
    } as never);
    const wrapper = mountHome();
    await flushPromises();
    const reminder = wrapper.find(".home-reminder");
    expect(reminder.exists()).toBe(true);
    expect(reminder.text()).toContain("今日还有 1 道错题待复习");
    expect(reminder.find('[data-to="/wrong"]').exists()).toBe(true);
    expect(reminder.find('[data-to="/generate"]').exists()).toBe(false);
    wrapper.unmount();
  });

});
