import { afterEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "./http";
import {
  cancelAccountDeletion,
  changePassword,
  downloadUserData,
  getUserSettings,
  parseUserSettings,
  requestAccountDeletion,
  updatePreferences,
  updateProfile,
} from "./userSettings";
import type { UserSettingsView } from "./userSettings";

function validSettings(): UserSettingsView {
  return {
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
    },
    deletion: null,
  };
}

describe("user settings api", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("calls expected endpoints with payloads", async () => {
    const view = validSettings();
    const request = vi.spyOn(apiClient, "request").mockResolvedValue(view);

    await expect(getUserSettings()).resolves.toMatchObject({
      account: { login: "student@example.com" },
    });
    expect(request).toHaveBeenLastCalledWith("/me/settings");

    const profile = {
      nickname: "曾同学",
      gender: "female" as const,
      age: 20,
      email: null,
      student_no: null,
    };
    await updateProfile(profile);
    expect(request).toHaveBeenLastCalledWith("/me/profile", {
      method: "PUT",
      body: profile,
    });

    const preferences = {
      ...view.preferences,
      daily_goal: 30,
      default_difficulty: "advanced" as const,
      default_export_formats: ["pdf" as const],
      feedback_notice_enabled: false,
      daily_reminder_enabled: true,
      daily_reminder_time: "07:05",
    };
    await updatePreferences(preferences);
    expect(request).toHaveBeenLastCalledWith("/me/preferences", {
      method: "PUT",
      body: preferences,
    });

    request.mockResolvedValueOnce(undefined);
    await changePassword({
      current_password: "old password value",
      new_password: "new password value",
    });
    expect(request).toHaveBeenLastCalledWith("/me/password", {
      method: "POST",
      body: {
        current_password: "old password value",
        new_password: "new password value",
      },
    });

    const pending = {
      ...view,
      deletion: {
        requested_at: "2026-12-26T04:00:00+00:00",
        scheduled_at: "2027-01-25T04:00:00+00:00",
      },
    };
    request.mockResolvedValueOnce(pending);
    await expect(requestAccountDeletion("current password")).resolves.toMatchObject({
      deletion: pending.deletion,
    });
    expect(request).toHaveBeenLastCalledWith("/me/deletion", {
      method: "POST",
      body: { password: "current password" },
    });

    request.mockResolvedValueOnce(view);
    await expect(cancelAccountDeletion()).resolves.toMatchObject({ deletion: null });
    expect(request).toHaveBeenLastCalledWith("/me/deletion/cancel", {
      method: "POST",
    });

    const download = vi.spyOn(apiClient, "download").mockResolvedValue({
      blob: new Blob(["{}"]),
      filename: "workbook-data-20261226.json",
      contentType: "application/json",
    });
    await expect(downloadUserData()).resolves.toMatchObject({
      filename: "workbook-data-20261226.json",
    });
    expect(download).toHaveBeenCalledWith("/me/export", undefined);
  });

  it("rejects invalid response shapes and enums", () => {
    expect(parseUserSettings(validSettings())).toEqual(validSettings());

    const invalidCases: Array<(raw: ReturnType<typeof validSettings>) => void> = [
      (raw) => {
        (raw.account as unknown as Record<string, unknown>).role = "teacher";
      },
      (raw) => {
        (raw.account as unknown as Record<string, unknown>).login = 1 as never;
      },
      (raw) => {
        (raw.profile as unknown as Record<string, unknown>).gender = "unknown";
      },
      (raw) => {
        raw.profile.age = 9;
      },
      (raw) => {
        raw.profile.age = null;
        (raw.profile as unknown as Record<string, unknown>).email = 3 as never;
      },
      (raw) => {
        raw.preferences.daily_goal = 4;
      },
      (raw) => {
        raw.preferences.default_question_count = 21;
      },
      (raw) => {
        (raw.preferences as unknown as Record<string, unknown>).default_difficulty = "master";
      },
      (raw) => {
        raw.preferences.default_export_formats = [];
      },
      (raw) => {
        raw.preferences.default_export_formats = ["docx", "docx"];
      },
      (raw) => {
        (raw.preferences as unknown as Record<string, unknown>).default_export_formats = ["pdf", "anki"];
      },
      (raw) => {
        raw.preferences.daily_reminder_enabled = true;
        raw.preferences.daily_reminder_time = null;
      },
      (raw) => {
        raw.preferences.daily_reminder_time = "7:05";
      },
      (raw) => {
        (raw.preferences as unknown as Record<string, unknown>).feedback_notice_enabled = 1;
      },
      (raw) => {
        (raw.preferences as unknown as Record<string, unknown>).reference_mastery_enabled = "yes";
      },
      (raw) => {
        (raw.preferences as unknown as Record<string, unknown>).review_due_notice_enabled = 0;
      },
      (raw) => {
        (raw.preferences as unknown as Record<string, unknown>).default_question_type_counts = "single";
      },
      (raw) => {
        (raw.preferences as unknown as Record<string, unknown>).default_question_type_counts = {
          single_choice: 15,
        };
      },
      (raw) => {
        (raw.preferences as unknown as Record<string, unknown>).default_question_type_counts = {
          single_choice: 20,
          multiple_choice: 0,
          judge: 0,
          fill_blank: 0,
          code_fill: 0,
          short_answer: 0,
          coding: 1,
        };
      },
      (raw) => {
        (raw.preferences as unknown as Record<string, unknown>).default_question_type_counts = {
          single_choice: -1,
          multiple_choice: 6,
          judge: 0,
          fill_blank: 0,
          code_fill: 0,
          short_answer: 0,
          coding: 0,
        };
      },
      (raw) => {
        (raw.deletion as unknown) = {
          requested_at: "not-a-date",
          scheduled_at: "2027-01-25T04:00:00+00:00",
        };
      },
      (raw) => {
        (raw.deletion as unknown) = { requested_at: "2026-12-26T04:00:00+00:00" };
      },
    ];
    for (const mutate of invalidCases) {
      const raw = validSettings();
      mutate(raw);
      expect(() => parseUserSettings(raw)).toThrowError(
        "个人设置响应格式异常，请稍后重试",
      );
    }
  });

  it("parses deletion and normalizes export format order", () => {
    const raw = validSettings();
    raw.preferences.default_export_formats = ["pdf", "docx"];
    raw.preferences.reference_mastery_enabled = false;
    raw.preferences.review_due_notice_enabled = false;
    raw.preferences.default_question_type_counts = {
      single_choice: 6,
      multiple_choice: 3,
      judge: 2,
      fill_blank: 2,
      code_fill: 1,
      short_answer: 1,
      coding: 0,
    };
    raw.deletion = {
      requested_at: "2026-12-26T04:00:00+00:00",
      scheduled_at: "2027-01-25T04:00:00+00:00",
    };
    const parsed = parseUserSettings(raw);
    expect(parsed.preferences.default_export_formats).toEqual(["docx", "pdf"]);
    expect(parsed.preferences.reference_mastery_enabled).toBe(false);
    expect(parsed.preferences.review_due_notice_enabled).toBe(false);
    expect(parsed.preferences.default_question_type_counts).toEqual(
      raw.preferences.default_question_type_counts,
    );
    expect(parsed.deletion?.scheduled_at).toBe("2027-01-25T04:00:00+00:00");
  });
});
