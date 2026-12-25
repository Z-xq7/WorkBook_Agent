import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiClient } from "./http";
import {
  listMyFeedbacks,
  listQuestionFeedbacks,
  markAllFeedbacksRead,
  markFeedbackRead,
  parseAdminQuestionFeedbacks,
  resolveQuestionFeedback,
  submitQuestionFeedback,
} from "./feedback";

vi.mock("./http", async (importOriginal) => {
  const original = await importOriginal<typeof import("./http")>();
  return {
    ...original,
    apiClient: { request: vi.fn() },
  };
});

const myPage = {
  items: [
    {
      id: "feedback-1",
      question_id: "question-1",
      question_stem_preview: "循环题",
      exercise_id: "exercise-1",
      feedback_type: "wrong_answer",
      feedback_type_label: "答案错误",
      description: "答案应为 B",
      status: "adopted",
      status_label: "已采纳",
      resolution_kind: "question_edit",
      resolution_label: "已修改题目",
      resolution_note: "已修正",
      created_at: "2026-12-25T09:00:00Z",
      resolved_at: "2026-12-25T10:00:00Z",
      read_at: null,
      unread: true,
    },
  ],
  total: 1,
  page: 1,
  size: 10,
  unread_count: 1,
};

const adminPage = {
  question_id: "question-1",
  items: [
    {
      id: "feedback-1",
      feedback_type: "wrong_answer",
      feedback_type_label: "答案错误",
      description: "答案不对",
      status: "pending",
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
  ],
  summary: {
    pending: 1,
    adopted: 0,
    rejected: 0,
    by_type: [
      {
        feedback_type: "wrong_answer",
        feedback_type_label: "答案错误",
        pending: 1,
        adopted: 0,
        rejected: 0,
      },
    ],
  },
};

describe("题目反馈接口", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("提交反馈发送 exercise_id、类型与可选说明", async () => {
    vi.mocked(apiClient.request).mockResolvedValue({
      id: "feedback-1",
      question_id: "question-1",
      exercise_id: "exercise-1",
      feedback_type: "other",
      feedback_type_label: "其他",
      description: "补充说明",
      status: "pending",
      status_label: "待处理",
      already_submitted: false,
      auto_suspended: false,
      created_at: "2026-12-25T09:00:00Z",
    });

    const result = await submitQuestionFeedback("question-1", {
      exercise_id: "exercise-1",
      feedback_type: "other",
      description: "补充说明",
    });

    expect(apiClient.request).toHaveBeenCalledWith(
      "/questions/question-1/feedback",
      {
        method: "POST",
        body: {
          exercise_id: "exercise-1",
          feedback_type: "other",
          description: "补充说明",
        },
      },
    );
    expect(result.feedback_type_label).toBe("其他");
    expect(result.already_submitted).toBe(false);
  });

  it("查询我的反馈仅拼接传入的过滤条件", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(myPage);

    await listMyFeedbacks();
    expect(apiClient.request).toHaveBeenCalledWith("/me/feedbacks");

    const page = await listMyFeedbacks({
      page: 2,
      size: 5,
      unreadOnly: true,
      questionId: "question-1",
      exerciseId: "exercise-1",
    });
    expect(apiClient.request).toHaveBeenLastCalledWith(
      "/me/feedbacks?page=2&size=5&unread_only=true&question_id=question-1&exercise_id=exercise-1",
    );
    expect(page.unread_count).toBe(1);
    expect(page.items[0]?.unread).toBe(true);
  });

  it("标记已读与全部已读调用对应接口", async () => {
    vi.mocked(apiClient.request)
      .mockResolvedValueOnce({ id: "feedback-1", read_at: "2026-12-25T11:00:00Z" })
      .mockResolvedValueOnce({ updated: 2 });

    expect(await markFeedbackRead("feedback-1")).toEqual({
      id: "feedback-1",
      read_at: "2026-12-25T11:00:00Z",
    });
    expect(apiClient.request).toHaveBeenCalledWith(
      "/me/feedbacks/feedback-1/read",
      { method: "POST" },
    );
    expect(await markAllFeedbacksRead()).toEqual({ updated: 2 });
    expect(apiClient.request).toHaveBeenLastCalledWith(
      "/me/feedbacks/read-all",
      { method: "POST" },
    );
  });

  it("管理员查询与处理反馈发送正确路径与载荷", async () => {
    vi.mocked(apiClient.request)
      .mockResolvedValueOnce(adminPage)
      .mockResolvedValueOnce({
        id: "feedback-1",
        question_id: "question-1",
        status: "adopted",
        status_label: "已采纳",
        resolution_kind: "question_edit",
        resolution_label: "已修改题目",
        resolution_note: "已修正",
        resolved_at: "2026-12-25T10:00:00Z",
        question_version: 2,
        question_status: "active",
        question_visibility: "public",
        pending_count: 0,
      });

    const list = await listQuestionFeedbacks("question-1");
    expect(apiClient.request).toHaveBeenCalledWith(
      "/admin/questions/question-1/feedbacks",
    );
    expect(list.summary.pending).toBe(1);
    expect(list.items[0]?.student.login).toBe("student@example.com");

    const patch = {
      stem: "题干",
      options: [],
      answer: { correct_keys: ["A"] },
      analysis: "解析",
      error_cause_hint: "",
      difficulty: "basic" as const,
      bloom_level: "understand" as const,
      self_assessed_difficulty: "basic" as const,
    };
    const result = await resolveQuestionFeedback("feedback-1", {
      action: "adopt_edit",
      version: 1,
      patch,
      note: "已修正",
    });
    expect(apiClient.request).toHaveBeenLastCalledWith(
      "/admin/feedbacks/feedback-1/resolve",
      {
        method: "POST",
        body: { action: "adopt_edit", version: 1, patch, note: "已修正" },
      },
    );
    expect(result.question_version).toBe(2);
  });

  it("响应结构异常时抛出 ApiError", async () => {
    vi.mocked(apiClient.request).mockResolvedValue({ items: "bad" });
    await expect(listMyFeedbacks()).rejects.toMatchObject({
      status: 502,
      code: "FEEDBACK_RESPONSE_INVALID",
    });
    expect(() => parseAdminQuestionFeedbacks({ question_id: "q" })).toThrowError(
      "题目反馈响应格式异常",
    );
    expect(() => parseAdminQuestionFeedbacks(adminPage)).not.toThrow();
    expect(new ApiError(502, "FEEDBACK_RESPONSE_INVALID", "x").code).toBe(
      "FEEDBACK_RESPONSE_INVALID",
    );
  });
});
