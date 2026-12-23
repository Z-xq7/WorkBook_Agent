import type { ObjectiveQuestionType } from "./generation";
import { apiClient } from "./http";
import type { BloomLevel, Difficulty } from "./knowledge";

export type PresetKind = "kp_drill" | "chapter" | "type_drill" | "mock";
export type PresetStatus = "draft" | "published" | "maintenance" | "offline";
export type PresetDifficulty = Difficulty;
export type PresetPaperSource = "preset" | "personal_weak";

export const PRESET_KIND_LABELS: Record<PresetKind, string> = {
  kp_drill: "考点专项",
  chapter: "章节综合",
  type_drill: "题型专练",
  mock: "期末模拟",
};

export const PRESET_KIND_OPTIONS: { value: PresetKind; label: string }[] = (
  Object.keys(PRESET_KIND_LABELS) as PresetKind[]
).map((value) => ({ value, label: PRESET_KIND_LABELS[value] }));

export const PRESET_STATUS_LABELS: Record<PresetStatus, string> = {
  draft: "草稿",
  published: "已上架",
  maintenance: "待维护",
  offline: "已下架",
};

export const PRESET_DIFFICULTY_LABELS: Record<PresetDifficulty, string> = {
  basic: "基础",
  intermediate: "提高",
  advanced: "综合",
};

export const PRESET_DIFFICULTY_ORDER: PresetDifficulty[] = [
  "basic",
  "intermediate",
  "advanced",
];

export const PRESET_SOURCE_LABELS: Record<PresetPaperSource, string> = {
  preset: "预置题",
  personal_weak: "个人薄弱题",
};

export const PRESET_BLOOM_LABELS: Record<string, string> = {
  remember: "记忆",
  understand: "理解",
  apply: "应用",
  analyze: "分析",
};

export const PRESET_ADD_WAY_LABELS: Record<string, string> = {
  manual: "手工",
  replaced: "校验替换",
  ai_fill: "待补题",
};

export const PRESET_DEFAULT_RATIO: Record<PresetDifficulty, number> = {
  basic: 50,
  intermediate: 35,
  advanced: 15,
};

export const PRESET_DEFAULT_TARGETS: Record<PresetKind, number> = {
  kp_drill: 15,
  chapter: 20,
  type_drill: 15,
  mock: 30,
};

export const PRESET_TARGET_MIN = 5;
export const PRESET_TARGET_MAX = 30;
export const PRESET_EST_MIN = 1;
export const PRESET_EST_MAX = 600;
export const PRESET_SORT_MAX = 9999;
export const PRESET_TITLE_MAX = 128;
export const PRESET_INTRO_MAX = 1000;
export const PRESET_MAX_ITEMS = 50;
export const PRESET_APPEND_MIN = 0;
export const PRESET_APPEND_MAX = 10;
export const PRESET_APPEND_DEFAULT = 5;

export interface PresetSubject {
  id: string;
  code: string;
  name: string;
}

export interface PresetScopePoint {
  id: string;
  code: string;
  name: string;
}

export interface PresetOption {
  key: string;
  text: string;
}

export interface PresetLatestAttempt {
  exercise_id: string;
  mode: string;
  exercise_status: string;
  correct_count: number | null;
  correct_rate: number | null;
  submitted_at: string | null;
  created_at: string;
}

export interface PresetLatestScore {
  correct_count: number;
  item_count: number;
  correct_rate: number;
  submitted_at: string;
}

export interface PresetPaperSummary {
  id: string;
  subject: PresetSubject;
  title: string;
  kind: PresetKind;
  intro: string | null;
  target_count: number;
  est_minutes: number;
  difficulty_ratio: Record<PresetDifficulty, number>;
  dominant_difficulty: PresetDifficulty;
  sort_no: number;
  attempt_count: number;
  completed: boolean;
  latest_attempt: PresetLatestAttempt | null;
  latest_score: PresetLatestScore | null;
  active_exercise_id: string | null;
}

export interface PresetPaperPage {
  items: PresetPaperSummary[];
  total: number;
  page: number;
  size: number;
}

