import { apiClient, type DownloadResult } from "./http";

export type ExportFormat = "docx" | "pdf" | "markdown";
export type ExportKind = "question" | "answer" | "wrong";
export type ExportSource = "preset_paper" | "exercise" | "wrong_questions";
export type ExportStatus =
  | "pending"
  | "running"
  | "succeeded"
  | "failed"
  | "partially_succeeded"
  | "cancelled";

export interface WorkbookExportFile {
  kind: ExportKind;
  format: ExportFormat;
  size_bytes: number;
  created_at: string;
}

export interface WorkbookExportItem {
  id: string;
  task_id: string;
  source: ExportSource;
  source_id: string | null;
  title: string;
  subject_name: string;
  item_count: number;
  replaced_count: number;
  formats: ExportFormat[];
  status: ExportStatus;
  progress: { done: number; total: number };
  error_code: string | null;
  error_message: string | null;
  files: WorkbookExportFile[];
  created_at: string;
  finished_at: string | null;
}

export interface WorkbookExportPage {
  items: WorkbookExportItem[];
  total: number;
  page: number;
  size: number;
}

export interface WorkbookExportCreated {
  workbook_id: string;
  task_id: string;
}

export async function createWorkbookExport(
  source: ExportSource,
  sourceId: string,
  formats: ExportFormat[],
  idempotencyKey: string,
): Promise<WorkbookExportCreated> {
  return apiClient.request<WorkbookExportCreated>("/workbooks", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: { source, source_id: sourceId, formats },
  });
}

export async function exportPresetPaper(
  paperId: string,
  formats: ExportFormat[],
  idempotencyKey: string,
): Promise<WorkbookExportCreated> {
  return apiClient.request<WorkbookExportCreated>(
    `/preset-papers/${encodeURIComponent(paperId)}/export`,
    {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: { formats },
    },
  );
}

export async function createWrongQuestionsExport(
  wrongIds: string[],
  formats: ExportFormat[],
  idempotencyKey: string,
): Promise<WorkbookExportCreated> {
  return apiClient.request<WorkbookExportCreated>("/wrong-questions/export", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: { wrong_ids: wrongIds, formats },
  });
}

export async function listWorkbookExports(
  page = 1,
  size = 20,
): Promise<WorkbookExportPage> {
  const query = new URLSearchParams({ page: String(page), size: String(size) });
  return apiClient.request<WorkbookExportPage>(`/workbooks?${query.toString()}`);
}

export async function getWorkbookExport(
  workbookId: string,
): Promise<WorkbookExportItem> {
  return apiClient.request<WorkbookExportItem>(
    `/workbooks/${encodeURIComponent(workbookId)}`,
  );
}

export async function retryWorkbookExport(
  workbookId: string,
): Promise<WorkbookExportCreated> {
  return apiClient.request<WorkbookExportCreated>(
    `/workbooks/${encodeURIComponent(workbookId)}/retry`,
    { method: "POST" },
  );
}

export async function downloadWorkbookExportFile(
  workbookId: string,
  kind: ExportKind,
  format: ExportFormat,
  signal?: AbortSignal,
): Promise<DownloadResult> {
  const query = new URLSearchParams({ kind, format });
  return apiClient.download(
    `/workbooks/${encodeURIComponent(workbookId)}/download?${query.toString()}`,
    signal,
  );
}
