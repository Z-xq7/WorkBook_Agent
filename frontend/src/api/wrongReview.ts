import { apiClient } from "./http";

export interface WrongQuestion {
  id: string; question_id: string; stem: string; options: { key: string; text: string }[];
  correct_answer: Record<string, unknown>; analysis: string; knowledge_point_codes: string[];
  wrong_count: number; error_cause: string | null; interval_round: number; consecutive_correct: number;
  status: string; is_favorite: boolean; question_available: boolean; last_wrong_at: string;
}
export interface ReviewItem {
  plan_id: string; round: number; due_date: string; wrong_id: string; question_id: string;
  stem: string; options: { key: string; text: string }[]; difficulty: string; bloom_level: string;
  knowledge_point_codes: string[];
}
export function listWrong(page = 1, knowledgePointId = ""): Promise<{ items: WrongQuestion[]; total: number }> {
  const p = new URLSearchParams({ page: String(page), size: "20" });
  if (knowledgePointId) p.set("knowledge_point_id", knowledgePointId);
  return apiClient.request(`/wrong-questions?${p}`);
}
export function setFavorite(id: string, favorite: boolean): Promise<unknown> {
  return apiClient.request(`/wrong-questions/${id}/favorite`, { method: "PUT", body: { favorite } });
}
export function removeWrong(id: string): Promise<unknown> {
  return apiClient.request(`/wrong-questions/${id}/remove`, { method: "PUT" });
}
export function todayReviews(): Promise<{ items: ReviewItem[] }> {
  return apiClient.request("/review/today");
}
export function finishReview(planId: string, key: string, answer: { keys: string[] }, durationMs: number): Promise<Record<string, unknown>> {
  return apiClient.request(`/review/${planId}/finish`, {
    method: "POST",
    headers: { "Idempotency-Key": key },
    body: { answer: { keys: answer.keys, judge_value: null, blanks: [], text: null }, duration_ms: durationMs },
  });
}
