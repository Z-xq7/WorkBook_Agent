import { ApiError, apiClient } from "./http";

export interface MasteryLevel {
  bloom_level: string;
  value: number;
  window_rate: number | null;
  version: number;
  answered_count: number;
  is_saturated: boolean;
  is_recommendation_candidate: boolean;
  is_attribution_candidate: boolean;
  updated_at: string | null;
}

export interface MasteryOverview {
  subjects: {
    id: string;
    code: string;
    name: string;
    knowledge_points: {
      id: string;
      code: string;
      name: string;
      chapter_id?: string;
      chapter_code?: string;
      chapter_name?: string;
      chapter_sort_order?: number;
      overall: number;
      answered_count: number;
      is_recommendation_candidate: boolean;
      levels: MasteryLevel[];
    }[];
  }[];
}

export interface MasteryHistory {
  items: {
    id: string;
    knowledge_point_id: string;
    knowledge_point_name: string;
    bloom_level: string;
    before_value: number;
    after_value: number;
    window_rate: number;
    is_positive: boolean;
    created_at: string;
  }[];
  total: number;
  page: number;
  size: number;
}

export function getMasteryOverview(): Promise<MasteryOverview> {
  return apiClient.request("/mastery");
}

export function getMasteryHistory(id: string, page = 1, size = 20): Promise<MasteryHistory> {
  return apiClient.request(`/mastery/${id}/history?page=${page}&size=${size}`);
}

export type LearningReportDays = 7 | 30;
export type CalibrationDifficulty = "basic" | "intermediate" | "advanced";

export interface LearningReportSubject {
  id: string;
  name: string;
}

export interface LearningReportScope {
  days: LearningReportDays;
  window_start: string;
  window_end: string;
  subject: LearningReportSubject | null;
}

export interface LearningReportSummary {
  practice_days: number;
  total_answered: number;
  overall_correct_rate: number | null;
  window_answered: number;
  window_correct_rate: number | null;
  today_answered: number;
  streak_days: number;
}

export interface LearningTrendPoint {
  date: string;
  answered: number;
  correct: number;
  correct_rate: number | null;
}

export interface WrongDigestion {
  active: number;
  mastered: number;
  removed: number;
  total: number;
  rate: number | null;
}

export interface CalibrationTier {
  difficulty: CalibrationDifficulty;
  label: string;
  target_rate: number;
  actual_rate: number | null;
  deviation: number | null;
  answered: number;
}

export interface DifficultyCalibration {
  sample_count: number;
  mean_abs_deviation: number | null;
  tiers: CalibrationTier[];
}

export interface LearningPeriodStats {
  start: string;
  end: string;
  answered: number;
  correct: number;
  correct_rate: number | null;
  active_days: number;
}

export interface LearningWeakPointMove {
  kp_code: string;
  kp_name: string;
  before: number;
  after: number;
}

export interface LearningWeakPointsComparison {
  entered: LearningWeakPointMove[];
  exited: LearningWeakPointMove[];
}

export interface LearningPeriodComparison {
  current: LearningPeriodStats;
  previous: LearningPeriodStats;
  mastery_delta: number | null;
  weak_points: LearningWeakPointsComparison;
}

export interface LearningReport {
  scope: LearningReportScope;
  summary: LearningReportSummary;
  trend: { points: LearningTrendPoint[] };
  wrong_digestion: WrongDigestion;
  difficulty_calibration: DifficultyCalibration;
  comparison: LearningPeriodComparison;
}

const REPORT_DAY_VALUES = new Set<number>([7, 30]);
const CALIBRATION_ORDER: CalibrationDifficulty[] = [
  "basic",
  "intermediate",
  "advanced",
];
const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;
const DAY_MS = 24 * 60 * 60 * 1000;

function invalidReport(): ApiError {
  return new ApiError(
    502,
    "REPORT_RESPONSE_INVALID",
    "学情看板响应格式异常，请稍后重试",
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function reportStr(value: unknown): string {
  if (typeof value !== "string" || value.length === 0) throw invalidReport();
  return value;
}

function reportCount(value: unknown): number {
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    !Number.isInteger(value) ||
    value < 0
  ) {
    throw invalidReport();
  }
  return value;
}

function reportRate(value: unknown): number {
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    value < 0 ||
    value > 1
  ) {
    throw invalidReport();
  }
  return value;
}

