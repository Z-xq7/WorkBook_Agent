import { defineStore } from "pinia";

/** 作答页专注模式等全局工作区布局状态。 */
export const useWorkspaceLayoutStore = defineStore("workspaceLayout", {
  state: () => ({
    focusMode: false,
  }),
  actions: {
    enterFocus(): void {
      this.focusMode = true;
    },
    exitFocus(): void {
      this.focusMode = false;
    },
    reset(): void {
      this.focusMode = false;
    },
  },
});
