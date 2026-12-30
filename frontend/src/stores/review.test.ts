import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as feedbackApi from "@/api/feedback";
import type { AdminQuestionFeedbacks } from "@/api/feedback";
import * as reviewApi from "@/api/review";
import type {
  ReviewQuestion,
  ReviewQueueResponse,
} from "@/api/review";
import { ApiError } from "@/api/http";
import { useReviewStore } from "./review";

vi.mock("@/api/review", () => ({
  listReviewQueue: vi.fn(),
  resolveQuestion: vi.fn(),
  suspendQuestion: vi.fn(),
  batchResolveReview: vi.fn(),
}));

vi.mock("@/api/feedback", () => ({
  listQuestionFeedbacks: vi.fn(),
  resolveQuestionFeedback: vi.fn(),
}));

function feedbackPage(
  questionId = "question-1",
  pending = 0,
): AdminQuestionFeedbacks {
  return {
    question_id: questionId,
    items: [],
    summary: { pending, adopted: 0, rejected: 0, by_type: [] },
  };
}

function question(
  id = "question-1",
  version = 1,
  status: ReviewQuestion["status"] = "auto_passed",
): ReviewQuestion {
  return {
    id,
    type: "single_choice",
    stem: `题目 ${id}`,
    options: [
      { key: "A", text: "甲" },
      { key: "B", text: "乙" },
      { key: "C", text: "丙" },
      { key: "D", text: "丁" },
    ],
    answer: { correct_keys: ["A"] },
    analysis: "解析",
    error_cause_hint: "错因",
    difficulty: "basic",
    bloom_level: "understand",
    self_assessed_difficulty: "basic",
    subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
    knowledge_points: [
      { id: "point-1", code: "loops.break", name: "break", is_primary: true },
    ],
    status,
    visibility: status === "active" ? "public" : "private",
    version,
    owner_id: "user-1",
    quality_score: 4.5,
    quality_detail: { scores: { answer_correctness: 4.5 } },
    source_model: "deepseek-flash",
    previous_status: status === "suspended" ? "auto_passed" : null,
    previous_visibility: status === "suspended" ? "private" : null,
    feedback_count: 0,
    created_at: "2026-12-15T00:00:00Z",
    updated_at: "2026-12-15T00:00:00Z",
  };
}

function page(
  items: ReviewQuestion[],
  counts = { pending: items.length, revision: 1 },
): ReviewQueueResponse {
  return { items, total: items.length, page: 1, size: 20, counts };
}