function nullableReportRate(value: unknown): number | null {
  if (value === null) return null;
  return reportRate(value);
}

function reportDate(value: unknown): string {
  if (typeof value !== "string" || !DATE_PATTERN.test(value)) {
    throw invalidReport();
  }
  const parsed = new Date(`${value}T00:00:00Z`);
  if (
    Number.isNaN(parsed.getTime()) ||
    parsed.toISOString().slice(0, 10) !== value
  ) {
    throw invalidReport();
  }
  return value;
}

function nextDate(value: string): string {
  const parsed = new Date(`${value}T00:00:00Z`);
  return new Date(parsed.getTime() + DAY_MS).toISOString().slice(0, 10);
}

function parseReportSubject(value: unknown): LearningReportSubject | null {
  if (value === null) return null;
  if (!isRecord(value)) throw invalidReport();
  return {
    id: reportStr(value.id),
    name: reportStr(value.name),
  };
}

function parseReportScope(value: unknown): LearningReportScope {
  if (!isRecord(value)) throw invalidReport();
  if (typeof value.days !== "number" || !REPORT_DAY_VALUES.has(value.days)) {
    throw invalidReport();
  }
  const windowStart = reportDate(value.window_start);
  const windowEnd = reportDate(value.window_end);
  if (windowStart > windowEnd) throw invalidReport();
  return {
    days: value.days as LearningReportDays,
    window_start: windowStart,
    window_end: windowEnd,
    subject: parseReportSubject(value.subject),
  };
}

function parseReportSummary(value: unknown): LearningReportSummary {
  if (!isRecord(value)) throw invalidReport();
  const summary: LearningReportSummary = {
    practice_days: reportCount(value.practice_days),
    total_answered: reportCount(value.total_answered),
    overall_correct_rate: nullableReportRate(value.overall_correct_rate),
    window_answered: reportCount(value.window_answered),
    window_correct_rate: nullableReportRate(value.window_correct_rate),
    today_answered: reportCount(value.today_answered),
    streak_days: reportCount(value.streak_days),
  };
  if ((summary.total_answered === 0) !== (summary.overall_correct_rate === null)) {
    throw invalidReport();
  }
  if ((summary.window_answered === 0) !== (summary.window_correct_rate === null)) {
    throw invalidReport();
  }
  if (summary.today_answered > summary.total_answered) {
    throw invalidReport();
  }
  if (summary.total_answered === 0 && summary.streak_days !== 0) {
    throw invalidReport();
  }
  if (summary.streak_days > summary.practice_days) {
    throw invalidReport();
  }
  return summary;
}

function parseTrendPoint(value: unknown): LearningTrendPoint {
  if (!isRecord(value)) throw invalidReport();
  const date = reportDate(value.date);
  const answered = reportCount(value.answered);
  const correct = reportCount(value.correct);
  if (correct > answered) throw invalidReport();
  const rate = nullableReportRate(value.correct_rate);
  if ((answered === 0) !== (rate === null)) throw invalidReport();
  return { date, answered, correct, correct_rate: rate };
}

function parseTrendPoints(
  value: unknown,
  scope: LearningReportScope,
): LearningTrendPoint[] {
  if (!isRecord(value) || !Array.isArray(value.points)) {
    throw invalidReport();
  }
  if (value.points.length !== scope.days) throw invalidReport();
  const points = value.points.map(parseTrendPoint);
  if (
    points[0]?.date !== scope.window_start ||
    points[points.length - 1]?.date !== scope.window_end
  ) {
    throw invalidReport();
  }
  for (let index = 1; index < points.length; index += 1) {
    if (points[index].date !== nextDate(points[index - 1].date)) {
      throw invalidReport();
    }
  }
  return points;
}

function parseWrongDigestion(value: unknown): WrongDigestion {
  if (!isRecord(value)) throw invalidReport();
  const active = reportCount(value.active);
  const mastered = reportCount(value.mastered);
  const removed = reportCount(value.removed);
  const total = reportCount(value.total);
  if (total !== active + mastered + removed) throw invalidReport();
  const rate = nullableReportRate(value.rate);
  if ((active + mastered === 0) !== (rate === null)) throw invalidReport();
  return { active, mastered, removed, total, rate };
}

