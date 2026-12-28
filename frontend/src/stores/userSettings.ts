import { defineStore, getActivePinia } from "pinia";

import { ApiError } from "@/api/http";
import {
  cancelAccountDeletion,
  changePassword as changePasswordApi,
  downloadUserData,
  getUserSettings,
  requestAccountDeletion,
  updatePreferences,
  updateProfile,
} from "@/api/userSettings";
import type {
  UserPreferences,
  UserSettingsView,
  ProfileUpdatePayload,
  PasswordChangePayload,
} from "@/api/userSettings";
import { triggerBlobDownload } from "@/utils/download";

export const DEFAULT_PREFERENCES: UserPreferences = {
  daily_goal: 15,
  default_question_count: 15,
  default_difficulty: "auto",
  default_export_formats: ["docx", "pdf"],
  reference_mastery_enabled: true,
  default_question_type_counts: null,
  feedback_notice_enabled: true,
  review_due_notice_enabled: true,
  daily_reminder_enabled: false,
  daily_reminder_time: null,
};

function messageOf(reason: unknown, fallback: string): string {
  return reason instanceof ApiError && reason.message ? reason.message : fallback;
}

export const useUserSettingsStore = defineStore("userSettings", {
  state: () => ({
    settings: null as UserSettingsView | null,
    loaded: false,
    loading: false,
    error: "",
    loadTask: null as Promise<boolean> | null,
    loadSerial: 0,
  }),
  getters: {
    preferences(state): UserPreferences {
      return state.settings?.preferences ?? DEFAULT_PREFERENCES;
    },
    displayName(state): string {
      return state.settings?.profile.display_name ?? "";
    },
    deletion(state) {
      return state.settings?.deletion ?? null;
    },
  },
  actions: {
    load(force = false): Promise<boolean> {
      if (this.loadTask) return this.loadTask;
      if (this.loaded && !force) return Promise.resolve(true);
      this.loading = true;
      this.error = "";
      const serial = ++this.loadSerial;
      const task = getUserSettings()
        .then((view) => {
          if (serial !== this.loadSerial) return false;
          this.settings = view;
          this.loaded = true;
          return true;
        })
        .catch((reason: unknown) => {
          if (serial !== this.loadSerial) return false;
          this.error = messageOf(reason, "个人设置加载失败，请稍后重试");
          return false;
        })
        .finally(() => {
          if (serial === this.loadSerial) {
            this.loading = false;
            this.loadTask = null;
          }
        });
      this.loadTask = task;
      return task;
    },
    reset(): void {
      this.loadSerial += 1;
      this.settings = null;
      this.loaded = false;
      this.loading = false;
      this.error = "";
      this.loadTask = null;
    },
    async saveProfile(payload: ProfileUpdatePayload): Promise<UserSettingsView> {
      const view = await updateProfile(payload);
      this.settings = view;
      this.loaded = true;
      return view;
    },
    async savePreferences(
      preferences: UserPreferences,
    ): Promise<UserSettingsView> {
      const view = await updatePreferences(preferences);
      this.settings = view;
      this.loaded = true;
      return view;
    },
    async changePassword(payload: PasswordChangePayload): Promise<void> {
      await changePasswordApi(payload);
    },
    async exportData(): Promise<void> {
      const result = await downloadUserData();
      triggerBlobDownload(result.blob, result.filename);
    },
    async requestDeletion(password: string): Promise<UserSettingsView> {
      const view = await requestAccountDeletion(password);
      this.settings = view;
      return view;
    },
    async cancelDeletion(): Promise<UserSettingsView> {
      const view = await cancelAccountDeletion();
      this.settings = view;
      return view;
    },
  },
});

export function useOptionalUserSettings(): ReturnType<
  typeof useUserSettingsStore
> | null {
  return getActivePinia() ? useUserSettingsStore() : null;
}
