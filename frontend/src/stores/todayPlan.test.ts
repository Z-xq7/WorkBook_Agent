import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as todayPlanApi from "@/api/todayPlan";
import type { TodayPlan } from "@/api/todayPlan";
import { usePetStore } from "@/stores/pagePet";
import { useTodayPlanStore } from "@/stores/todayPlan";

vi.mock("@/api/todayPlan", () => ({
  getTodayPlan: vi.fn(),
}));

function plan(todayAnswered = 3, due = 2): TodayPlan {
  return {
    date: "2026-12-30",
    primary: {
      action: "review_wrong",
      label: "开始错题复习",
      reason: `今天有 ${due} 道错题到期待复习，先巩固错题`,
      path: "/wrong?tab=today",
      exercise_id: null,
      kp_code: null,
      kp_name: null,
    },
    today_answered: todayAnswered,
    daily_goal: 15,
    goal_reached: false,
    streak_days: 1,
    due_review_count: due,
    ongoing: null,
    weak_point: null,
    status: todayAnswered > 0 ? "in_progress" : "not_started",
    onboarding: { completed: false, steps: [] },
  };
}

describe("todayPlan store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
  });

  it("加载计划并把今日数据同步给桌宠挂牌", async () => {
    vi.mocked(todayPlanApi.getTodayPlan).mockResolvedValue(plan(7, 4));
    const store = useTodayPlanStore();
    const pet = usePetStore();

    await store.load();

    expect(store.plan?.primary.action).toBe("review_wrong");
    expect(store.loaded).toBe(true);
    expect(store.error).toBe("");
    expect(pet.todayAnswered).toBe(7);
    expect(pet.todayReviewCount).toBe(4);
  });

  it("已加载后不再重复请求，force 时强制刷新并丢弃过期响应", async () => {
    vi.mocked(todayPlanApi.getTodayPlan).mockResolvedValueOnce(plan(1, 0));
    const store = useTodayPlanStore();
    await store.load();
    await store.load();
    expect(todayPlanApi.getTodayPlan).toHaveBeenCalledTimes(1);

    let releaseFirst: ((value: TodayPlan) => void) | undefined;
    vi.mocked(todayPlanApi.getTodayPlan)
      .mockImplementationOnce(
        () =>
          new Promise<TodayPlan>((resolve) => {
            releaseFirst = resolve;
          }),
      )
      .mockResolvedValueOnce(plan(9, 1));
    const first = store.load(true);
    const second = store.load(true);
    await second;
    releaseFirst?.(plan(2, 0));
    await first;
    expect(store.plan?.today_answered).toBe(9);
    expect(store.plan?.due_review_count).toBe(1);
  });

  it("加载失败记录错误且不覆盖桌宠挂牌数据", async () => {
    const pet = usePetStore();
    pet.setTodayStats({ answered: 5, reviewDue: 1 });
    vi.mocked(todayPlanApi.getTodayPlan).mockRejectedValue(
      new Error("network down"),
    );
    const store = useTodayPlanStore();
    await store.load();
    expect(store.plan).toBeNull();
    expect(store.loaded).toBe(false);
    expect(store.error).toBe("今日计划加载失败");
    expect(store.loading).toBe(false);
    expect(pet.todayAnswered).toBe(5);
    expect(pet.todayReviewCount).toBe(1);
  });

  it("reset 清空状态", async () => {
    vi.mocked(todayPlanApi.getTodayPlan).mockResolvedValue(plan());
    const store = useTodayPlanStore();
    await store.load();
    store.reset();
    expect(store.plan).toBeNull();
    expect(store.loaded).toBe(false);
  });
});
