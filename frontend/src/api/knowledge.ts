import { apiClient } from "./http";

export const BLOOM_OPTIONS = [
  { value: "remember", label: "记忆" },
  { value: "understand", label: "理解" },
  { value: "apply", label: "应用" },
  { value: "analyze", label: "分析" },
] as const;

export type BloomLevel = (typeof BLOOM_OPTIONS)[number]["value"];
export type Difficulty = "basic" | "intermediate" | "advanced";

export interface Relation {
  id: string;
  subject_id: string;
  prerequisite_id: string;
  knowledge_point_id: string;
  prerequisite_code: string;
  knowledge_point_code: string;
  strength: string;
  created_by: string;
  created_at: string;
}

export interface KnowledgePoint {
  id: string;
  subject_id: string;
  chapter_id: string;
  code: string;
  name: string;
  description: string | null;
  reference_difficulty: Difficulty;
  bloom_levels: BloomLevel[];
  sort_order: number;
  is_active: boolean;
  prerequisites?: Relation[];
  dependents?: Relation[];
}

export interface Chapter {
  id: string;
  subject_id: string;
  code: string;
  name: string;
  description: string | null;
  sort_order: number;
  is_active: boolean;
  knowledge_points?: KnowledgePoint[];
}

export interface Subject {
  id: string;
  code: string;
  name: string;
  description: string | null;
  sort_order: number;
  is_active: boolean;
  chapters?: Chapter[];
}

export interface KnowledgeTree {
  subjects: Subject[];
  relations: Relation[];
}

export interface AuditItem {
  id: string;
  actor_id: string | null;
  action: string;
  target_type: string;
  target_id: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  created_at: string;
}

export interface ImportIssue {
  path: string;
  code: string;
  message: string;
}

export interface ImportPreview {
  valid: boolean;
  format: "json" | "yaml" | "csv";
  course_code: string | null;
  course_name: string | null;
  counts: { chapters: number; knowledge_points: number; relations: number };
  issues: ImportIssue[];
}

export interface ImportCommit {
  subject_id: string;
  code: string;
  counts: ImportPreview["counts"];
}

export function canonicalBloomLevels(values: BloomLevel[]): BloomLevel[] {
  return BLOOM_OPTIONS.map((option) => option.value).filter((value) =>
    values.includes(value),
  );
}

export function listTree(includeInactive = false): Promise<KnowledgeTree> {
  return apiClient.request(
    `/kp/tree?include_inactive=${includeInactive ? "true" : "false"}`,
  );
}

export function listAudit(): Promise<{ items: AuditItem[] }> {
  return apiClient.request("/admin/knowledge/audit?limit=50");
}

export function createSubject(payload: {
  code: string;
  name: string;
  description?: string | null;
  sort_order: number;
}): Promise<Subject> {
  return apiClient.request("/admin/knowledge/subjects", {
    method: "POST",
    body: payload,
  });
}

export function updateSubject(
  id: string,
  payload: Partial<Pick<Subject, "code" | "name" | "description" | "sort_order" | "is_active">>,
): Promise<Subject> {
  return apiClient.request(`/admin/knowledge/subjects/${id}`, {
    method: "PATCH",
    body: payload,
  });
}

export function createChapter(payload: {
  subject_id: string;
  code: string;
  name: string;
  description?: string | null;
  sort_order: number;
}): Promise<Chapter> {
  return apiClient.request("/admin/knowledge/chapters", {
    method: "POST",
    body: payload,
  });
}

export function updateChapter(
  id: string,
  payload: Partial<Pick<Chapter, "code" | "name" | "description" | "sort_order" | "is_active">>,
): Promise<Chapter> {
  return apiClient.request(`/admin/knowledge/chapters/${id}`, {
    method: "PATCH",
    body: payload,
  });
}

export function createKnowledgePoint(payload: {
  subject_id: string;
  chapter_id: string;
  code: string;
  name: string;
  description?: string | null;
  reference_difficulty: Difficulty;
  bloom_levels: BloomLevel[];
  sort_order: number;
}): Promise<KnowledgePoint> {
  return apiClient.request("/admin/knowledge/knowledge-points", {
    method: "POST",
    body: payload,
  });
}

export function updateKnowledgePoint(
  id: string,
  payload: Partial<
    Pick<
      KnowledgePoint,
      "code" | "name" | "description" | "reference_difficulty" | "bloom_levels" | "sort_order" | "is_active"
    >
  >,
): Promise<KnowledgePoint> {
  return apiClient.request(`/admin/knowledge/knowledge-points/${id}`, {
    method: "PATCH",
    body: payload,
  });
}

export function createRelation(payload: {
  subject_id: string;
  prerequisite_id: string;
  knowledge_point_id: string;
  strength: string;
}): Promise<Relation> {
  return apiClient.request("/admin/knowledge/relations", {
    method: "POST",
    body: payload,
  });
}

export function updateRelation(id: string, strength: string): Promise<Relation> {
  return apiClient.request(`/admin/knowledge/relations/${id}`, {
    method: "PATCH",
    body: { strength },
  });
}

export function deleteRelation(id: string): Promise<void> {
  return apiClient.request(`/admin/knowledge/relations/${id}`, {
    method: "DELETE",
  });
}

export function previewImport(
  content: BodyInit,
  contentType: string,
): Promise<ImportPreview> {
  return apiClient.request("/admin/knowledge/import?mode=preview", {
    method: "POST",
    rawBody: content,
    headers: { "Content-Type": contentType },
    skipRefresh: true,
  });
}

export function commitImport(
  content: BodyInit,
  contentType: string,
): Promise<ImportCommit> {
  return apiClient.request("/admin/knowledge/import?mode=commit", {
    method: "POST",
    rawBody: content,
    headers: { "Content-Type": contentType },
    skipRefresh: true,
  });
}
