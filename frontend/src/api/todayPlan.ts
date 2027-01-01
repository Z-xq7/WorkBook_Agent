import { apiClient, ApiError } from "./http";

export type TodayPlanAction =
  | "continue_exercise"
  | "review_wrong"
  | "recommendation"
  | "generate";

export type TodayPlanStatus = "not_started" | "in_progress" | "completed";

export interface TodayPlanPrimary {
  action: TodayPlanAction;
  label: string;
  reason: string;
  path: string;
  exercise_id: string | null;
  kp_code: string | null;
  kp_name: string | null;
}

export interface TodayPlanOngoing {
  exercise_id: string;
  title: string;
  subject_name: string;
  source_label: string;
  total: number;
  answered: number;
  remaining: number;
}

export interface TodayPlanWeakPoint {
  kp_code: string;
  kp_name: string;
  path_label: string;
}

export interface TodayPlanStep {
  key: string;
  title: string;
  done: boolean;
  path: string;
}

export interface TodayPlanOnboarding {
  completed: boolean;
  steps: TodayPlanStep[];
}

export interface TodayPlan {
  date: string;
  primary: TodayPlanPrimary;
  today_answered: number;
  daily_goal: number;
  goal_reached: boolean;
  streak_days: number;
  due_review_count: number;
  ongoing: TodayPlanOngoing | null;
  weak_point: TodayPlanWeakPoint | null;
  status: TodayPlanStatus;
  onboarding: TodayPlanOnboarding;
}

const ACTIONS: readonly TodayPlanAction[] = [
  "continue_exercise",
  "review_wrong",
  "recommendation",
  "generate",
];
const STATUSES: readonly TodayPlanStatus[] = [
  "not_started",
  "in_progress",
  "completed",
];

function invalid(): ApiError {
  return new ApiError(502, "INVALID_RESPONSE", "今日计划数据格式异常");
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function str(source: Record<string, unknown>, key: string): string {
  const value = source[key];
  if (typeof value !== "string") throw invalid();
  return value;
}

function nullableStr(source: Record<string, unknown>, key: string): string | null {
  const value = source[key];
  if (value === null) return null;
  if (typeof value !== "string") throw invalid();
  return value;
}

function count(source: Record<string, unknown>, key: string): number {
  const value = source[key];
  if (typeof value !== "number" || !Number.isInteger(value) || value < 0) {
    throw invalid();
  }
  return value;
}

function bool(source: Record<string, unknown>, key: string): boolean {
  const value = source[key];
  if (typeof value !== "boolean") throw invalid();
  return value;
}

function parsePrimary(value: unknown): TodayPlanPrimary {
  if (!isRecord(value)) throw invalid();
  const action = value.action;
  if (!ACTIONS.includes(action as TodayPlanAction)) throw invalid();
  return {
    action: action as TodayPlanAction,
    label: str(value, "label"),
    reason: str(value, "reason"),
    path: str(value, "path"),
    exercise_id: nullableStr(value, "exercise_id"),
    kp_code: nullableStr(value, "kp_code"),
    kp_name: nullableStr(value, "kp_name"),
  };
}

function parseOngoing(value: unknown): TodayPlanOngoing | null {
  if (value === null) return null;
  if (!isRecord(value)) throw invalid();
  return {
    exercise_id: str(value, "exercise_id"),
    title: str(value, "title"),
    subject_name: str(value, "subject_name"),
    source_label: str(value, "source_label"),
    total: count(value, "total"),
    answered: count(value, "answered"),
    remaining: count(value, "remaining"),
  };
}

function parseWeakPoint(value: unknown): TodayPlanWeakPoint | null {
  if (value === null) return null;
  if (!isRecord(value)) throw invalid();
  return {
    kp_code: str(value, "kp_code"),
    kp_name: str(value, "kp_name"),
    path_label: str(value, "path_label"),
  };
}

function parseOnboarding(value: unknown): TodayPlanOnboarding {
  if (!isRecord(value)) throw invalid();
  const rawSteps = value.steps;
  if (!Array.isArray(rawSteps)) throw invalid();
  return {
    completed: bool(value, "completed"),
    steps: rawSteps.map((raw) => {
      if (!isRecord(raw)) throw invalid();
      return {
        key: str(raw, "key"),
        title: str(raw, "title"),
        done: bool(raw, "done"),
        path: str(raw, "path"),
      };
    }),
  };
}

export function parseTodayPlan(raw: unknown): TodayPlan {
  if (!isRecord(raw)) throw invalid();
  const status = raw.status;
  if (!STATUSES.includes(status as TodayPlanStatus)) throw invalid();
  const date = str(raw, "date");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw invalid();
  return {
    date,
    primary: parsePrimary(raw.primary),
    today_answered: count(raw, "today_answered"),
    daily_goal: count(raw, "daily_goal"),
    goal_reached: bool(raw, "goal_reached"),
    streak_days: count(raw, "streak_days"),
    due_review_count: count(raw, "due_review_count"),
    ongoing: parseOngoing(raw.ongoing),
    weak_point: parseWeakPoint(raw.weak_point),
    status: status as TodayPlanStatus,
    onboarding: parseOnboarding(raw.onboarding),
  };
}

export async function getTodayPlan(): Promise<TodayPlan> {
  const raw = await apiClient.request<unknown>("/me/today-plan");
  return parseTodayPlan(raw);
}
