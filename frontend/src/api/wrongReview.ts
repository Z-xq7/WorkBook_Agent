import { apiClient } from "./http";
import type { GenerationTaskCreated } from "./generation";
import type { AttributionResult } from "./attribution";
import type { ReferenceGrade } from "./exercises";

export type WrongStatus = "active" | "mastered" | "removed";
export type ErrorCause = "concept" | "review" | "calculation" | "method";
export type ReviewedQuestionType =
  | "single_choice"
  | "multiple_choice"
  | "judge"
  | "fill_blank"
  | "code_fill"
  | "short_answer"
  | "coding";
export type WrongQuestionType = ReviewedQuestionType;

export interface ChoiceOption {
  key: string;
  text: string;
}

export interface SubmittedAnswer {
  keys: string[];
  judge_value: boolean | null;
  blanks: string[];
  text: string | null;
}

export interface WrongQuestionQuery {
  status?: WrongStatus;
  knowledge_point_id?: string;
  error_cause?: ErrorCause;
  from?: string;
  to?: string;
  search?: string;
  favorite?: boolean;
  page?: number;
  size?: number;
}

export interface WrongQuestion {
  id: string;
  question_id: string;
  exercise_id: string;
  type: WrongQuestionType;
  stem: string;
  options: ChoiceOption[];
  correct_answer: Record<string, unknown>;
  analysis: string;
  last_submitted_answer: SubmittedAnswer;
  attribution: AttributionResult | null;
  knowledge_point_codes: string[];
  wrong_count: number;
  error_cause: ErrorCause | null;
  interval_round: number;
  consecutive_correct: number;
  status: WrongStatus;
  is_favorite: boolean;
  question_available: boolean;
  last_wrong_at: string;
}

export interface CreateVariantsInput {
  error_cause?: ErrorCause | null;
  count?: 1 | 2 | 3;
}

export interface WrongQuestionPage {
  items: WrongQuestion[];
  total: number;
  page: number;
  size: number;
}

export interface ReviewItem {
  plan_id: string;
  round: number;
  due_date: string;
  wrong_id: string;
  question_id: string;
  type: ReviewedQuestionType;
  stem: string;
  options: ChoiceOption[];
  blank_count: number;
  difficulty: string;
  bloom_level: string;
  knowledge_point_codes: string[];
}

export interface MasteryChange {
  knowledge_point_id: string;
  knowledge_point_code: string;
  knowledge_point_name: string;
  bloom_level: string;
  before_value: number;
  after_value: number;
  window_rate: number;
}

export interface ReviewResult {
  plan_id: string;
  exercise_id: string;
  is_correct: boolean;
  score: number;
  analysis: string;
  correct_answer: Record<string, unknown>;
  mastery_changes: MasteryChange[];
  attribution: AttributionResult | null;
  wrong_status: WrongStatus;
  next_due_date: string | null;
  next_plan_id: string | null;
  reference_grade?: ReferenceGrade | null;
}

export function listWrong(query: WrongQuestionQuery = {}): Promise<WrongQuestionPage> {
  const params = new URLSearchParams({
    page: String(query.page ?? 1),
    size: String(query.size ?? 20),
  });
  if (query.status) params.set("status", query.status);
  if (query.knowledge_point_id) {
    params.set("knowledge_point_id", query.knowledge_point_id);
  }
  if (query.error_cause) params.set("error_cause", query.error_cause);
  if (query.from) params.set("from", query.from);
  if (query.to) params.set("to", query.to);
  if (query.search?.trim()) params.set("search", query.search.trim());
  if (query.favorite !== undefined) {
    params.set("favorite", String(query.favorite));
  }
  return apiClient.request(`/wrong-questions?${params}`);
}

export function setFavorite(
  id: string,
  favorite: boolean,
): Promise<{ id: string; is_favorite: boolean }> {
  return apiClient.request(`/wrong-questions/${id}/favorite`, {
    method: "PUT",
    body: { favorite },
  });
}

export function removeWrong(
  id: string,
): Promise<{ id: string; status: WrongStatus }> {
  return apiClient.request(`/wrong-questions/${id}/remove`, {
    method: "PUT",
  });
}

export function updateWrongCause(
  id: string,
  errorCause: ErrorCause | null,
): Promise<{ id: string; error_cause: ErrorCause | null }> {
  return apiClient.request(`/wrong-questions/${id}`, {
    method: "PATCH",
    body: { error_cause: errorCause },
  });
}

export function todayReviews(): Promise<{ items: ReviewItem[] }> {
  return apiClient.request("/review/today");
}

export function finishReview(
  planId: string,
  idempotencyKey: string,
  answer: SubmittedAnswer,
  durationMs: number,
): Promise<ReviewResult> {
  return apiClient.request(`/review/${planId}/finish`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: { answer, duration_ms: durationMs },
  });
}

export function createVariants(
  wrongId: string,
  input: CreateVariantsInput,
  idempotencyKey: string,
): Promise<GenerationTaskCreated> {
  return apiClient.request(`/wrong-questions/${wrongId}/variants`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: input,
  });
}

export function diagnoseWrong(wrongId: string): Promise<AttributionResult> {
  return apiClient.request(`/wrong-questions/${wrongId}/diagnose`, {
    method: "POST",
  });
}
