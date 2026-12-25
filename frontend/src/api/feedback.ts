import { ApiError, apiClient } from "./http";
import type { ReviewPatch } from "./review";

export type FeedbackType =
  | "wrong_answer"
  | "ambiguous_stem"
  | "out_of_scope"
  | "duplicate"
  | "difficulty_mismatch"
  | "wrong_knowledge_point"
  | "other";

export type FeedbackStatus = "pending" | "adopted" | "rejected";
export type FeedbackResolutionKind =
  | "question_edit"
  | "knowledge_edit"
  | "question_discarded";

export const FEEDBACK_TYPE_OPTIONS: { value: FeedbackType; label: string }[] = [
  { value: "wrong_answer", label: "答案错误" },
  { value: "ambiguous_stem", label: "题干歧义" },
  { value: "out_of_scope", label: "超出课程范围" },
  { value: "duplicate", label: "与已做题重复" },
  { value: "difficulty_mismatch", label: "难度不符" },
  { value: "wrong_knowledge_point", label: "知识点标记有误" },
  { value: "other", label: "其他" },
];

export interface FeedbackItem {
  id: string;
  question_id: string;
  question_stem_preview: string;
  exercise_id: string | null;
  feedback_type: FeedbackType;
  feedback_type_label: string;
  description: string | null;
  status: FeedbackStatus;
  status_label: string;
  resolution_kind: FeedbackResolutionKind | null;
  resolution_label: string | null;
  resolution_note: string | null;
  created_at: string;
  resolved_at: string | null;
  read_at: string | null;
  unread: boolean;
}

export interface MyFeedbackPage {
  items: FeedbackItem[];
  total: number;
  page: number;
  size: number;
  unread_count: number;
}

export interface FeedbackSubmitResult {
  id: string;
  question_id: string;
  exercise_id: string | null;
  feedback_type: FeedbackType;
  feedback_type_label: string;
  description: string | null;
  status: FeedbackStatus;
  status_label: string;
  already_submitted: boolean;
  auto_suspended: boolean;
  created_at: string;
}

export interface AdminFeedbackItem {
  id: string;
  feedback_type: FeedbackType;
  feedback_type_label: string;
  description: string | null;
  status: FeedbackStatus;
  status_label: string;
  resolution_kind: FeedbackResolutionKind | null;
  resolution_label: string | null;
  resolution_note: string | null;
  student: { id: string; login: string };
  resolved_by_login: string | null;
  created_at: string;
  resolved_at: string | null;
  read_at: string | null;
}

export interface FeedbackTypeSummary {
  feedback_type: FeedbackType;
  feedback_type_label: string;
  pending: number;
  adopted: number;
  rejected: number;
}

export interface AdminFeedbackSummary {
  pending: number;
  adopted: number;
  rejected: number;
  by_type: FeedbackTypeSummary[];
}

export interface AdminQuestionFeedbacks {
  question_id: string;
  items: AdminFeedbackItem[];
  summary: AdminFeedbackSummary;
}

export interface KnowledgePatch {
  primary_knowledge_point_id: string;
  knowledge_point_ids: string[];
}

export type FeedbackResolvePayload =
  | {
      action: "adopt_edit";
      version: number;
      patch: ReviewPatch;
      note?: string;
    }
  | {
      action: "adopt_knowledge";
      version: number;
      knowledge_patch: KnowledgePatch;
      note?: string;
    }
  | { action: "reject"; note?: string };

export interface FeedbackResolveResult {
  id: string;
  question_id: string;
  status: FeedbackStatus;
  status_label: string;
  resolution_kind: FeedbackResolutionKind | null;
  resolution_label: string | null;
  resolution_note: string | null;
  resolved_at: string;
  question_version: number;
  question_status: string;
  question_visibility: string;
  pending_count: number;
}