export interface PresetPaperItemPreview {
  seq: number;
  question_id: string;
  type: ObjectiveQuestionType;
  stem: string;
  options: PresetOption[];
  difficulty: PresetDifficulty;
  bloom_level: BloomLevel;
  knowledge_point_code: string;
  knowledge_point_name: string;
}

export interface PresetPaperScope {
  chapter: PresetScopePoint | null;
  knowledge_points: PresetScopePoint[];
}

export interface PresetPaperDetail extends PresetPaperSummary {
  items: PresetPaperItemPreview[];
  scope: PresetPaperScope;
  replaced_count: number;
  last_validated_at: string | null;
}

export interface PresetPaperListParams {
  subject_id?: string;
  kind?: PresetKind | "";
  difficulty?: PresetDifficulty | "";
  search?: string;
  page?: number;
  size?: number;
}

export interface PresetPaperStartResult {
  exercise_id: string;
  source: string;
  mode: string;
  item_count: number;
  append_requested: number;
  appended_count: number;
  replaced_count: number;
  offline_mode: boolean;
}

export interface PresetValidationIssue {
  code: string;
  message: string;
  question_ids: string[];
  details?: Record<string, unknown> | null;
}

export interface PresetValidationReport {
  passed: boolean;
  issues: PresetValidationIssue[];
  checks: Record<string, unknown>;
}

export interface PresetPaperAdminSummary {
  id: string;
  subject: PresetSubject;
  title: string;
  kind: PresetKind;
  question_type: string | null;
  target_count: number;
  item_count: number;
  difficulty_ratio: Record<PresetDifficulty, number>;
  status: PresetStatus;
  version: number;
  sort_no: number;
  est_minutes: number;
  last_validated_at: string | null;
  updated_at: string;
}

export interface PresetPaperAdminPage {
  items: PresetPaperAdminSummary[];
  total: number;
  page: number;
  size: number;
}

export interface PresetPaperAdminListParams {
  subject_id?: string;
  kind?: PresetKind | "";
  status?: PresetStatus | "";
  search?: string;
  page?: number;
  size?: number;
}

export interface PresetAdminPoint {
  id: string;
  code: string;
  name: string;
}

export interface PresetAdminItem {
  seq: number;
  question_id: string;
  question_version: number;
  add_way: string;
  type: string | null;
  stem: string;
  options: PresetOption[];
  difficulty: PresetDifficulty | null;
  bloom_level: BloomLevel | null;
  primary_knowledge_point: PresetAdminPoint | null;
  current_status: string | null;
  current_visibility: string | null;
  current_version: number | null;
  unavailable_reason: string | null;
}

export interface PresetPaperAdminDetail {
  id: string;
  subject: PresetSubject;
  title: string;
  kind: PresetKind;
  question_type: string | null;
  chapter: PresetAdminPoint | null;
  knowledge_point_ids: string[];
  knowledge_points: PresetAdminPoint[];
  target_count: number;
  difficulty_ratio: Record<PresetDifficulty, number>;
  dominant_difficulty: PresetDifficulty;
  est_minutes: number;
  intro: string | null;
  sort_no: number;
  status: PresetStatus;
  version: number;
  last_validated_at: string | null;
  created_at: string;
  updated_at: string;
  items: PresetAdminItem[];
  validation: PresetValidationReport;
  validity: { replaced_count: number; invalid_count: number };
  replaced_count: number;
  invalid_count: number;
}

export interface PresetPaperSaveRequest {
  title: string;
  subject_id: string;
  kind: PresetKind;
  intro?: string | null;
  target_count?: number;
  question_type?: string | null;
  chapter_id?: string | null;
  knowledge_point_ids?: string[];
  difficulty_ratio?: Record<PresetDifficulty, number>;
  est_minutes?: number;
  sort_no?: number;
  items?: { question_id: string }[];
}

export interface PresetPaperUpdateRequest extends PresetPaperSaveRequest {
  expected_version: number;
}

export interface AdminQuestionCandidate {
  question_id: string;
  type: ObjectiveQuestionType;
  stem: string;
  options: PresetOption[];
  answer: Record<string, unknown>;
  analysis: string;
  error_cause_hint: string;
  difficulty: PresetDifficulty;
  bloom_level: BloomLevel;
  primary_knowledge_point: PresetAdminPoint;
  version: number;
  quality_score: number | null;
  created_at: string;
}