describe("review store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue(
      page([question("question-1"), question("question-2")]),
    );
    vi.mocked(feedbackApi.listQuestionFeedbacks).mockResolvedValue(
      feedbackPage(),
    );
  });

  it("loads pending queue with counts and sorted items", async () => {
    const store = useReviewStore();

    await store.initialize();

    expect(reviewApi.listReviewQueue).toHaveBeenCalledWith({
      queue: "pending",
      subject_id: "",
      knowledge_point_id: "",
      question_type: "",
      model: "",
      task_id: "",
      page: 1,
      size: 20,
      sort: "quality_desc",
    });
    expect(store.items).toHaveLength(2);
    expect(store.counts).toEqual({ pending: 2, revision: 1 });
  });

  it("switching queue clears filters selection detail receipt and error", async () => {
    const store = useReviewStore();
    await store.initialize();
    store.filters.subject_id = "subject-1";
    store.selected = [{ id: "question-1", version: 1 }];
    store.current = store.items[0] ?? null;
    store.receipt = { resolved: [], conflicts: [], unavailable: [] };
    store.error = "旧错误";
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue(
      page([question("suspended-1", 2, "suspended")]),
    );

    await store.switchQueue("revision");

    expect(store.queue).toBe("revision");
    expect(store.filters.subject_id).toBe("");
    expect(store.selected).toEqual([]);
    expect(store.current).toBeNull();
    expect(store.receipt).toBeNull();
    expect(store.error).toBe("");
    expect(store.items[0]?.status).toBe("suspended");
  });

  it("selection only contains current page pending items", async () => {
    const store = useReviewStore();
    await store.initialize();

    store.toggle(question("question-1"));
    store.toggle(question("question-2"));
    expect(store.selected.map((item) => item.id)).toEqual([
      "question-1",
      "question-2",
    ]);
    store.toggle(question("question-1"));
    expect(store.selected.map((item) => item.id)).toEqual(["question-2"]);
    store.selectPage();
    expect(store.selected).toHaveLength(2);
    store.clearSelection();
    expect(store.selected).toEqual([]);
  });

  it("resolve refreshes counts and current item", async () => {
    const store = useReviewStore();
    await store.initialize();
    store.select(store.items[0]!);
    vi.mocked(reviewApi.resolveQuestion).mockResolvedValue({
      id: "question-1",
      status: "active",
      visibility: "public",
      version: 2,
      updated_at: "2026-12-15T00:01:00Z",
    });

    await store.resolve("publish", undefined, "通过");

    expect(reviewApi.resolveQuestion).toHaveBeenCalledWith("question-1", {
      version: 1,
      action: "publish",
      reason: "通过",
    });
    expect(reviewApi.listReviewQueue).toHaveBeenCalledTimes(2);
  });

  it("conflict sets notice removes stale selection and reloads", async () => {
    const store = useReviewStore();
    await store.initialize();
    store.select(store.items[0]!);
    store.toggle(store.items[0]!);
    vi.mocked(reviewApi.resolveQuestion).mockRejectedValue(
      new ApiError(
        409,
        "REVIEW_CONFLICT",
        "题目已被其他管理员处理，请刷新后重试",
        "trace",
        { current_version: 4 },
      ),
    );

    await store.resolve("publish");

    expect(store.notice).toContain("其他管理员");
    expect(store.selected).toEqual([]);
    expect(store.current).toBeNull();
    expect(reviewApi.listReviewQueue).toHaveBeenCalledTimes(2);
  });

  it("batch exposes resolved conflicts unavailable without hiding partial success", async () => {
    const store = useReviewStore();
    await store.initialize();
    store.selectPage();
    vi.mocked(reviewApi.batchResolveReview).mockResolvedValue({
      resolved: [{ id: "question-1", status: "active", visibility: "public", version: 2, updated_at: "now" }],
      conflicts: [{ id: "question-2", code: "REVIEW_CONFLICT", current_version: 3 }],
      unavailable: [],
    });

    await store.batch("publish");

    expect(store.receipt?.resolved).toHaveLength(1);
    expect(store.receipt?.conflicts[0]?.current_version).toBe(3);
    expect(store.selected).toEqual([]);
    expect(reviewApi.listReviewQueue).toHaveBeenCalledTimes(2);
  });

  it("switch queue ignores older in-flight list response", async () => {
    const store = useReviewStore();
    let resolvePending: ((value: ReviewQueueResponse) => void) | undefined;
    vi.mocked(reviewApi.listReviewQueue)
      .mockReturnValueOnce(new Promise((resolve) => { resolvePending = resolve; }))
      .mockResolvedValueOnce(page([question("suspended-1", 2, "suspended")]));

    const older = store.load();
    const newer = store.switchQueue("revision");
    resolvePending?.(page([question("old-pending")]));
    await Promise.all([older, newer]);

    expect(store.items[0]?.id).toBe("suspended-1");
  });
});

