import type { GenerationTaskCreated } from "./generation";
import { apiClient } from "./http";
import type { BloomLevel } from "./knowledge";

export type RecommendationPath = "prerequisite" | "current" | "consolidate";

export interface RecommendationPathOption {
  path: RecommendationPath;
  applicable: boolean;
  recommended: boolean;
  reason: string;
  scope_kp_id: string | null;
  scope_kp_name: string | null;
  bloom_level: BloomLevel | null;
  count: number;
}

export interface RecommendationItem {
  kp_id: string;
  kp_code: string;
  kp_name: string;
  subject_id: string;
  subject_name: string;
  chapter_id: string;
  chapter_name: string;
  bloom_level: BloomLevel;
  mastery: number;
  overall: number;
  recent_accuracy: number | null;
  recent_sample_count: number;
  score: number;
  recommended_path: RecommendationPath;
  reason: string;
  paths: RecommendationPathOption[];
}

export interface RecommendationOverview {
  generated_at: string;
  items: RecommendationItem[];
}

export function getRecommendations(
  subjectId?: string,
): Promise<RecommendationOverview> {
  const query = subjectId
    ? `?subject_id=${encodeURIComponent(subjectId)}`
    : "";
  return apiClient.request(`/recommendations${query}`);
}

export function startRecommendation(
  kpId: string,
  path: RecommendationPath,
  idempotencyKey: string,
): Promise<GenerationTaskCreated> {
  return apiClient.request(
    `/recommendations/${encodeURIComponent(kpId)}/start`,
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: { path },
    },
  );
}
