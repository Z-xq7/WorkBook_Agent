import type { ObjectiveQuestionType } from "./generation";
import { apiClient } from "./http";
import type { BloomLevel, Difficulty } from "./knowledge";

export type PaperStrategy = "mastery_driven" | "difficulty_gradient" | "random";

export interface PaperPreviewRequest {
  subject_id: string;
  strategy?: PaperStrategy;
  total_count?: number;
  chapter_ids?: string[];
  knowledge_point_ids?: string[];
}

export interface PaperPreviewItem {
  question_id: string;
  seq: number;
  type: ObjectiveQuestionType;
  stem: string;
  options: { key: string; text: string }[];
  difficulty: Difficulty;
  bloom_level: BloomLevel;
  knowledge_point_id: string;
  knowledge_point_code: string;
  knowledge_point_name: string;
  source: "shared" | "personal";
}

export interface PaperKpAllocation {
  knowledge_point_id: string;
  kp_code: string;
  kp_name: string;
  in_scope: boolean;
  quota: number;
  actual: number;
  gap: number;
  weight: number;
  prerequisite_boosted: boolean;
}

export interface PaperUncoveredPoint {
  knowledge_point_id: string;
  kp_code: string;
  kp_name: string;
}

export interface PaperDifficultyReport {
  enforced: boolean;
  target: Record<Difficulty, number> | null;
  actual: Record<Difficulty, number>;
  satisfied: boolean | null;
}

export interface PaperBloomSubstitution {
  knowledge_point_id: string;
  kp_code: string;
  kp_name: string;
  target_level: BloomLevel;
  fallback_count: number;
}

export interface PaperReport {
  strategy: PaperStrategy;
  target_count: number;
  actual_count: number;
  shortfall: number;
  offline_mode: boolean;
  kp_allocations: PaperKpAllocation[];
  uncovered_kps: PaperUncoveredPoint[];
  difficulty: PaperDifficultyReport;
  bloom_substitutions: PaperBloomSubstitution[];
  dedup_skipped: number;
  pool: {
    available: number;
    shared: number;
    personal: number;
    excluded_recent: number;
  };
  warnings: string[];
}

export interface PaperPreview {
  subject: { id: string; code: string; name: string };
  strategy: PaperStrategy;
  total_count: number;
  scope: {
    chapter_ids: string[];
    knowledge_point_ids: string[];
    knowledge_point_count: number;
  };
  items: PaperPreviewItem[];
  report: PaperReport;
}

export interface WorkbookCreated {
  exercise_id: string;
  source: string;
  total_count: number;
  item_count: number;
  offline_mode: boolean;
  report: PaperReport;
}

export function previewWorkbook(
  payload: PaperPreviewRequest,
): Promise<PaperPreview> {
  return apiClient.request("/exercises/preview", {
    method: "POST",
    body: payload,
  });
}

export function createWorkbookExercise(
  payload: PaperPreviewRequest & { question_ids: string[] },
  idempotencyKey: string,
): Promise<WorkbookCreated> {
  return apiClient.request("/exercises", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: payload,
  });
}
