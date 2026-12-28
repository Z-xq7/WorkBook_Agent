import {
  QUESTION_TYPES,
  type QuestionTypeCode,
} from "./generation";
import { ApiError, apiClient } from "./http";
import type { DownloadResult } from "./http";

export type Gender = "unspecified" | "male" | "female" | "other";
export type AccountRole = "student" | "admin";
export type DefaultDifficulty = "auto" | "basic" | "intermediate" | "advanced";
export type ExportFormat = "docx" | "pdf";
export type QuestionTypeCounts = Record<QuestionTypeCode, number>;

export const GENDER_VALUES: Gender[] = [
  "unspecified",
  "male",
  "female",
  "other",
];
export const DEFAULT_DIFFICULTY_VALUES: DefaultDifficulty[] = [
  "auto",
  "basic",
  "intermediate",
  "advanced",
];
const EXPORT_FORMAT_VALUES: ExportFormat[] = ["docx", "pdf"];

export interface UserProfile {
  nickname: string | null;
  display_name: string;
  gender: Gender;
  age: number | null;
  email: string | null;
  student_no: string | null;
}

export interface UserPreferences {
  daily_goal: number;
  default_question_count: number;
  default_difficulty: DefaultDifficulty;
  default_export_formats: ExportFormat[];
  reference_mastery_enabled: boolean;
  default_question_type_counts: QuestionTypeCounts | null;
  feedback_notice_enabled: boolean;
  review_due_notice_enabled: boolean;
  daily_reminder_enabled: boolean;
  daily_reminder_time: string | null;
}

export interface AccountDeletion {
  requested_at: string;
  scheduled_at: string;
}

export interface UserSettingsView {
  account: { login: string; role: AccountRole };
  profile: UserProfile;
  preferences: UserPreferences;
  deletion: AccountDeletion | null;
}

export interface ProfileUpdatePayload {
  nickname: string | null;
  gender: Gender;
  age: number | null;
  email: string | null;
  student_no: string | null;
}

export interface PasswordChangePayload {
  current_password: string;
  new_password: string;
}