describe("review store 题目反馈处理", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue(
      page([question("question-1")]),
    );
    vi.mocked(feedbackApi.listQuestionFeedbacks).mockResolvedValue(
      feedbackPage(),
    );
  });

  it("选中题目加载反馈并忽略过期响应", async () => {
    const resolvers = new Map<
      string,
      (value: AdminQuestionFeedbacks) => void
    >();
    vi.mocked(feedbackApi.listQuestionFeedbacks).mockImplementation(
      (questionId) =>
        new Promise((resolve) => {
          resolvers.set(questionId, resolve);
        }),
    );
    const store = useReviewStore();
    await store.initialize();
    store.items = [question("question-1"), question("question-2")];

    store.select(store.items[0]!);
    store.select(store.items[1]!);
    expect(store.feedbacksLoading).toBe(true);
    resolvers.get("question-2")?.(feedbackPage("question-2", 2));
    await Promise.resolve();
    await Promise.resolve();
    expect(store.feedbacks?.question_id).toBe("question-2");
    expect(store.feedbacks?.summary.pending).toBe(2);
    expect(store.feedbacksLoading).toBe(false);

    resolvers.get("question-1")?.(feedbackPage("question-1", 9));
    await Promise.resolve();
    await Promise.resolve();
    expect(store.feedbacks?.question_id).toBe("question-2");
  });

  it("反馈处理成功后刷新队列、当前题与反馈列表", async () => {
    const store = useReviewStore();
    await store.initialize();
    store.select(store.items[0]!);
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue(
      page([{ ...question("question-1"), feedback_count: 0 }]),
    );
    vi.mocked(feedbackApi.listQuestionFeedbacks).mockResolvedValue(
      feedbackPage("question-1", 0),
    );
    vi.mocked(feedbackApi.resolveQuestionFeedback).mockResolvedValue({
      id: "feedback-1",
      question_id: "question-1",
      status: "adopted",
      status_label: "已采纳",
      resolution_kind: "knowledge_edit",
      resolution_label: "已调整考点",
      resolution_note: "已修正",
      resolved_at: "2026-12-25T10:00:00Z",
      question_version: 2,
      question_status: "active",
      question_visibility: "public",
      pending_count: 0,
    });

    await store.resolveFeedback("feedback-1", {
      action: "adopt_knowledge",
      version: 1,
      knowledge_patch: {
        primary_knowledge_point_id: "point-1",
        knowledge_point_ids: ["point-1"],
      },
      note: "已修正",
    });

    expect(feedbackApi.resolveQuestionFeedback).toHaveBeenCalledWith(
      "feedback-1",
      expect.objectContaining({ action: "adopt_knowledge", version: 1 }),
    );
    expect(reviewApi.listReviewQueue).toHaveBeenCalledTimes(2);
    expect(feedbackApi.listQuestionFeedbacks).toHaveBeenCalledTimes(2);
    expect(store.current?.id).toBe("question-1");
    expect(store.notice).toContain("已无待处理反馈");
    expect(store.error).toBe("");
  });

  it("版本冲突提示并刷新最新题目", async () => {
    const store = useReviewStore();
    await store.initialize();
    store.select(store.items[0]!);
    vi.mocked(feedbackApi.resolveQuestionFeedback).mockRejectedValue(
      new ApiError(409, "REVIEW_CONFLICT", "题目已被其他管理员处理", "t", {
        current_version: 3,
      }),
    );
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue(
      page([question("question-1", 3)]),
    );

    await store.resolveFeedback("feedback-1", { action: "reject" });

    expect(store.notice).toContain("其他管理员修改");
    expect(store.current?.version).toBe(3);
    expect(store.error).toBe("");
  });

  it("反馈已处理错误刷新反馈列表并展示错误", async () => {
    const store = useReviewStore();
    await store.initialize();
    store.select(store.items[0]!);
    vi.mocked(feedbackApi.resolveQuestionFeedback).mockRejectedValue(
      new ApiError(409, "FEEDBACK_ALREADY_RESOLVED", "该反馈已处理"),
    );

    await store.resolveFeedback("feedback-1", { action: "reject" });

    expect(store.error).toContain("该反馈已处理");
    expect(feedbackApi.listQuestionFeedbacks).toHaveBeenCalledTimes(2);
    expect(reviewApi.listReviewQueue).toHaveBeenCalledTimes(2);
  });

  it("题目因反馈处理离开复核池时收起当前详情", async () => {
    const store = useReviewStore();
    store.queue = "revision";
    await store.initialize();
    const target = { ...question("question-1"), status: "active" as const, visibility: "public" as const };
    store.items = [target];
    store.select(target);
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue(page([]));
    vi.mocked(feedbackApi.resolveQuestionFeedback).mockResolvedValue({
      id: "feedback-1",
      question_id: "question-1",
      status: "rejected",
      status_label: "不采纳",
      resolution_kind: null,
      resolution_label: null,
      resolution_note: null,
      resolved_at: "2026-12-25T10:00:00Z",
      question_version: 1,
      question_status: "active",
      question_visibility: "public",
      pending_count: 0,
    });

    await store.resolveFeedback("feedback-1", { action: "reject" });

    expect(store.current).toBeNull();
    expect(store.feedbacks).toBeNull();
    expect(store.notice).toContain("反馈处理结果已保存");
  });

  it("加载题目反馈失败设置独立错误并保留当前题目", async () => {
    vi.mocked(feedbackApi.listQuestionFeedbacks).mockRejectedValueOnce(
      new ApiError(500, "SERVER_ERROR", "反馈加载失败"),
    );
    const store = useReviewStore();
    await store.initialize();
    store.select(store.items[0]!);
    await Promise.resolve();
    await Promise.resolve();
    await Promise.resolve();
    expect(store.current?.id).toBe("question-1");
    expect(store.feedbacksError).toBe("反馈加载失败");
    expect(store.feedbacksLoading).toBe(false);
  });
});