function parseCalibrationTier(
  value: unknown,
  expected: CalibrationDifficulty,
): CalibrationTier {
  if (!isRecord(value)) throw invalidReport();
  if (value.difficulty !== expected) throw invalidReport();
  const answered = reportCount(value.answered);
  const actualRate = nullableReportRate(value.actual_rate);
  const deviation = nullableReportRate(value.deviation);
  if ((answered === 0) !== (actualRate === null)) throw invalidReport();
  if ((answered === 0) !== (deviation === null)) throw invalidReport();
  return {
    difficulty: expected,
    label: reportStr(value.label),
    target_rate: reportRate(value.target_rate),
    actual_rate: actualRate,
    deviation,
    answered,
  };
}

function parseCalibration(value: unknown): DifficultyCalibration {
  if (!isRecord(value) || !Array.isArray(value.tiers)) {
    throw invalidReport();
  }
  const rawTiers = value.tiers;
  if (rawTiers.length !== CALIBRATION_ORDER.length) throw invalidReport();
  const tiers = CALIBRATION_ORDER.map((difficulty, index) =>
    parseCalibrationTier(rawTiers[index], difficulty),
  );
  const sampleCount = reportCount(value.sample_count);
  if (tiers.reduce((sum, tier) => sum + tier.answered, 0) !== sampleCount) {
    throw invalidReport();
  }
  const meanAbsDeviation = nullableReportRate(value.mean_abs_deviation);
  if ((sampleCount === 0) !== (meanAbsDeviation === null)) {
    throw invalidReport();
  }
  return {
    sample_count: sampleCount,
    mean_abs_deviation: meanAbsDeviation,
    tiers,
  };
}

function parsePeriodStats(value: unknown): LearningPeriodStats {
  if (!isRecord(value)) throw invalidReport();
  const start = reportDate(value.start);
  const end = reportDate(value.end);
  if (start > end) throw invalidReport();
  const answered = reportCount(value.answered);
  const correct = reportCount(value.correct);
  if (correct > answered) throw invalidReport();
  const correctRate = nullableReportRate(value.correct_rate);
  if ((answered === 0) !== (correctRate === null)) throw invalidReport();
  if (
    correctRate !== null &&
    Math.abs(correctRate - correct / answered) > 0.0011
  ) {
    throw invalidReport();
  }
  const activeDays = reportCount(value.active_days);
  if (activeDays > answered) throw invalidReport();
  return {
    start,
    end,
    answered,
    correct,
    correct_rate: correctRate,
    active_days: activeDays,
  };
}

function parseWeakPointMove(value: unknown): LearningWeakPointMove {
  if (!isRecord(value)) throw invalidReport();
  return {
    kp_code: reportStr(value.kp_code),
    kp_name: reportStr(value.kp_name),
    before: reportRate(value.before),
    after: reportRate(value.after),
  };
}

function parseWeakPoints(value: unknown): LearningWeakPointsComparison {
  if (
    !isRecord(value) ||
    !Array.isArray(value.entered) ||
    !Array.isArray(value.exited)
  ) {
    throw invalidReport();
  }
  return {
    entered: value.entered.map(parseWeakPointMove),
    exited: value.exited.map(parseWeakPointMove),
  };
}

function parseComparison(value: unknown): LearningPeriodComparison {
  if (!isRecord(value)) throw invalidReport();
  const current = parsePeriodStats(value.current);
  const previous = parsePeriodStats(value.previous);
  if (current.start !== nextDate(previous.end)) throw invalidReport();
  const rawDelta = value.mastery_delta;
  let masteryDelta: number | null = null;
  if (rawDelta !== null) {
    if (
      typeof rawDelta !== "number" ||
      !Number.isFinite(rawDelta) ||
      rawDelta < -1 ||
      rawDelta > 1
    ) {
      throw invalidReport();
    }
    masteryDelta = rawDelta;
  }
  return {
    current,
    previous,
    mastery_delta: masteryDelta,
    weak_points: parseWeakPoints(value.weak_points),
  };
}

