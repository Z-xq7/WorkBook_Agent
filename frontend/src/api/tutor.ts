import { ApiError, apiClient } from "./http";

export type TutorMode = "hint" | "explain";
export type TutorFollowupMode = "hint" | "explain";

export interface TutorEvidence {
  document_title: string;
  page: number | null;
  snippet: string;
}

export interface TutorUsage {
  used: number;
  limit: number;
  remaining: number;
}

export interface TutorHintItem {
  level: number;
  level_name: string;
  content: string;
  evidence: TutorEvidence[];
  cached: boolean;
  created_at: string;
}

export interface TutorExplain {
  content: string;
  evidence: TutorEvidence[];
  created_at: string;
}

export interface TutorFollowup {
  turn: number;
  mode: TutorFollowupMode;
  question: string;
  answer: string;
  evidence: TutorEvidence[];
  created_at: string;
}

export interface TutorState {
  exercise_id: string;
  question_id: string;
  mode: TutorMode;
  mode_label: string;
  unlocked_level: number;
  max_level: number;
  next_hint_level: number | null;
  can_request_hint: boolean;
  can_request_explain: boolean;
  hints: TutorHintItem[];
  explain: TutorExplain | null;
  followups: TutorFollowup[];
  followup_used: number;
  followup_limit: number;
  usage: TutorUsage;
  can_ask: boolean;
  ai_notice: string;
}

export interface TutorHintResult {
  exercise_id: string;
  question_id: string;
  mode: TutorMode;
  kind: TutorMode;
  level: number;
  level_name: string;
  content: string;
  cached: boolean;
  evidence: TutorEvidence[];
  usage: TutorUsage;
  followup: TutorUsage;
  ai_notice: string;
}

export interface TutorAskResult {
  exercise_id: string;
  question_id: string;
  mode: TutorMode;
  turn: number;
  content: string;
  cached: boolean;
  evidence: TutorEvidence[];
  usage: TutorUsage;
  followup: TutorUsage;
  ai_notice: string;
}

