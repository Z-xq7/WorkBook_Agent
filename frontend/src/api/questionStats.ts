import { ApiError, apiClient } from "./http";

export type StatsQuestionStatus =
  | "generating"
  | "auto_passed"
  | "active"
  | "suspended"
  | "discarded";
export type StatsDifficulty = "basic" | "intermediate" | "advanced";
export type StatsSource = "ai" | "human" | "import";

const STATUS_VALUES = new Set<string>([
  "generating",
  "auto_passed",
  "active",
  "suspended",
  "discarded",
]);
const DIFFICULTY_VALUES = new Set<string>([
  "basic",
  "intermediate",
  "advanced",
]);
const SOURCE_VALUES = new Set<string>(["ai", "human", "import"]);
const VISIBILITY_VALUES = new Set<string>(["private", "public"]);

export interface StatsSubject {
  id: string;
  code: string;
  name: string;
  is_active: boolean;
}

export interface StatsOverview {
  pool_total: number;
  pending_public: number;
  revision_backlog: number;
  pending_feedback: number;
}

export interface StatsStatusItem {
  status: StatsQuestionStatus;
  label: string;
  count: number;
}

export interface StatsDifficultyItem {
  difficulty: StatsDifficulty;
  label: string;
  count: number;
}

export interface StatsSourceItem {
  source: StatsSource;
  label: string;
  count: number;
}

export interface StatsKnowledgePoint {
  id: string;
  code: string;
  name: string;
  chapter_id: string;
  chapter_name: string;
  is_active: boolean;
  count: number;
}

export interface FeedbackHotQuestion {
  question_id: string;
  stem_preview: string;
  type: string;
  type_label: string;
  status: StatsQuestionStatus;
  status_label: string;
  visibility: "private" | "public";
  feedback_count: number;
  pending_feedback_count: number;
  top_feedback_type: string | null;
  top_feedback_type_label: string | null;
  latest_feedback_at: string;
}

export type StatsTrendDays = 7 | 30;

export interface StatsTrendPoint {
  date: string;
  new_questions: number;
  review_passed: number;
  review_rejected: number;
  new_feedback: number;
  resolved_feedback: number;
}

export interface StatsTrend {
  days: StatsTrendDays;
  points: StatsTrendPoint[];
}

export interface StatsGenerationGate {
  gate: string;
  label: string;
  count: number;
}

export interface QuestionStats {
  subject: StatsSubject;
  overview: StatsOverview;
  status_distribution: StatsStatusItem[];
  difficulty_distribution: StatsDifficultyItem[];
  source_distribution: StatsSourceItem[];
  knowledge_points: StatsKnowledgePoint[];
  feedback_top: FeedbackHotQuestion[];
  trend: StatsTrend;
  generation_gates: StatsGenerationGate[];
}

