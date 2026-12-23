import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "./http";
import { getRecommendations, startRecommendation } from "./recommendations";

vi.mock("./http", async (importOriginal) => {
  const original = await importOriginal<typeof import("./http")>();
  return {
    ...original,
    apiClient: { request: vi.fn() },
  };
});

describe("薄弱点推荐接口", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(apiClient.request).mockResolvedValue({});
  });

  it("读取推荐列表并仅在传入课程时拼接 subject_id", async () => {
    await getRecommendations();
    expect(apiClient.request).toHaveBeenCalledWith("/recommendations");

    await getRecommendations("subject-1");
    expect(apiClient.request).toHaveBeenLastCalledWith(
      "/recommendations?subject_id=subject-1",
    );
  });

  it("携带幂等键与路径创建 10 题专项练习", async () => {
    vi.mocked(apiClient.request).mockResolvedValue({
      task_id: "task-1",
      exercise_id: "exercise-1",
      status: "pending",
      queued: false,
      queue_position: null,
    });

    const result = await startRecommendation(
      "kp-1",
      "prerequisite",
      "recommendation-key-0001",
    );

    expect(apiClient.request).toHaveBeenCalledWith(
      "/recommendations/kp-1/start",
      {
        method: "POST",
        headers: { "Idempotency-Key": "recommendation-key-0001" },
        body: { path: "prerequisite" },
      },
    );
    expect(result.task_id).toBe("task-1");
  });
});