export function parseLearningReport(raw: unknown): LearningReport {
  if (!isRecord(raw)) throw invalidReport();
  const scope = parseReportScope(raw.scope);
  const summary = parseReportSummary(raw.summary);
  const points = parseTrendPoints(raw.trend, scope);
  if (
    points.reduce((sum, point) => sum + point.answered, 0) !==
    summary.window_answered
  ) {
    throw invalidReport();
  }
  if (points[points.length - 1]?.answered !== summary.today_answered) {
    throw invalidReport();
  }
  return {
    scope,
    summary,
    trend: { points },
    wrong_digestion: parseWrongDigestion(raw.wrong_digestion),
    difficulty_calibration: parseCalibration(raw.difficulty_calibration),
    comparison: parseComparison(raw.comparison),
  };
}

export async function getLearningReport(
  days: LearningReportDays,
  subjectId?: string,
): Promise<LearningReport> {
  const query = new URLSearchParams({ days: String(days) });
  if (subjectId) query.set("subject_id", subjectId);
  const raw = await apiClient.request<unknown>(
    `/mastery/report?${query.toString()}`,
  );
  return parseLearningReport(raw);
}

export interface LearningActivityDay {
  date: string;
  answered: number;
  correct_rate: number | null;
}

export interface LearningActivity {
  start: string;
  end: string;
  days: LearningActivityDay[];
  total_answered: number;
  active_days: number;
  streak_days: number;
}

function invalidActivity(): ApiError {
  return new ApiError(
    502,
    "ACTIVITY_RESPONSE_INVALID",
    "作答热力响应格式异常，请稍后重试",
  );
}

function activityDate(value: unknown): string {
  if (typeof value !== "string" || !DATE_PATTERN.test(value)) {
    throw invalidActivity();
  }
  const parsed = new Date(`${value}T00:00:00Z`);
  if (
    Number.isNaN(parsed.getTime()) ||
    parsed.toISOString().slice(0, 10) !== value
  ) {
    throw invalidActivity();
  }
  return value;
}

function activityCount(value: unknown): number {
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    !Number.isInteger(value) ||
    value < 0
  ) {
    throw invalidActivity();
  }
  return value;
}

export function parseLearningActivity(raw: unknown): LearningActivity {
  if (!isRecord(raw) || !Array.isArray(raw.days) || raw.days.length === 0) {
    throw invalidActivity();
  }
  const start = activityDate(raw.start);
  const end = activityDate(raw.end);
  if (start > end) throw invalidActivity();
  const days = raw.days.map((item): LearningActivityDay => {
    if (!isRecord(item)) throw invalidActivity();
    const date = activityDate(item.date);
    const answered = activityCount(item.answered);
    const correctRate = item.correct_rate;
    if (answered === 0) {
      if (correctRate !== null) throw invalidActivity();
      return { date, answered, correct_rate: null };
    }
    if (
      typeof correctRate !== "number" ||
      !Number.isFinite(correctRate) ||
      correctRate < 0 ||
      correctRate > 1
    ) {
      throw invalidActivity();
    }
    return { date, answered, correct_rate: correctRate };
  });
  if (days[0]?.date !== start || days[days.length - 1]?.date !== end) {
    throw invalidActivity();
  }
  for (let index = 1; index < days.length; index += 1) {
    if (days[index]!.date !== nextDate(days[index - 1]!.date)) {
      throw invalidActivity();
    }
  }
  const total = activityCount(raw.total_answered);
  const activeDays = activityCount(raw.active_days);
  const streakDays = activityCount(raw.streak_days);
  const sum = days.reduce((accumulator, day) => accumulator + day.answered, 0);
  const active = days.filter((day) => day.answered > 0).length;
  if (total !== sum || activeDays !== active || streakDays > activeDays) {
    throw invalidActivity();
  }
  return {
    start,
    end,
    days,
    total_answered: total,
    active_days: activeDays,
    streak_days: streakDays,
  };
}

export async function getLearningActivity(
  subjectId?: string,
): Promise<LearningActivity> {
  const query = subjectId
    ? `?subject_id=${encodeURIComponent(subjectId)}`
    : "";
  const raw = await apiClient.request<unknown>(`/mastery/activity${query}`);
  return parseLearningActivity(raw);
}
