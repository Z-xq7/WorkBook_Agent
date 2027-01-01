import { defineStore, getActivePinia } from "pinia";

import { ApiError } from "@/api/http";
import { getTodayPlan, type TodayPlan } from "@/api/todayPlan";
import { useOptionalPetStore } from "@/stores/pagePet";

export const useTodayPlanStore = defineStore("todayPlan", {
  state: () => ({
    plan: null as TodayPlan | null,
    loading: false,
    loaded: false,
    error: "",
    serial: 0,
  }),
  actions: {
    async load(force = false): Promise<void> {
      if (this.loaded && !force) return;
      const serial = this.serial + 1;
      this.serial = serial;
      this.loading = true;
      this.error = "";
      try {
        const next = await getTodayPlan();
        if (serial !== this.serial) return;
        this.plan = next;
        this.loaded = true;
        // 把后端今日计划同步给桌宠挂牌，深链进入任意页面也能显示真实数据。
        useOptionalPetStore()?.setTodayStats({
          answered: next.today_answered,
          reviewDue: next.due_review_count,
        });
      } catch (reason) {
        if (serial !== this.serial) return;
        this.error =
          reason instanceof ApiError && reason.message
            ? reason.message
            : "今日计划加载失败";
      } finally {
        if (serial === this.serial) {
          this.loading = false;
        }
      }
    },
    reset(): void {
      this.plan = null;
      this.loaded = false;
      this.error = "";
      this.loading = false;
      this.serial += 1;
    },
  },
});

/** 在可能没有激活 Pinia 的单元测试环境中安全获取今日计划 store。 */
export function useOptionalTodayPlanStore(): ReturnType<typeof useTodayPlanStore> | null {
  return getActivePinia() ? useTodayPlanStore() : null;
}