function invalid(): ApiError {
  return new ApiError(
    502,
    "FEEDBACK_RESPONSE_INVALID",
    "题目反馈响应格式异常，请稍后重试",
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

function num(record: Record<string, unknown>, key: string): number {
  const value = record[key];
  if (typeof value !== "number" || !Number.isFinite(value)) throw invalid();
  return value;
}

function bool(record: Record<string, unknown>, key: string): boolean {
  const value = record[key];
  if (typeof value !== "boolean") throw invalid();
  return value;
}

function parseItem(value: unknown): FeedbackItem {
  if (!isRecord(value)) throw invalid();
  return {
    id: str(value, "id"),
    question_id: str(value, "question_id"),
    question_stem_preview: str(value, "question_stem_preview"),
    exercise_id: nullableStr(value, "exercise_id"),
    feedback_type: str(value, "feedback_type") as FeedbackType,
    feedback_type_label: str(value, "feedback_type_label"),
    description: nullableStr(value, "description"),
    status: str(value, "status") as FeedbackStatus,
    status_label: str(value, "status_label"),
    resolution_kind: nullableStr(
      value,
      "resolution_kind",
    ) as FeedbackResolutionKind | null,
    resolution_label: nullableStr(value, "resolution_label"),
    resolution_note: nullableStr(value, "resolution_note"),
    created_at: str(value, "created_at"),
    resolved_at: nullableStr(value, "resolved_at"),
    read_at: nullableStr(value, "read_at"),
    unread: bool(value, "unread"),
  };
}

export function parseMyFeedbackPage(raw: unknown): MyFeedbackPage {
  if (!isRecord(raw)) throw invalid();
  if (!Array.isArray(raw.items)) throw invalid();
  return {
    items: raw.items.map(parseItem),
    total: num(raw, "total"),
    page: num(raw, "page"),
    size: num(raw, "size"),
    unread_count: num(raw, "unread_count"),
  };
}

export function parseFeedbackSubmitResult(raw: unknown): FeedbackSubmitResult {
  if (!isRecord(raw)) throw invalid();
  return {
    id: str(raw, "id"),
    question_id: str(raw, "question_id"),
    exercise_id: nullableStr(raw, "exercise_id"),
    feedback_type: str(raw, "feedback_type") as FeedbackType,
    feedback_type_label: str(raw, "feedback_type_label"),
    description: nullableStr(raw, "description"),
    status: str(raw, "status") as FeedbackStatus,
    status_label: str(raw, "status_label"),
    already_submitted: bool(raw, "already_submitted"),
    auto_suspended: bool(raw, "auto_suspended"),
    created_at: str(raw, "created_at"),
  };
}

function parseAdminItem(value: unknown): AdminFeedbackItem {
  if (!isRecord(value)) throw invalid();
  const student = value.student;
  if (!isRecord(student)) throw invalid();
  return {
    id: str(value, "id"),
    feedback_type: str(value, "feedback_type") as FeedbackType,
    feedback_type_label: str(value, "feedback_type_label"),
    description: nullableStr(value, "description"),
    status: str(value, "status") as FeedbackStatus,
    status_label: str(value, "status_label"),
    resolution_kind: nullableStr(
      value,
      "resolution_kind",
    ) as FeedbackResolutionKind | null,
    resolution_label: nullableStr(value, "resolution_label"),
    resolution_note: nullableStr(value, "resolution_note"),
    student: { id: str(student, "id"), login: str(student, "login") },
    resolved_by_login: nullableStr(value, "resolved_by_login"),
    created_at: str(value, "created_at"),
    resolved_at: nullableStr(value, "resolved_at"),
    read_at: nullableStr(value, "read_at"),
  };
}

function parseTypeSummary(value: unknown): FeedbackTypeSummary {
  if (!isRecord(value)) throw invalid();
  return {
    feedback_type: str(value, "feedback_type") as FeedbackType,
    feedback_type_label: str(value, "feedback_type_label"),
    pending: num(value, "pending"),
    adopted: num(value, "adopted"),
    rejected: num(value, "rejected"),
  };
}

export function parseAdminQuestionFeedbacks(
  raw: unknown,
): AdminQuestionFeedbacks {
  if (!isRecord(raw)) throw invalid();
  if (!Array.isArray(raw.items)) throw invalid();
  const summaryRaw = raw.summary;
  if (!isRecord(summaryRaw) || !Array.isArray(summaryRaw.by_type)) {
    throw invalid();
  }
  return {
    question_id: str(raw, "question_id"),
    items: raw.items.map(parseAdminItem),
    summary: {
      pending: num(summaryRaw, "pending"),
      adopted: num(summaryRaw, "adopted"),
      rejected: num(summaryRaw, "rejected"),
      by_type: summaryRaw.by_type.map(parseTypeSummary),
    },
  };
}

export function parseFeedbackResolveResult(
  raw: unknown,
): FeedbackResolveResult {
  if (!isRecord(raw)) throw invalid();
  return {
    id: str(raw, "id"),
    question_id: str(raw, "question_id"),
    status: str(raw, "status") as FeedbackStatus,
    status_label: str(raw, "status_label"),
    resolution_kind: nullableStr(
      raw,
      "resolution_kind",
    ) as FeedbackResolutionKind | null,
    resolution_label: nullableStr(raw, "resolution_label"),
    resolution_note: nullableStr(raw, "resolution_note"),
    resolved_at: str(raw, "resolved_at"),
    question_version: num(raw, "question_version"),
    question_status: str(raw, "question_status"),
    question_visibility: str(raw, "question_visibility"),
    pending_count: num(raw, "pending_count"),
  };
}

export async function submitQuestionFeedback(
  questionId: string,
  payload: {
    exercise_id: string;
    feedback_type: FeedbackType;
    description?: string;
  },
): Promise<FeedbackSubmitResult> {
  const raw = await apiClient.request<unknown>(
    `/questions/${encodeURIComponent(questionId)}/feedback`,
    { method: "POST", body: payload },
  );
  return parseFeedbackSubmitResult(raw);
}

export async function listMyFeedbacks(params: {
  page?: number;
  size?: number;
  unreadOnly?: boolean;
  questionId?: string;
  exerciseId?: string;
} = {}): Promise<MyFeedbackPage> {
  const query = new URLSearchParams();
  if (params.page !== undefined) query.set("page", String(params.page));
  if (params.size !== undefined) query.set("size", String(params.size));
  if (params.unreadOnly) query.set("unread_only", "true");
  if (params.questionId) query.set("question_id", params.questionId);
  if (params.exerciseId) query.set("exercise_id", params.exerciseId);
  const suffix = query.toString();
  const raw = await apiClient.request<unknown>(
    `/me/feedbacks${suffix ? `?${suffix}` : ""}`,
  );
  return parseMyFeedbackPage(raw);
}

export async function markFeedbackRead(
  feedbackId: string,
): Promise<{ id: string; read_at: string }> {
  const raw = await apiClient.request<unknown>(
    `/me/feedbacks/${encodeURIComponent(feedbackId)}/read`,
    { method: "POST" },
  );
  if (!isRecord(raw)) throw invalid();
  return { id: str(raw, "id"), read_at: str(raw, "read_at") };
}

export async function markAllFeedbacksRead(): Promise<{ updated: number }> {
  const raw = await apiClient.request<unknown>("/me/feedbacks/read-all", {
    method: "POST",
  });
  if (!isRecord(raw)) throw invalid();
  return { updated: num(raw, "updated") };
}

export async function listQuestionFeedbacks(
  questionId: string,
): Promise<AdminQuestionFeedbacks> {
  const raw = await apiClient.request<unknown>(
    `/admin/questions/${encodeURIComponent(questionId)}/feedbacks`,
  );
  return parseAdminQuestionFeedbacks(raw);
}

export async function resolveQuestionFeedback(
  feedbackId: string,
  payload: FeedbackResolvePayload,
): Promise<FeedbackResolveResult> {
  const raw = await apiClient.request<unknown>(
    `/admin/feedbacks/${encodeURIComponent(feedbackId)}/resolve`,
    { method: "POST", body: payload },
  );
  return parseFeedbackResolveResult(raw);
}

