import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiClient } from "./http";
import {
  batchResolveReview,
  listReviewQueue,
  resolveQuestion,
  suspendQuestion,
} from "./review";

vi.mock("./http", async (importOriginal) => {
  const original = await importOriginal<typeof import("./http")>();
  return {
    ...original,
    apiClient: { request: vi.fn() },
  };
});

describe("admin review api", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(apiClient.request).mockResolvedValue({});
  });

  it("lists review queue with encoded filters and pagination", async () => {
    await listReviewQueue({
      queue: "pending",
      subject_id: "subject-1",
      knowledge_point_id: "point-1",
      question_type: "single_choice",
      model: "deepseek-flash",
      task_id: "task-1",
      page: 2,
      size: 20,
      sort: "quality_desc",
    });

    expect(apiClient.request).toHaveBeenCalledWith(
      "/admin/review-queue?queue=pending&subject_id=subject-1&knowledge_point_id=point-1&question_type=single_choice&model=deepseek-flash&task_id=task-1&page=2&size=20&sort=quality_desc",
    );
  });

  it("sends single and batch resolve with versions", async () => {
    await resolveQuestion("question-1", {
      version: 3,
      action: "edit_publish",
      patch: {
        stem: "修改后的题干",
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
      },
      reason: "修正",
    });
    await batchResolveReview({
      action: "publish",
      items: [
        { id: "question-1", version: 3 },
        { id: "question-2", version: 1 },
      ],
      reason: "批量公共化",
    });

    expect(apiClient.request).toHaveBeenNthCalledWith(
      1,
      "/admin/review/question-1/resolve",
      expect.objectContaining({ method: "POST" }),
    );
    expect(vi.mocked(apiClient.request).mock.calls[1]).toEqual([
      "/admin/review/resolve",
      {
        method: "POST",
        body: {
          action: "publish",
          items: [
            { id: "question-1", version: 3 },
            { id: "question-2", version: 1 },
          ],
          reason: "批量公共化",
        },
      },
    ]);
  });

  it("sends suspend reason and version", async () => {
    await suspendQuestion("question-1", {
      version: 4,
      reason: "人工发现答案有误",
    });

    expect(apiClient.request).toHaveBeenCalledWith(
      "/admin/questions/question-1/suspend",
      {
        method: "POST",
        body: { version: 4, reason: "人工发现答案有误" },
      },
    );
  });

  it("preserves review conflict details and safe api error", async () => {
    vi.mocked(apiClient.request).mockRejectedValueOnce(
      new ApiError(
        409,
        "REVIEW_CONFLICT",
        "题目已被其他管理员处理，请刷新后重试",
        "trace",
        { current_version: 5 },
      ),
    );

    await expect(
      resolveQuestion("question-1", { version: 4, action: "publish" }),
    ).rejects.toMatchObject({
      status: 409,
      code: "REVIEW_CONFLICT",
      details: { current_version: 5 },
    });
  });
});