function invalid(): ApiError {
  return new ApiError(
    502,
    "USER_SETTINGS_RESPONSE_INVALID",
    "个人设置响应格式异常，请稍后重试",
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function str(record: Record<string, unknown>, key: string): string {
  const value = record[key];
  if (typeof value !== "string") throw invalid();
  return value;
}

function nullableStr(
  record: Record<string, unknown>,
  key: string,
): string | null {
  const value = record[key];
  if (value === null) return null;
  if (typeof value !== "string") throw invalid();
  return value;
}

function bool(record: Record<string, unknown>, key: string): boolean {
  const value = record[key];
  if (typeof value !== "boolean") throw invalid();
  return value;
}

function integer(
  record: Record<string, unknown>,
  key: string,
  min: number,
  max: number,
): number {
  const value = record[key];
  if (
    typeof value !== "number" ||
    !Number.isInteger(value) ||
    value < min ||
    value > max
  ) {
    throw invalid();
  }
  return value;
}

function nullableInteger(
  record: Record<string, unknown>,
  key: string,
  min: number,
  max: number,
): number | null {
  if (record[key] === null) return null;
  return integer(record, key, min, max);
}

function isoDate(record: Record<string, unknown>, key: string): string {
  const value = str(record, key);
  if (Number.isNaN(Date.parse(value))) throw invalid();
  return value;
}

function enumValue<T extends string>(
  value: unknown,
  allowed: readonly string[],
): T {
  if (typeof value !== "string" || !allowed.includes(value)) throw invalid();
  return value as T;
}

function parseDeletion(value: unknown): AccountDeletion | null {
  if (value === null) return null;
  if (!isRecord(value)) throw invalid();
  return {
    requested_at: isoDate(value, "requested_at"),
    scheduled_at: isoDate(value, "scheduled_at"),
  };
}

function parseProfile(value: unknown): UserProfile {
  if (!isRecord(value)) throw invalid();
  const gender = enumValue<Gender>(value.gender, GENDER_VALUES);
  return {
    nickname: nullableStr(value, "nickname"),
    display_name: str(value, "display_name"),
    gender,
    age: nullableInteger(value, "age", 10, 100),
    email: nullableStr(value, "email"),
    student_no: nullableStr(value, "student_no"),
  };
}

function parseTypeCounts(value: unknown): QuestionTypeCounts | null {
  if (value === null) return null;
  if (!isRecord(value)) throw invalid();
  const keys = Object.keys(value);
  if (
    keys.length !== QUESTION_TYPES.length ||
    keys.some((key) => !(QUESTION_TYPES as readonly string[]).includes(key))
  ) {
    throw invalid();
  }
  const counts = {} as QuestionTypeCounts;
  let total = 0;
  for (const type of QUESTION_TYPES) {
    const count = value[type];
    if (
      typeof count !== "number" ||
      !Number.isInteger(count) ||
      count < 0 ||
      count > 20
    ) {
      throw invalid();
    }
    counts[type] = count;
    total += count;
  }
  if (total < 5 || total > 20) throw invalid();
  return counts;
}

function parsePreferences(value: unknown): UserPreferences {
  if (!isRecord(value)) throw invalid();
  const rawFormats = value.default_export_formats;
  if (!Array.isArray(rawFormats) || rawFormats.length === 0) throw invalid();
  const formats: ExportFormat[] = [];
  for (const item of rawFormats) {
    const format = enumValue<ExportFormat>(item, EXPORT_FORMAT_VALUES);
    if (formats.includes(format)) throw invalid();
    formats.push(format);
  }
  const reminderTime =
    value.daily_reminder_time === null
      ? null
      : str(value, "daily_reminder_time");
  if (reminderTime !== null && !/^([01]\d|2[0-3]):[0-5]\d$/.test(reminderTime)) {
    throw invalid();
  }
  const dailyGoal = integer(value, "daily_goal", 5, 50);
  const defaultCount = integer(value, "default_question_count", 5, 20);
  const difficulty = enumValue<DefaultDifficulty>(
    value.default_difficulty,
    DEFAULT_DIFFICULTY_VALUES,
  );
  const referenceMasteryEnabled = bool(value, "reference_mastery_enabled");
  const typeCounts = parseTypeCounts(value.default_question_type_counts);
  const feedbackEnabled = bool(value, "feedback_notice_enabled");
  const reviewDueNoticeEnabled = bool(value, "review_due_notice_enabled");
  const reminderEnabled = bool(value, "daily_reminder_enabled");
  if (reminderEnabled && reminderTime === null) throw invalid();
  return {
    daily_goal: dailyGoal,
    default_question_count: defaultCount,
    default_difficulty: difficulty,
    default_export_formats: EXPORT_FORMAT_VALUES.filter((format) =>
      formats.includes(format),
    ),
    reference_mastery_enabled: referenceMasteryEnabled,
    default_question_type_counts: typeCounts,
    feedback_notice_enabled: feedbackEnabled,
    review_due_notice_enabled: reviewDueNoticeEnabled,
    daily_reminder_enabled: reminderEnabled,
    daily_reminder_time: reminderTime,
  };
}

export function parseUserSettings(raw: unknown): UserSettingsView {
  if (!isRecord(raw)) throw invalid();
  const account = raw.account;
  if (!isRecord(account)) throw invalid();
  return {
    account: {
      login: str(account, "login"),
      role: enumValue<AccountRole>(account.role, ["student", "admin"]),
    },
    profile: parseProfile(raw.profile),
    preferences: parsePreferences(raw.preferences),
    deletion: parseDeletion(raw.deletion),
  };
}

export async function getUserSettings(): Promise<UserSettingsView> {
  const raw = await apiClient.request<unknown>("/me/settings");
  return parseUserSettings(raw);
}

export async function updateProfile(
  payload: ProfileUpdatePayload,
): Promise<UserSettingsView> {
  const raw = await apiClient.request<unknown>("/me/profile", {
    method: "PUT",
    body: payload,
  });
  return parseUserSettings(raw);
}

export async function updatePreferences(
  preferences: UserPreferences,
): Promise<UserSettingsView> {
  const raw = await apiClient.request<unknown>("/me/preferences", {
    method: "PUT",
    body: preferences,
  });
  return parseUserSettings(raw);
}

export function changePassword(payload: PasswordChangePayload): Promise<void> {
  return apiClient.request<void>("/me/password", {
    method: "POST",
    body: payload,
  });
}

export function downloadUserData(signal?: AbortSignal): Promise<DownloadResult> {
  return apiClient.download("/me/export", signal);
}

export async function requestAccountDeletion(
  password: string,
): Promise<UserSettingsView> {
  const raw = await apiClient.request<unknown>("/me/deletion", {
    method: "POST",
    body: { password },
  });
  return parseUserSettings(raw);
}

export async function cancelAccountDeletion(): Promise<UserSettingsView> {
  const raw = await apiClient.request<unknown>("/me/deletion/cancel", {
    method: "POST",
  });
  return parseUserSettings(raw);
}
