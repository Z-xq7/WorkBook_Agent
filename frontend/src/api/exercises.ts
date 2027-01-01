import type {
  ExerciseDetail,
  ExerciseMode,
  PracticeCheckResult,
  SubmittedAnswer,
} from "./generation";
import type { AttributionResult } from "./attribution";
import { apiClient } from "./http";

export interface ExerciseHistory {
  items: {
    id: string;
    subject: { id: string; code: string; name: string };
    source: string;
    status: string;
    item_count: number;
    answered_count: number;
    correct_count: number | null;
    started_at: string;
    submitted_at: string | null;
  }[];
  total: number;
  page: number;
  size: number;
}

export type ReferenceGradeStatus =
  | "pending"
  | "completed"
  | "failed"
  | "unanswered";

export interface ReferencePointResult {
  text: string;
  hit: boolean;
  similarity: number;
}

export interface ReferenceGrade {
  status: ReferenceGradeStatus;
  score: number | null;
  max_score: number;
  pass_score: number;
  points: ReferencePointResult[];
  reason: string | null;
  error: string | null;
  ai_notice: string;
}

export interface ReferenceRetryResult {
  retried: number;
  reference_pending: number;
  reference_failed: number;
}

export interface ExerciseResult {
  exercise_id: string;
  subject: { id: string; code: string; name: string };
  correct_count: number;
  total: number;
  started_at: string;
  submitted_at: string;
  reference_pending?: number;
  reference_failed?: number;
  items: {
    item_id: string;
    question_id: string;
    seq: number;
    type: string;
    stem: string;
    options: { key: string; text: string }[];
    submitted_answer: SubmittedAnswer;
    is_correct: boolean;
    score: number;
    correct_answer: Record<string, unknown>;
    analysis: string;
    error_cause_hint: string;
    duration_ms: number | null;
    attribution: AttributionResult | null;
    reference_grade?: ReferenceGrade | null;
  }[];
  mastery_changes?: {
    knowledge_point_id: string;
    knowledge_point_code: string;
    knowledge_point_name: string;
    bloom_level: string;
    before_value: number;
    after_value: number;
    window_rate: number;
  }[];
}

export function listExercises(
  status = "",
  page = 1,
  size = 20,
  date = "",
): Promise<ExerciseHistory> {
  const params = new URLSearchParams({ page: String(page), size: String(size) });
  if (status) params.set("status", status);
  if (date) params.set("date", date);
  return apiClient.request(`/exercises?${params}`);
}

export function saveDraft(
  exerciseId: string,
  payload: {
    item_id: string;
    answer: SubmittedAnswer;
    marked_for_review: boolean;
    duration_ms: number | null;
  },
): Promise<{ saved_at: string }> {
  return apiClient.request(`/exercises/${exerciseId}/draft`, {
    method: "POST",
    body: payload,
  });
}

export function submitExercise(
  exerciseId: string,
  answers: { item_id: string; answer: SubmittedAnswer; duration_ms: number | null }[],
  idempotencyKey: string,
): Promise<ExerciseResult> {
  return apiClient.request(`/exercises/${exerciseId}/submit`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: { answers },
  });
}

export function setExerciseMode(
  exerciseId: string,
  mode: ExerciseMode,
): Promise<{ exercise_id: string; mode: ExerciseMode }> {
  return apiClient.request(`/exercises/${exerciseId}/mode`, {
    method: "PUT",
    body: { mode },
  });
}

export function checkExerciseItem(
  exerciseId: string,
  itemId: string,
  payload: { answer: SubmittedAnswer; duration_ms: number | null },
): Promise<PracticeCheckResult & { item_id: string }> {
  return apiClient.request(`/exercises/${exerciseId}/items/${itemId}/check`, {
    method: "POST",
    body: payload,
  });
}

export function getExerciseResult(id: string): Promise<ExerciseResult> {
  return apiClient.request(`/exercises/${id}/result`);
}

export function abandonExercise(id: string): Promise<ExerciseDetail> {
  return apiClient.request(`/exercises/${id}/abandon`, { method: "POST" });
}


export function retryReferenceGrades(
  exerciseId: string,
): Promise<ReferenceRetryResult> {
  return apiClient.request(`/exercises/${exerciseId}/reference-grades/retry`, {
    method: "POST",
  });
}