describe("review store 单题直达", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(feedbackApi.listQuestionFeedbacks).mockResolvedValue(
      feedbackPage(),
    );
  });

  it("按题目 ID 直达已公共化题目并标记定位", async () => {
    const active = question("question-active", 3, "active");
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue(
      page([active], { pending: 4, revision: 2 }),
    );
    const store = useReviewStore();

    await store.openQuestion("question-active");

    expect(reviewApi.listReviewQueue).toHaveBeenCalledWith({
      queue: "pending",
      subject_id: "",
      knowledge_point_id: "",
      question_type: "",
      model: "",
      task_id: "",
      question_id: "question-active",
      page: 1,
      size: 20,
      sort: "quality_desc",
    });
    expect(store.items.map((item) => item.id)).toEqual(["question-active"]);
    expect(store.total).toBe(1);
    expect(store.counts).toEqual({ pending: 4, revision: 2 });
    expect(store.pinnedQuestionId).toBe("question-active");
    expect(store.queue).toBe("pending");
    expect(store.current?.id).toBe("question-active");
    expect(feedbackApi.listQuestionFeedbacks).toHaveBeenCalledWith(
      "question-active",
    );
    expect(store.loading).toBe(false);
  });

  it("停用题直达时切换到复核池视图", async () => {
    const suspended = question("question-suspended", 2, "suspended");
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue(
      page([suspended], { pending: 1, revision: 3 }),
    );
    const store = useReviewStore();

    await store.openQuestion("question-suspended");

    expect(store.queue).toBe("revision");
    expect(store.pinnedQuestionId).toBe("question-suspended");
    expect(store.current?.status).toBe("suspended");
  });

  it("未命中题目时提示错误且不设置定位", async () => {
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue(
      page([], { pending: 1, revision: 1 }),
    );
    const store = useReviewStore();

    await store.openQuestion("question-missing");

    expect(store.error).toBe("未找到该题目或题目已删除");
    expect(store.pinnedQuestionId).toBeNull();
    expect(store.current).toBeNull();
    expect(store.items).toEqual([]);
    expect(store.total).toBe(0);
  });

  it("返回队列后清空定位并加载常规队列", async () => {
    const active = question("question-active", 3, "active");
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValueOnce(
      page([active], { pending: 4, revision: 2 }),
    );
    const store = useReviewStore();
    await store.openQuestion("question-active");
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValueOnce(
      page([question("question-1"), question("question-2")]),
    );

    await store.clearPinned();

    expect(store.pinnedQuestionId).toBeNull();
    expect(store.current).toBeNull();
    expect(store.items.map((item) => item.id)).toEqual([
      "question-1",
      "question-2",
    ]);
    const lastArgs = vi.mocked(reviewApi.listReviewQueue).mock.calls.at(-1)?.[0];
    expect(lastArgs?.question_id).toBeUndefined();
  });

  it("定位状态下处理反馈后刷新同一题目并保留定位", async () => {
    const active = question("question-active", 3, "active");
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue(
      page([active], { pending: 4, revision: 2 }),
    );
    vi.mocked(feedbackApi.resolveQuestionFeedback).mockResolvedValue({
      id: "feedback-1",
      question_id: "question-active",
      status: "rejected",
      status_label: "未采纳",
      resolution_kind: null,
      resolution_label: null,
      resolution_note: null,
      resolved_at: "2026-12-25T10:00:00Z",
      question_version: 3,
      question_status: "active",
      question_visibility: "public",
      pending_count: 0,
    });
    const store = useReviewStore();
    await store.openQuestion("question-active");

    await store.resolveFeedback("feedback-1", { action: "reject" });

    expect(store.notice).toContain("反馈处理结果已保存");
    expect(store.pinnedQuestionId).toBe("question-active");
    expect(store.current?.id).toBe("question-active");
    expect(store.error).toBe("");
    const calls = vi.mocked(reviewApi.listReviewQueue).mock.calls;
    expect(calls.length).toBeGreaterThanOrEqual(2);
    expect(calls.at(-1)?.[0]).toMatchObject({ question_id: "question-active" });
  });

  it("常规加载会清除定位标记", async () => {
    const active = question("question-active", 3, "active");
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValueOnce(
      page([active], { pending: 4, revision: 2 }),
    );
    const store = useReviewStore();
    await store.openQuestion("question-active");
    expect(store.pinnedQuestionId).toBe("question-active");

    vi.mocked(reviewApi.listReviewQueue).mockResolvedValueOnce(
      page([question("question-1")]),
    );
    await store.load(1);

    expect(store.pinnedQuestionId).toBeNull();
  });
});