function invalid(): ApiError {
  return new ApiError(
    502,
    "STATS_RESPONSE_INVALID",
    "题库统计响应格式异常，请稍后重试",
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

function enumStr<T extends string>(
  record: Record<string, unknown>,
  key: string,
  allowed: Set<string>,
): T {
  const value = str(record, key);
  if (!allowed.has(value)) throw invalid();
  return value as T;
}

function bool(record: Record<string, unknown>, key: string): boolean {
  const value = record[key];
  if (typeof value !== "boolean") throw invalid();
  return value;
}

function count(record: Record<string, unknown>, key: string): number {
  const value = record[key];
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    !Number.isInteger(value) ||
    value < 0
  ) {
    throw invalid();
  }
  return value;
}

function list(raw: Record<string, unknown>, key: string): unknown[] {
  const value = raw[key];
  if (!Array.isArray(value)) throw invalid();
  return value;
}

function parseSubject(value: unknown): StatsSubject {
  if (!isRecord(value)) throw invalid();
  return {
    id: str(value, "id"),
    code: str(value, "code"),
    name: str(value, "name"),
    is_active: bool(value, "is_active"),
  };
}

function parseOverview(value: unknown): StatsOverview {
  if (!isRecord(value)) throw invalid();
  return {
    pool_total: count(value, "pool_total"),
    pending_public: count(value, "pending_public"),
    revision_backlog: count(value, "revision_backlog"),
    pending_feedback: count(value, "pending_feedback"),
  };
}

function parseStatusItem(value: unknown): StatsStatusItem {
  if (!isRecord(value)) throw invalid();
  return {
    status: enumStr<StatsQuestionStatus>(value, "status", STATUS_VALUES),
    label: str(value, "label"),
    count: count(value, "count"),
  };
}

function parseDifficultyItem(value: unknown): StatsDifficultyItem {
  if (!isRecord(value)) throw invalid();
  return {
    difficulty: enumStr<StatsDifficulty>(
      value,
      "difficulty",
      DIFFICULTY_VALUES,
    ),
    label: str(value, "label"),
    count: count(value, "count"),
  };
}

function parseSourceItem(value: unknown): StatsSourceItem {
  if (!isRecord(value)) throw invalid();
  return {
    source: enumStr<StatsSource>(value, "source", SOURCE_VALUES),
    label: str(value, "label"),
    count: count(value, "count"),
  };
}

function parseKnowledgePoint(value: unknown): StatsKnowledgePoint {
  if (!isRecord(value)) throw invalid();
  return {
    id: str(value, "id"),
    code: str(value, "code"),
    name: str(value, "name"),
    chapter_id: str(value, "chapter_id"),
    chapter_name: str(value, "chapter_name"),
    is_active: bool(value, "is_active"),
    count: count(value, "count"),
  };
}

function parseHotQuestion(value: unknown): FeedbackHotQuestion {
  if (!isRecord(value)) throw invalid();
  return {
    question_id: str(value, "question_id"),
    stem_preview: str(value, "stem_preview"),
    type: str(value, "type"),
    type_label: str(value, "type_label"),
    status: enumStr<StatsQuestionStatus>(value, "status", STATUS_VALUES),
    status_label: str(value, "status_label"),
    visibility: enumStr<"private" | "public">(
      value,
      "visibility",
      VISIBILITY_VALUES,
    ),
    feedback_count: count(value, "feedback_count"),
    pending_feedback_count: count(value, "pending_feedback_count"),
    top_feedback_type: nullableStr(value, "top_feedback_type"),
    top_feedback_type_label: nullableStr(value, "top_feedback_type_label"),
    latest_feedback_at: str(value, "latest_feedback_at"),
  };
}

const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

function parseTrendPoint(value: unknown): StatsTrendPoint {
  if (!isRecord(value)) throw invalid();
  const day = str(value, "date");
  if (!DATE_PATTERN.test(day)) throw invalid();
  return {
    date: day,
    new_questions: count(value, "new_questions"),
    review_passed: count(value, "review_passed"),
    review_rejected: count(value, "review_rejected"),
    new_feedback: count(value, "new_feedback"),
    resolved_feedback: count(value, "resolved_feedback"),
  };
}

function parseTrend(value: unknown): StatsTrend {
  if (!isRecord(value)) throw invalid();
  const rawDays = value.days;
  if (rawDays !== 7 && rawDays !== 30) throw invalid();
  const points = list(value, "points").map(parseTrendPoint);
  if (points.length !== rawDays) throw invalid();
  return { days: rawDays, points };
}

function parseGenerationGate(value: unknown): StatsGenerationGate {
  if (!isRecord(value)) throw invalid();
  return {
    gate: str(value, "gate"),
    label: str(value, "label"),
    count: count(value, "count"),
  };
}

export function parseQuestionStats(raw: unknown): QuestionStats {
  if (!isRecord(raw)) throw invalid();
  return {
    subject: parseSubject(raw.subject),
    overview: parseOverview(raw.overview),
    status_distribution: list(raw, "status_distribution").map(
      parseStatusItem,
    ),
    difficulty_distribution: list(raw, "difficulty_distribution").map(
      parseDifficultyItem,
    ),
    source_distribution: list(raw, "source_distribution").map(
      parseSourceItem,
    ),
    knowledge_points: list(raw, "knowledge_points").map(
      parseKnowledgePoint,
    ),
    feedback_top: list(raw, "feedback_top").map(parseHotQuestion),
    trend: parseTrend(raw.trend),
    generation_gates: list(raw, "generation_gates").map(
      parseGenerationGate,
    ),
  };
}

export async function getQuestionStats(
  subjectId: string,
  days: StatsTrendDays = 7,
): Promise<QuestionStats> {
  const raw = await apiClient.request<unknown>(
    `/admin/question-stats?subject_id=${encodeURIComponent(subjectId)}&days=${days}`,
  );
  return parseQuestionStats(raw);
}