export interface AdminQuestionPage {
  items: AdminQuestionCandidate[];
  total: number;
  page: number;
  size: number;
}

export interface AdminQuestionQuery {
  subject_id: string;
  knowledge_point_id?: string;
  question_type?: string;
  difficulty?: PresetDifficulty | "";
  search?: string;
  page?: number;
  size?: number;
}

type QueryValue = string | number | boolean | undefined | null;

function withQuery(path: string, params: Record<string, QueryValue>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") {
      continue;
    }
    search.set(key, String(value));
  }
  const query = search.toString();
  return query ? `${path}?${query}` : path;
}

export function listPresetPapers(
  params: PresetPaperListParams = {},
): Promise<PresetPaperPage> {
  return apiClient.request(
    withQuery("/preset-papers", {
      subject_id: params.subject_id,
      kind: params.kind,
      difficulty: params.difficulty,
      search: params.search,
      page: params.page,
      size: params.size,
    }),
  );
}

export function getPresetPaper(id: string): Promise<PresetPaperDetail> {
  return apiClient.request(`/preset-papers/${id}`);
}

export function startPresetPaper(
  id: string,
  appendWeakCount: number,
  idempotencyKey: string,
): Promise<PresetPaperStartResult> {
  return apiClient.request(`/preset-papers/${id}/start`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: { append_weak_count: appendWeakCount },
  });
}

export function listAdminPresetPapers(
  params: PresetPaperAdminListParams = {},
): Promise<PresetPaperAdminPage> {
  return apiClient.request(
    withQuery("/admin/preset-papers", {
      subject_id: params.subject_id,
      kind: params.kind,
      status: params.status,
      search: params.search,
      page: params.page,
      size: params.size,
    }),
  );
}

export function getAdminPresetPaper(id: string): Promise<PresetPaperAdminDetail> {
  return apiClient.request(`/admin/preset-papers/${id}`);
}

export function createAdminPresetPaper(
  payload: PresetPaperSaveRequest,
): Promise<PresetPaperAdminDetail> {
  return apiClient.request("/admin/preset-papers", {
    method: "POST",
    body: payload,
  });
}

export function updateAdminPresetPaper(
  id: string,
  payload: PresetPaperUpdateRequest,
): Promise<PresetPaperAdminDetail> {
  return apiClient.request(`/admin/preset-papers/${id}`, {
    method: "PUT",
    body: payload,
  });
}

export async function deleteAdminPresetPaper(id: string): Promise<void> {
  await apiClient.request(`/admin/preset-papers/${id}`, {
    method: "DELETE",
  });
}

export function copyAdminPresetPaper(
  id: string,
  title?: string,
): Promise<PresetPaperAdminDetail> {
  const body = title === undefined ? {} : { title };
  return apiClient.request(`/admin/preset-papers/${id}/copy`, {
    method: "POST",
    body,
  });
}

export function publishAdminPresetPaper(
  id: string,
  expectedVersion: number,
): Promise<PresetPaperAdminDetail> {
  return apiClient.request(`/admin/preset-papers/${id}/publish`, {
    method: "POST",
    body: { expected_version: expectedVersion },
  });
}

export function offlineAdminPresetPaper(
  id: string,
  expectedVersion: number,
): Promise<PresetPaperAdminDetail> {
  return apiClient.request(`/admin/preset-papers/${id}/offline`, {
    method: "POST",
    body: { expected_version: expectedVersion },
  });
}

export function validateAdminPresetPaper(
  id: string,
): Promise<PresetPaperAdminDetail> {
  return apiClient.request(`/admin/preset-papers/${id}/validate`, {
    method: "POST",
  });
}

export function listAdminQuestions(
  params: AdminQuestionQuery,
): Promise<AdminQuestionPage> {
  return apiClient.request(
    withQuery("/admin/questions", {
      subject_id: params.subject_id,
      knowledge_point_id: params.knowledge_point_id,
      question_type: params.question_type,
      difficulty: params.difficulty,
      search: params.search,
      page: params.page,
      size: params.size,
    }),
  );
}
