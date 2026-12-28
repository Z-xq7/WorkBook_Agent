import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api/userSettings";
import type { UserSettingsView } from "@/api/userSettings";
import { ApiError } from "@/api/http";
import { triggerBlobDownload } from "@/utils/download";
import { DEFAULT_PREFERENCES, useUserSettingsStore } from "./userSettings";

vi.mock("@/api/userSettings", () => ({
  getUserSettings: vi.fn(),
  updateProfile: vi.fn(),
  updatePreferences: vi.fn(),
  changePassword: vi.fn(),
  downloadUserData: vi.fn(),
  requestAccountDeletion: vi.fn(),
  cancelAccountDeletion: vi.fn(),
  parseUserSettings: vi.fn(),
}));

vi.mock("@/utils/download", () => ({
  triggerBlobDownload: vi.fn(),
}));

const view: UserSettingsView = {
  account: { login: "student@example.com", role: "student" },
  profile: {
    nickname: "曾同学",
    display_name: "曾同学",
    gender: "female",
    age: 20,
    email: "student@example.com",
    student_no: "2023013419",
  },
  preferences: {
    daily_goal: 20,
    default_question_count: 10,
    default_difficulty: "intermediate",
    default_export_formats: ["docx"],
    reference_mastery_enabled: false,
    default_question_type_counts: {
      single_choice: 6,
      multiple_choice: 2,
      judge: 1,
      fill_blank: 1,
      code_fill: 0,
      short_answer: 0,
      coding: 0,
    },
    feedback_notice_enabled: false,
    review_due_notice_enabled: false,
    daily_reminder_enabled: true,
    daily_reminder_time: "07:30",
  },
  deletion: {
    requested_at: "2026-12-26T04:00:00+00:00",
    scheduled_at: "2027-01-25T04:00:00+00:00",
  },
};

describe("userSettings store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("exposes defaults before load and returns them safely", () => {
    const store = useUserSettingsStore();
    expect(store.loaded).toBe(false);
    expect(store.preferences).toEqual(DEFAULT_PREFERENCES);
    expect(store.displayName).toBe("");
    expect(store.deletion).toBeNull();
  });

  it("loads once, deduplicates concurrent calls, and supports forced reload", async () => {
    const store = useUserSettingsStore();
    let resolveFirst: (value: UserSettingsView) => void = () => undefined;
    vi.mocked(api.getUserSettings).mockReturnValueOnce(
      new Promise<UserSettingsView>((resolve) => {
        resolveFirst = resolve;
      }),
    );
    const first = store.load();
    const second = store.load();
    expect(api.getUserSettings).toHaveBeenCalledTimes(1);
    expect(store.loading).toBe(true);
    resolveFirst(view);
    await expect(first).resolves.toBe(true);
    await expect(second).resolves.toBe(true);
    expect(store.settings).toEqual(view);
    expect(store.loaded).toBe(true);
    expect(store.loading).toBe(false);
    expect(store.displayName).toBe("曾同学");
    expect(store.preferences.daily_goal).toBe(20);
    expect(store.deletion?.scheduled_at).toBe(view.deletion?.scheduled_at);

    await expect(store.load()).resolves.toBe(true);
    expect(api.getUserSettings).toHaveBeenCalledTimes(1);
    vi.mocked(api.getUserSettings).mockResolvedValueOnce(view);
    await expect(store.load(true)).resolves.toBe(true);
    expect(api.getUserSettings).toHaveBeenCalledTimes(2);
  });

  it("stores load errors, keeps loaded state, and retries", async () => {
    const store = useUserSettingsStore();
    vi.mocked(api.getUserSettings).mockRejectedValueOnce(
      new ApiError(500, "INTERNAL_ERROR", "个人设置加载失败"),
    );
    await expect(store.load()).resolves.toBe(false);
    expect(store.error).toBe("个人设置加载失败");
    expect(store.loaded).toBe(false);
    expect(store.loading).toBe(false);

    vi.mocked(api.getUserSettings).mockRejectedValueOnce(new Error("offline"));
    await expect(store.load()).resolves.toBe(false);
    expect(store.error).toBe("个人设置加载失败，请稍后重试");

    vi.mocked(api.getUserSettings).mockResolvedValueOnce(view);
    await expect(store.load()).resolves.toBe(true);
    expect(store.error).toBe("");
    expect(store.settings).toEqual(view);
  });

  it("ignores stale load responses after reset or account switch", async () => {
    const store = useUserSettingsStore();
    let resolveOld: (value: UserSettingsView) => void = () => undefined;
    vi.mocked(api.getUserSettings).mockReturnValueOnce(
      new Promise<UserSettingsView>((resolve) => {
        resolveOld = resolve;
      }),
    );
    const oldLoad = store.load();
    store.reset();
    const other: UserSettingsView = {
      ...view,
      account: { login: "other@example.com", role: "student" },
      profile: {
        ...view.profile,
        nickname: "另一位同学",
        display_name: "另一位同学",
        email: null,
      },
      deletion: null,
    };
    vi.mocked(api.getUserSettings).mockResolvedValueOnce(other);
    await expect(store.load()).resolves.toBe(true);
    expect(store.displayName).toBe("另一位同学");

    resolveOld(view);
    await expect(oldLoad).resolves.toBe(false);
    expect(store.settings).toEqual(other);
    expect(store.displayName).toBe("另一位同学");
    expect(store.loading).toBe(false);
    expect(store.loadTask).toBeNull();
  });

  it("updates state after saves, deletion, cancel and reset", async () => {
    const store = useUserSettingsStore();
    vi.mocked(api.updateProfile).mockResolvedValueOnce(view);
    await store.saveProfile({
      nickname: "曾同学",
      gender: "female",
      age: 20,
      email: "student@example.com",
      student_no: "2023013419",
    });
    expect(store.settings).toEqual(view);
    expect(store.loaded).toBe(true);

    const changed = {
      ...view,
      preferences: { ...view.preferences, daily_goal: 40 },
      deletion: null,
    };
    vi.mocked(api.updatePreferences).mockResolvedValueOnce(changed);
    await store.savePreferences(changed.preferences);
    expect(store.preferences.daily_goal).toBe(40);

    vi.mocked(api.requestAccountDeletion).mockResolvedValueOnce(view);
    await expect(store.requestDeletion("pw")).resolves.toEqual(view);
    expect(store.deletion).not.toBeNull();
    vi.mocked(api.cancelAccountDeletion).mockResolvedValueOnce(changed);
    await expect(store.cancelDeletion()).resolves.toEqual(changed);
    expect(store.deletion).toBeNull();

    store.reset();
    expect(store.settings).toBeNull();
    expect(store.loaded).toBe(false);
    expect(store.error).toBe("");
    expect(store.loadTask).toBeNull();
  });

  it("delegates password change and blob download", async () => {
    const store = useUserSettingsStore();
    vi.mocked(api.changePassword).mockResolvedValueOnce(undefined);
    await store.changePassword({
      current_password: "old password value",
      new_password: "new password value",
    });
    expect(api.changePassword).toHaveBeenCalledWith({
      current_password: "old password value",
      new_password: "new password value",
    });

    const blob = new Blob(["{}"], { type: "application/json" });
    vi.mocked(api.downloadUserData).mockResolvedValueOnce({
      blob,
      filename: "workbook-data-20261226.json",
      contentType: "application/json",
    });
    await store.exportData();
    expect(triggerBlobDownload).toHaveBeenCalledWith(
      blob,
      "workbook-data-20261226.json",
    );
  });
});
