import { describe, expect, it, vi } from "vitest";

import { apiClient } from "./http";
import { getTodayPlan, parseTodayPlan } from "./todayPlan";

function planFixture(): Record<string, unknown> {
  return {
    date: "2026-12-30",
    primary: {
      action: "continue_exercise",
      label: "继续作答",
      reason: "继续完成「Python 程序设计 · 智能生成」，还剩 2 题",
      path: "/exercises/ex-1",
      exercise_id: "ex-1",
      kp_code: null,
      kp_name: null,
    },
    today_answered: 3,
    daily_goal: 15,
    goal_reached: false,
    streak_days: 2,
    due_review_count: 1,
    ongoing: {
      exercise_id: "ex-1",
      title: "Python 程序设计 · 智能生成",
      subject_name: "Python 程序设计",
      source_label: "智能生成",
      total: 5,
      answered: 3,
      remaining: 2,
    },
    weak_point: null,
    status: "in_progress",
    onboarding: {
      completed: false,
      steps: [
        { key: "generate", title: "生成第一套练习", done: true, path: "/generate" },
        { key: "practice", title: "练习模式逐题作答并看错题解析", done: false, path: "/history" },
        { key: "review", title: "完成一次今日错题复习", done: false, path: "/wrong?tab=today" },
      ],
    },
  };
}

describe("todayPlan api", () => {
  it("parses a complete plan payload", () => {
    const plan = parseTodayPlan(planFixture());
    expect(plan.primary.action).toBe("continue_exercise");
    expect(plan.ongoing?.remaining).toBe(2);
    expect(plan.onboarding.steps).toHaveLength(3);
    expect(plan.onboarding.steps[0]?.title).toBe("生成第一套练习");
  });

  it.each([
    ["主行动非法", { ...planFixture(), primary: { ...(planFixture().primary as object), action: "sleep" } }],
    ["状态非法", { ...planFixture(), status: "paused" }],
    ["日期格式非法", { ...planFixture(), date: "2026/12/30" }],
    ["今日作答为负", { ...planFixture(), today_answered: -1 }],
    ["每日目标非整数", { ...planFixture(), daily_goal: 1.5 }],
    ["缺少新手引导", { ...planFixture(), onboarding: undefined }],
    ["步骤 done 非布尔", { ...planFixture(), onboarding: { completed: false, steps: [{ key: "generate", title: "x", done: "yes", path: "/generate" }] } }],
    ["进行中缺字段", { ...planFixture(), ongoing: { exercise_id: "ex-1" } }],
  ])("rejects malformed payload: %s", (_label, payload) => {
    expect(() => parseTodayPlan(payload)).toThrowError(/今日计划数据格式异常/);
  });

  it("requests /me/today-plan", async () => {
    vi.spyOn(apiClient, "request").mockResolvedValue(planFixture());
    const plan = await getTodayPlan();
    expect(apiClient.request).toHaveBeenCalledWith("/me/today-plan");
    expect(plan.date).toBe("2026-12-30");
    vi.restoreAllMocks();
  });
});