function invalidResponse(): ApiError {
  return new ApiError(
    502,
    "TUTOR_RESPONSE_INVALID",
    "题内提示响应格式异常，请稍后重试",
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function requireString(record: Record<string, unknown>, key: string): string {
  const value = record[key];
  if (typeof value !== "string") throw invalidResponse();
  return value;
}

function requireNumber(record: Record<string, unknown>, key: string): number {
  const value = record[key];
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw invalidResponse();
  }
  return value;
}

function requireBoolean(record: Record<string, unknown>, key: string): boolean {
  const value = record[key];
  if (typeof value !== "boolean") throw invalidResponse();
  return value;
}

function requireMode(record: Record<string, unknown>, key: string): TutorMode {
  const value = record[key];
  if (value !== "hint" && value !== "explain") throw invalidResponse();
  return value;
}

function parseEvidence(value: unknown): TutorEvidence[] {
  if (!Array.isArray(value)) throw invalidResponse();
  return value.map((item) => {
    if (!isRecord(item)) throw invalidResponse();
    const page = item.page;
    if (page !== null && typeof page !== "number") throw invalidResponse();
    return {
      document_title: requireString(item, "document_title"),
      page,
      snippet: requireString(item, "snippet"),
    };
  });
}

function parseUsage(value: unknown): TutorUsage {
  if (!isRecord(value)) throw invalidResponse();
  return {
    used: requireNumber(value, "used"),
    limit: requireNumber(value, "limit"),
    remaining: requireNumber(value, "remaining"),
  };
}

function parseHintItem(value: unknown): TutorHintItem {
  if (!isRecord(value)) throw invalidResponse();
  return {
    level: requireNumber(value, "level"),
    level_name: requireString(value, "level_name"),
    content: requireString(value, "content"),
    evidence: parseEvidence(value.evidence),
    cached: requireBoolean(value, "cached"),
    created_at: requireString(value, "created_at"),
  };
}

function parseExplain(value: unknown): TutorExplain {
  if (!isRecord(value)) throw invalidResponse();
  return {
    content: requireString(value, "content"),
    evidence: parseEvidence(value.evidence),
    created_at: requireString(value, "created_at"),
  };
}

function parseFollowup(value: unknown): TutorFollowup {
  if (!isRecord(value)) throw invalidResponse();
  return {
    turn: requireNumber(value, "turn"),
    mode: requireMode(value, "mode"),
    question: requireString(value, "question"),
    answer: requireString(value, "answer"),
    evidence: parseEvidence(value.evidence),
    created_at: requireString(value, "created_at"),
  };
}

export function parseTutorState(raw: unknown): TutorState {
  if (!isRecord(raw)) throw invalidResponse();
  if (!Array.isArray(raw.hints)) throw invalidResponse();
  if (!Array.isArray(raw.followups)) throw invalidResponse();
  const nextHintLevel = raw.next_hint_level;
  if (nextHintLevel !== null && typeof nextHintLevel !== "number") {
    throw invalidResponse();
  }
  if (raw.explain !== null && !isRecord(raw.explain)) throw invalidResponse();
  return {
    exercise_id: requireString(raw, "exercise_id"),
    question_id: requireString(raw, "question_id"),
    mode: requireMode(raw, "mode"),
    mode_label: requireString(raw, "mode_label"),
    unlocked_level: requireNumber(raw, "unlocked_level"),
    max_level: requireNumber(raw, "max_level"),
    next_hint_level: nextHintLevel,
    can_request_hint: requireBoolean(raw, "can_request_hint"),
    can_request_explain: requireBoolean(raw, "can_request_explain"),
    hints: raw.hints.map(parseHintItem),
    explain: raw.explain === null ? null : parseExplain(raw.explain),
    followups: raw.followups.map(parseFollowup),
    followup_used: requireNumber(raw, "followup_used"),
    followup_limit: requireNumber(raw, "followup_limit"),
    usage: parseUsage(raw.usage),
    can_ask: requireBoolean(raw, "can_ask"),
    ai_notice: requireString(raw, "ai_notice"),
  };
}

export function parseTutorHintResult(raw: unknown): TutorHintResult {
  if (!isRecord(raw)) throw invalidResponse();
  return {
    exercise_id: requireString(raw, "exercise_id"),
    question_id: requireString(raw, "question_id"),
    mode: requireMode(raw, "mode"),
    kind: requireMode(raw, "kind"),
    level: requireNumber(raw, "level"),
    level_name: requireString(raw, "level_name"),
    content: requireString(raw, "content"),
    cached: requireBoolean(raw, "cached"),
    evidence: parseEvidence(raw.evidence),
    usage: parseUsage(raw.usage),
    followup: parseUsage(raw.followup),
    ai_notice: requireString(raw, "ai_notice"),
  };
}

export function parseTutorAskResult(raw: unknown): TutorAskResult {
  if (!isRecord(raw)) throw invalidResponse();
  return {
    exercise_id: requireString(raw, "exercise_id"),
    question_id: requireString(raw, "question_id"),
    mode: requireMode(raw, "mode"),
    turn: requireNumber(raw, "turn"),
    content: requireString(raw, "content"),
    cached: requireBoolean(raw, "cached"),
    evidence: parseEvidence(raw.evidence),
    usage: parseUsage(raw.usage),
    followup: parseUsage(raw.followup),
    ai_notice: requireString(raw, "ai_notice"),
  };
}

export async function getQuestionTutor(
  exerciseId: string,
  questionId: string,
): Promise<TutorState> {
  const raw = await apiClient.request<unknown>(
    `/exercises/${encodeURIComponent(exerciseId)}/tutor?question_id=${encodeURIComponent(questionId)}`,
  );
  return parseTutorState(raw);
}

export async function requestQuestionHint(
  questionId: string,
  exerciseId: string,
  level?: number,
): Promise<TutorHintResult> {
  const body: { exercise_id: string; level?: number } = {
    exercise_id: exerciseId,
  };
  if (level !== undefined) body.level = level;
  const raw = await apiClient.request<unknown>(
    `/questions/${encodeURIComponent(questionId)}/hint`,
    { method: "POST", body },
  );
  return parseTutorHintResult(raw);
}

export async function askQuestionTutor(
  questionId: string,
  exerciseId: string,
  content: string,
): Promise<TutorAskResult> {
  const raw = await apiClient.request<unknown>(
    `/questions/${encodeURIComponent(questionId)}/ask`,
    {
      method: "POST",
      body: { exercise_id: exerciseId, content },
    },
  );
  return parseTutorAskResult(raw);
}
