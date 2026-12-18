import { defineStore } from "pinia";

import { ApiError } from "@/api/http";
import * as knowledgeApi from "@/api/knowledge";
import type { KnowledgeTree } from "@/api/knowledge";
import * as knowledgeBaseApi from "@/api/knowledgeBase";
import type {
  DocumentChunk,
  DocumentJob,
  DocumentStatus,
  DocumentUpdatePayload,
  DocumentUploadInput,
  LibraryDocument,
  RetrievalRequest,
  RetrievalResponse,
} from "@/api/knowledgeBase";

let loadSerial = 0;
let pollTimer: ReturnType<typeof setInterval> | null = null;

function messageFrom(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

export function isActiveDocumentStatus(status: DocumentStatus): boolean {
  return status === "pending" || status === "processing";
}

export const useKnowledgeBaseStore = defineStore("knowledgeBase", {
  state: () => ({
    tree: { subjects: [], relations: [] } as KnowledgeTree,
    documents: [] as LibraryDocument[],
    documentsTotal: 0,
    page: 1,
    pageSize: 10,
    filters: {
      title: "",
      subject_id: "",
      chapter_id: "",
      status: "" as DocumentStatus | "",
    },
    initialized: false,
    loading: false,
    mutating: false,
    error: "",
    selectedDocument: null as LibraryDocument | null,
    latestJob: null as DocumentJob | null,
    chunks: [] as DocumentChunk[],
    chunksPage: 1,
    chunksPageSize: 20,
    chunksTotal: 0,
    detailLoading: false,
    chunksLoading: false,
    detailError: "",
    retrievalResult: null as RetrievalResponse | null,
    retrievalLoading: false,
    retrievalError: "",
    polling: false,
  }),
  getters: {
    hasActiveDocuments(state): boolean {
      return state.documents.some((document) =>
        isActiveDocumentStatus(document.status),
      );
    },
    totalPages(state): number {
      return Math.max(1, Math.ceil(state.documentsTotal / state.pageSize));
    },
  },
  actions: {
    async initialize(): Promise<void> {
      await Promise.all([this.loadTree(), this.loadDocuments()]);
      this.initialized = true;
    },
    async loadTree(): Promise<void> {
      try {
        this.tree = await knowledgeApi.listTree(false);
      } catch (error) {
        this.error = messageFrom(error, "课程结构加载失败");
      }
    },
    async loadDocuments(silent = false): Promise<void> {
      const serial = ++loadSerial;
      if (!silent) {
        this.loading = true;
      }
      this.error = "";
      try {
        const response = await knowledgeBaseApi.listDocuments({
          title: this.filters.title,
          subject_id: this.filters.subject_id || undefined,
          chapter_id: this.filters.chapter_id || undefined,
          status: this.filters.status || undefined,
          page: this.page,
          page_size: this.pageSize,
        });
        if (serial !== loadSerial) {
          return;
        }
        this.documents = response.items;
        this.documentsTotal = response.total;
        this.page = response.page;
        this.pageSize = response.page_size;
        this.initialized = true;
      } catch (error) {
        if (serial === loadSerial) {
          this.error = messageFrom(error, "知识库资料加载失败");
        }
      } finally {
        if (serial === loadSerial) {
          this.loading = false;
        }
      }
    },
    async applyFilters(
      patch: Partial<typeof this.filters>,
    ): Promise<void> {
      this.filters = { ...this.filters, ...patch };
      this.page = 1;
      await this.loadDocuments();
    },
    async setPage(page: number): Promise<void> {
      this.page = Math.min(Math.max(1, page), this.totalPages);
      await this.loadDocuments();
    },
    async uploadDocument(
      input: DocumentUploadInput,
    ): Promise<LibraryDocument | null> {
      if (this.mutating) {
        return null;
      }
      this.mutating = true;
      this.error = "";
      try {
        const response = await knowledgeBaseApi.uploadDocument(
          knowledgeBaseApi.buildUploadFormData(input),
        );
        this.initialized = true;
        await this.loadDocuments(true);
        return response.document;
      } catch (error) {
        this.error = messageFrom(error, "资料上传失败，请检查文件后重试");
        return null;
      } finally {
        this.mutating = false;
      }
    },
    async reprocessDocument(id: string): Promise<boolean> {
      if (this.mutating) {
        return false;
      }
      this.mutating = true;
      this.error = "";
      try {
        const response = await knowledgeBaseApi.reprocessDocument(id);
        await this.loadDocuments(true);
        if (this.selectedDocument?.id === id) {
          this.selectedDocument = response.document;
          this.latestJob = response.job;
        }
        return true;
      } catch (error) {
        this.error = messageFrom(error, "资料重新处理失败");
        return false;
      } finally {
        this.mutating = false;
      }
    },
    async updateDocument(
      id: string,
      payload: DocumentUpdatePayload,
    ): Promise<LibraryDocument | null> {
      if (this.mutating) {
        return null;
      }
      this.mutating = true;
      this.error = "";
      try {
        const updated = await knowledgeBaseApi.updateDocument(id, payload);
        await this.loadDocuments(true);
        if (this.selectedDocument?.id === id) {
          this.selectedDocument = updated;
        }
        return updated;
      } catch (error) {
        this.error = messageFrom(error, "资料状态更新失败");
        return null;
      } finally {
        this.mutating = false;
      }
    },
    async openDocument(id: string): Promise<void> {
      this.selectedDocument =
        this.documents.find((document) => document.id === id) ?? null;
      this.latestJob = null;
      this.chunks = [];
      this.chunksPage = 1;
      this.chunksTotal = 0;
      this.detailError = "";
      this.detailLoading = true;
      try {
        const [detail, chunks] = await Promise.all([
          knowledgeBaseApi.getDocument(id),
          knowledgeBaseApi.listChunks(id, 1, this.chunksPageSize),
        ]);
        this.selectedDocument = detail.document;
        this.latestJob = detail.latest_job;
        this.chunks = chunks.items;
        this.chunksPage = chunks.page;
        this.chunksTotal = chunks.total;
      } catch (error) {
        this.detailError = messageFrom(error, "资料详情加载失败");
      } finally {
        this.detailLoading = false;
      }
    },
    async loadChunks(page: number): Promise<void> {
      const documentId = this.selectedDocument?.id;
      if (!documentId || this.chunksLoading) {
        return;
      }
      this.chunksLoading = true;
      this.detailError = "";
      try {
        const response = await knowledgeBaseApi.listChunks(
          documentId,
          page,
          this.chunksPageSize,
        );
        this.chunks = response.items;
        this.chunksPage = response.page;
        this.chunksTotal = response.total;
      } catch (error) {
        this.detailError = messageFrom(error, "资料片段加载失败");
      } finally {
        this.chunksLoading = false;
      }
    },
    closeDocument(): void {
      this.selectedDocument = null;
      this.latestJob = null;
      this.chunks = [];
      this.detailError = "";
    },
    async retrieve(
      payload: RetrievalRequest,
    ): Promise<RetrievalResponse | null> {
      if (this.retrievalLoading) {
        return null;
      }
      this.retrievalLoading = true;
      this.retrievalError = "";
      try {
        const result = await knowledgeBaseApi.retrieveTest(payload);
        this.retrievalResult = result;
        return result;
      } catch (error) {
        this.retrievalError = messageFrom(error, "知识库检索失败");
        return null;
      } finally {
        this.retrievalLoading = false;
      }
    },
    startPolling(intervalMs = 2_000): void {
      if (pollTimer !== null) {
        return;
      }
      this.polling = true;
      pollTimer = setInterval(() => {
        void this.pollOnce();
      }, intervalMs);
    },
    stopPolling(): void {
      if (pollTimer !== null) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
      this.polling = false;
    },
    async pollOnce(): Promise<void> {
      if (!this.hasActiveDocuments) {
        this.stopPolling();
        return;
      }
      await this.loadDocuments(true);
      if (!this.hasActiveDocuments) {
        this.stopPolling();
      }
    },
  },
});
