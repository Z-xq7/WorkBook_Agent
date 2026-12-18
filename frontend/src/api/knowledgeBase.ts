import { apiClient } from "./http";

export type DocumentStatus =
  | "pending"
  | "processing"
  | "ready"
  | "failed"
  | "disabled";

export type KnowledgeMediaType =
  | "application/pdf"
  | "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
  | "text/markdown"
  | "text/plain";

export interface LibraryDocument {
  id: string;
  subject_id: string;
  chapter_id: string | null;
  title: string;
  original_filename: string;
  media_type: KnowledgeMediaType;
  file_size: number;
  status: DocumentStatus;
  parser_version: string;
  embedding_model: string | null;
  embedding_dimension: number | null;
  chunk_count: number;
  quarantined_count: number;
  processing_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentJob {
  id: string;
  document_id: string;
  job_type: string;
  status: "pending" | "running" | "succeeded" | "failed";
  attempts: number;
  error_message: string | null;
  worker_id: string | null;
  heartbeat_at: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface DocumentJobResponse {
  document: LibraryDocument;
  job: DocumentJob;
}

export interface DocumentDetailResponse {
  document: LibraryDocument;
  latest_job: DocumentJob | null;
}

export interface DocumentListResponse {
  items: LibraryDocument[];
  total: number;
  page: number;
  page_size: number;
}

export interface DocumentChunk {
  id: string;
  document_id: string;
  subject_id: string;
  chapter_id: string | null;
  sequence: number;
  content: string;
  page_start: number | null;
  page_end: number | null;
  metadata: Record<string, unknown>;
  is_quarantined: boolean;
  quarantine_reason: string | null;
  knowledge_point_ids: string[];
}

export interface ChunkListResponse {
  items: DocumentChunk[];
  total: number;
  page: number;
  page_size: number;
}

export interface DocumentFilters {
  title?: string;
  subject_id?: string;
  chapter_id?: string;
  status?: DocumentStatus;
  page?: number;
  page_size?: number;
}

export interface DocumentUploadInput {
  file: File;
  title: string;
  subject_id: string;
  chapter_id: string | null;
  knowledge_point_ids: string[];
}

export interface DocumentUpdatePayload {
  title?: string;
  subject_id?: string;
  chapter_id?: string | null;
  knowledge_point_ids?: string[];
  is_active?: boolean;
}

export interface RetrievalRequest {
  subject_id: string;
  query: string;
  chapter_id?: string | null;
  knowledge_point_ids?: string[];
  top_k?: number;
  min_similarity?: number;
}

export interface RetrievalResult {
  chunk_id: string;
  document_id: string;
  document_title: string;
  page: number | null;
  page_end: number | null;
  snippet: string;
  similarity: number;
  knowledge_point_ids: string[];
  metadata: Record<string, unknown>;
}

export interface RetrievalResponse {
  subject_id: string;
  query: string;
  chapter_id: string | null;
  knowledge_point_ids: string[];
  top_k: number;
  min_similarity: number;
  results: RetrievalResult[];
}

export function buildUploadFormData(input: DocumentUploadInput): FormData {
  const form = new FormData();
  form.append("file", input.file);
  form.append("title", input.title.trim());
  form.append("subject_id", input.subject_id);
  if (input.chapter_id) {
    form.append("chapter_id", input.chapter_id);
  }
  for (const pointId of input.knowledge_point_ids) {
    form.append("knowledge_point_ids", pointId);
  }
  return form;
}

export function uploadDocument(form: FormData): Promise<DocumentJobResponse> {
  return apiClient.request("/admin/knowledge-base/documents", {
    method: "POST",
    rawBody: form,
  });
}

export function listDocuments(
  filters: DocumentFilters = {},
): Promise<DocumentListResponse> {
  const params = new URLSearchParams();
  const title = filters.title?.trim();
  if (title) {
    params.set("title", title);
  }
  if (filters.subject_id) {
    params.set("subject_id", filters.subject_id);
  }
  if (filters.chapter_id) {
    params.set("chapter_id", filters.chapter_id);
  }
  if (filters.status) {
    params.set("status", filters.status);
  }
  if (filters.page !== undefined) {
    params.set("page", String(filters.page));
  }
  if (filters.page_size !== undefined) {
    params.set("page_size", String(filters.page_size));
  }
  const query = params.toString();
  return apiClient.request(
    `/admin/knowledge-base/documents${query ? `?${query}` : ""}`,
  );
}

export function getDocument(id: string): Promise<DocumentDetailResponse> {
  return apiClient.request(`/admin/knowledge-base/documents/${id}`);
}

export function reprocessDocument(id: string): Promise<DocumentJobResponse> {
  return apiClient.request(`/admin/knowledge-base/documents/${id}/reprocess`, {
    method: "POST",
  });
}

export function updateDocument(
  id: string,
  payload: DocumentUpdatePayload,
): Promise<LibraryDocument> {
  return apiClient.request(`/admin/knowledge-base/documents/${id}`, {
    method: "PATCH",
    body: payload,
  });
}

export function listChunks(
  id: string,
  page = 1,
  pageSize = 20,
): Promise<ChunkListResponse> {
  return apiClient.request(
    `/admin/knowledge-base/documents/${id}/chunks?page=${page}&page_size=${pageSize}`,
  );
}

export function retrieveTest(
  payload: RetrievalRequest,
): Promise<RetrievalResponse> {
  return apiClient.request("/admin/knowledge-base/retrieve-test", {
    method: "POST",
    body: payload,
  });
}
