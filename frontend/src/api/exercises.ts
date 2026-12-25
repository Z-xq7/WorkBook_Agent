import type { ExerciseDetail, SubmittedAnswer } from "./generation";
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

export interface ExerciseResult {
  exercise_id: string;
  subject: { id: string; code: string; name: string };
  correct_count: number;
  total: number;
  started_at: string;
  submitted_at: string;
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

export function listExercises(status = "", page = 1, size = 20): Promise<ExerciseHistory> {
  const params = new URLSearchParams({ page: String(page), size: String(size) });
  if (status) params.set("status", status);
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

export function getExerciseResult(id: string): Promise<ExerciseResult> {
  return apiClient.request(`/exercises/${id}/result`);
}

export function abandonExercise(id: string): Promise<ExerciseDetail> {
  return apiClient.request(`/exercises/${id}/abandon`, { method: "POST" });
}
