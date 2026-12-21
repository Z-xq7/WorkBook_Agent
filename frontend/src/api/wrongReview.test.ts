import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "./http";
import {
  createVariants,
  diagnoseWrong,
  finishReview,
  listWrong,
  removeWrong,
  setFavorite,
  todayReviews,
  updateWrongCause,
} from "./wrongReview";

vi.mock("./http", async (importOriginal) => {
  const original = await importOriginal<typeof import("./http")>();
  return {
    ...original,
    apiClient: { request: vi.fn() },
  };
});

describe("错题复习接口", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(apiClient.request).mockResolvedValue({});
  });

  it("序列化全部筛选条件、日期别名与分页参数", async () => {
    await listWrong({
      status: "mastered",
      knowledge_point_id: "point-1",
      error_cause: "calculation",
      from: "2026-12-01",
      to: "2026-12-15",
      search: "循环 结构",
      favorite: true,
      page: 2,
      size: 20,
    });

    expect(apiClient.request).toHaveBeenCalledWith(
      "/wrong-questions?page=2&size=20&status=mastered&knowledge_point_id=point-1&error_cause=calculation&from=2026-12-01&to=2026-12-15&search=%E5%BE%AA%E7%8E%AF+%E7%BB%93%E6%9E%84&favorite=true",
    );
  });

  it("发送收藏、移除与错因修改请求", async () => {
    await setFavorite("wrong-1", true);
    await removeWrong("wrong-1");
    await updateWrongCause("wrong-1", "method");

    expect(apiClient.request).toHaveBeenNthCalledWith(
      1,
      "/wrong-questions/wrong-1/favorite",
      { method: "PUT", body: { favorite: true } },
    );
    expect(apiClient.request).toHaveBeenNthCalledWith(
      2,
      "/wrong-questions/wrong-1/remove",
      { method: "PUT" },
    );
    expect(apiClient.request).toHaveBeenNthCalledWith(
      3,
      "/wrong-questions/wrong-1",
      { method: "PATCH", body: { error_cause: "method" } },
    );
  });

  it("读取今日复习并提交完整客观题答案", async () => {
    await todayReviews();
    await finishReview(
      "plan-1",
      "review-key-00000001",
      {
        keys: ["A", "C"],
        judge_value: null,
        blanks: [],
        text: null,
      },
      2300,
    );

    expect(apiClient.request).toHaveBeenNthCalledWith(1, "/review/today");
    expect(apiClient.request).toHaveBeenNthCalledWith(
      2,
      "/review/plan-1/finish",
      {
        method: "POST",
        headers: { "Idempotency-Key": "review-key-00000001" },
        body: {
          answer: {
            keys: ["A", "C"],
            judge_value: null,
            blanks: [],
            text: null,
          },
          duration_ms: 2300,
        },
      },
    );
  });

  it("创建变式任务并携带完整参数与幂等键", async () => {
    vi.mocked(apiClient.request).mockResolvedValue({
      task_id: "task-1",
      exercise_id: "exercise-1",
      status: "pending",
      queued: false,
      queue_position: null,
    });

    const result = await createVariants(
      "wrong-1",
      { error_cause: "method", count: 2 },
      "variant-key-00001",
    );

    expect(apiClient.request).toHaveBeenCalledWith(
      "/wrong-questions/wrong-1/variants",
      {
        method: "POST",
        headers: { "Idempotency-Key": "variant-key-00001" },
        body: { error_cause: "method", count: 2 },
      },
    );
    expect(result.task_id).toBe("task-1");
  });

  it("对历史错题发起立即诊断", async () => {
    vi.mocked(apiClient.request).mockResolvedValue({
      version: 1,
      conclusion: "insufficient_data",
    });

    await diagnoseWrong("wrong-1");

    expect(apiClient.request).toHaveBeenCalledWith(
      "/wrong-questions/wrong-1/diagnose",
      { method: "POST" },
    );
  });
});
