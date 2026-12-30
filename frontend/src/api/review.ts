import type { BloomLevel, Difficulty } from "./knowledge";
import { apiClient } from "./http";

export type ReviewQueueKind = "pending" | "revision";
export type ReviewSort = "quality_desc" | "oldest" | "newest";
export type ReviewAction =
  | "publish"
  | "edit_publish"
  | "reject"
  | "restore"
  | "edit_restore"
  | "discard";
export type ReviewStatus =
  | "auto_passed"
  | "active"
  | "suspended"
  | "discarded";
export type ReviewVisibility = "private" | "public";

export type ReviewQuestionType =
  | "single_choice"
  | "multiple_choice"
  | "judge"
  | "fill_blank"
  | "code_fill"
  | "short_answer"
  | "coding";

export interface ReviewQuestionAnswer {
  correct_keys?: string[];
  blank_answers?: string[][];
  judge_value?: boolean | null;
  reference_points?: string[];
  reference_answer?: string;
}

export interface ReviewPatch {
  stem: string;
  options: { key: string; text: string }[];
  answer: ReviewQuestionAnswer;
  analysis: string;
  error_cause_hint: string;
  difficulty: Difficulty;
  bloom_level: BloomLevel;
  self_assessed_difficulty: Difficulty;
}

export interface ReviewQuestion {
  id: string;
  type: ReviewQuestionType;
  stem: string;
  options: { key: string; text: string }[];
  answer: ReviewQuestionAnswer;
  analysis: string;
  error_cause_hint: string;
  difficulty: Difficulty;
  bloom_level: BloomLevel;
  self_assessed_difficulty: Difficulty;
  subject: { id: string; code: string; name: string };
  knowledge_points: {
    id: string;
    code: string;
    name: string;
    is_primary: boolean;
  }[];
  status: ReviewStatus;
  visibility: ReviewVisibility;
  version: number;
  owner_id: string;
  quality_score: number | null;
  quality_detail: Record<string, unknown> | null;
  source_model: string | null;
  previous_status: string | null;
  previous_visibility: string | null;
  feedback_count: number;
  created_at: string;
  updated_at: string;
}

export interface ReviewFilters {
  queue: ReviewQueueKind;
  subject_id?: string;
  knowledge_point_id?: string;
  question_type?: string;
  model?: string;
  task_id?: string;
  question_id?: string;
  page: number;
  size: number;
  sort: ReviewSort;
}

export interface ReviewQueueResponse {
  items: ReviewQuestion[];
  total: number;
  page: number;
  size: number;
  counts: { pending: number; revision: number };
}

export interface ReviewResult {
  id: string;
  status: ReviewStatus;
  visibility: ReviewVisibility;
  version: number;
  updated_at: string;
}

export interface BatchReviewIssue {
  id: string;
  code: string;
  current_version?: number;
}

export interface BatchReviewReceipt {
  resolved: ReviewResult[];
  conflicts: BatchReviewIssue[];
  unavailable: BatchReviewIssue[];
}

function queryString(filters: ReviewFilters): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  return params.toString();
}

export function listReviewQueue(
  filters: ReviewFilters,
): Promise<ReviewQueueResponse> {
  return apiClient.request(`/admin/review-queue?${queryString(filters)}`);
}

export function resolveQuestion(
  questionId: string,
  payload: {
    version: number;
    action: ReviewAction;
    patch?: ReviewPatch;
    reason?: string;
  },
): Promise<ReviewResult> {
  return apiClient.request(`/admin/review/${questionId}/resolve`, {
    method: "POST",
    body: payload,
  });
}

export function batchResolveReview(payload: {
  action: "publish" | "reject";
  items: { id: string; version: number }[];
  reason?: string;
}): Promise<BatchReviewReceipt> {
  return apiClient.request("/admin/review/resolve", {
    method: "POST",
    body: payload,
  });
}

export function suspendQuestion(
  questionId: string,
  payload: { version: number; reason?: string },
): Promise<ReviewResult> {
  return apiClient.request(`/admin/questions/${questionId}/suspend`, {
    method: "POST",
    body: payload,
  });
}
