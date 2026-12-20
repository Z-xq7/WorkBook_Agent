import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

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
