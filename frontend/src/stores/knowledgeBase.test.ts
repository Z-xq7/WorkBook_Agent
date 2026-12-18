import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import * as knowledgeApi from "@/api/knowledge";
import * as knowledgeBaseApi from "@/api/knowledgeBase";
import type {
  DocumentJobResponse,
  DocumentListResponse,
  LibraryDocument,
  RetrievalResponse,
} from "@/api/knowledgeBase";
import { useKnowledgeBaseStore } from "./knowledgeBase";

vi.mock("@/api/knowledge", () => ({
  listTree: vi.fn(),
}));

vi.mock("@/api/knowledgeBase", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/knowledgeBase")>();
  return {
    ...original,
    listDocuments: vi.fn(),
    uploadDocument: vi.fn(),
    buildUploadFormData: vi.fn((input) => ({ input })),
    reprocessDocument: vi.fn(),
    getDocument: vi.fn(),
    listChunks: vi.fn(),
    retrieveTest: vi.fn(),
  };
});

const tree = {
  subjects: [
    {
      id: "subject-1",
      code: "python",
      name: "Python 程序设计",
      description: null,
      sort_order: 0,
      is_active: true,
      chapters: [
        {
          id: "chapter-1",
          subject_id: "subject-1",
          code: "loops",
          name: "循环结构",
          description: null,
          sort_order: 0,
          is_active: true,
          knowledge_points: [
            {
              id: "point-1",
              subject_id: "subject-1",
              chapter_id: "chapter-1",
              code: "loops.for",
              name: "for 循环",
              description: null,
              reference_difficulty: "basic" as const,
              bloom_levels: ["understand" as const],
              sort_order: 0,
              is_active: true,
            },
          ],
        },
      ],
    },
  ],
  relations: [],
};

const document: LibraryDocument = {
  id: "doc-1",
  subject_id: "subject-1",
  chapter_id: "chapter-1",
  title: "循环结构讲义",
  original_filename: "loops.txt",
  media_type: "text/plain",
  file_size: 12,
  status: "pending",
  parser_version: "1",
  embedding_model: null,
  embedding_dimension: null,
  chunk_count: 0,
  quarantined_count: 0,
  processing_error: null,
  created_at: "2026-12-18T08:00:00Z",
  updated_at: "2026-12-18T08:00:00Z",
};

function listResponse(status: LibraryDocument["status"]): DocumentListResponse {
  return {
    items: [{ ...document, status }],
    total: 1,
    page: 1,
    page_size: 10,
  };
}

describe("knowledge base store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.useRealTimers();
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(tree);
    vi.mocked(knowledgeBaseApi.listDocuments).mockResolvedValue(listResponse("ready"));
  });

  afterEach(() => {
    useKnowledgeBaseStore().stopPolling();
    vi.useRealTimers();
  });

  it("loads the active course tree and documents together", async () => {
    const store = useKnowledgeBaseStore();

    await store.initialize();

    expect(store.tree).toEqual(tree);
    expect(store.documents).toHaveLength(1);
    expect(store.documentsTotal).toBe(1);
    expect(knowledgeBaseApi.listDocuments).toHaveBeenCalledWith({
      title: "",
      subject_id: undefined,
      chapter_id: undefined,
      status: undefined,
      page: 1,
      page_size: 10,
    });
  });

  it("ignores an older document response after a newer filter request", async () => {
    let resolveOlder: ((value: DocumentListResponse) => void) | undefined;
    const older = new Promise<DocumentListResponse>((resolve) => {
      resolveOlder = resolve;
    });
    vi.mocked(knowledgeBaseApi.listDocuments)
      .mockReturnValueOnce(older)
      .mockResolvedValueOnce(listResponse("ready"));
    const store = useKnowledgeBaseStore();

    const first = store.loadDocuments();
    await store.applyFilters({ title: "循环" });
    resolveOlder?.(listResponse("pending"));
    await first;

    expect(store.documents[0]?.status).toBe("ready");
    expect(knowledgeBaseApi.listDocuments).toHaveBeenCalledTimes(2);
  });

  it("uploads multipart data, refreshes the list, and exposes Chinese API errors", async () => {
    const upload = {
      file: new File(["循环结构"], "loops.txt"),
      title: "循环结构讲义",
      subject_id: "subject-1",
      chapter_id: "chapter-1",
      knowledge_point_ids: ["point-1"],
    };
    const uploaded: DocumentJobResponse = {
      document,
      job: {
        id: "job-1",
        document_id: document.id,
        job_type: "ingest",
        status: "pending",
        attempts: 0,
        error_message: null,
        worker_id: null,
        heartbeat_at: null,
        created_at: "2026-12-18T08:00:00Z",
        started_at: null,
        finished_at: null,
      },
    };
    vi.mocked(knowledgeBaseApi.uploadDocument).mockResolvedValue(uploaded);
    const store = useKnowledgeBaseStore();

    expect(await store.uploadDocument(upload)).toEqual(document);
    expect(store.initialized).toBe(true);
    expect(store.error).toBe("");

    vi.mocked(knowledgeBaseApi.uploadDocument).mockRejectedValue(
      new ApiError(409, "DOCUMENT_DUPLICATE", "该课程中已存在相同资料"),
    );
    expect(await store.uploadDocument(upload)).toBeNull();
    expect(store.error).toBe("该课程中已存在相同资料");
  });

  it("polls only while an active document exists and stops after completion", async () => {
    vi.useFakeTimers();
    vi.mocked(knowledgeBaseApi.listDocuments)
      .mockResolvedValueOnce(listResponse("pending"))
      .mockResolvedValueOnce(listResponse("ready"));
    const store = useKnowledgeBaseStore();
    await store.loadDocuments();

    store.startPolling(1_000);
    expect(store.polling).toBe(true);
    await vi.advanceTimersByTimeAsync(1_000);
    await Promise.resolve();

    expect(knowledgeBaseApi.listDocuments).toHaveBeenCalledTimes(2);
    expect(store.polling).toBe(false);
  });

  it("loads document chunks and stores retrieval evidence", async () => {
    vi.mocked(knowledgeBaseApi.getDocument).mockResolvedValue({
      document: { ...document, status: "ready" },
      latest_job: null,
    });
    vi.mocked(knowledgeBaseApi.listChunks).mockResolvedValue({
      items: [
        {
          id: "chunk-1",
          document_id: document.id,
          subject_id: "subject-1",
          chapter_id: "chapter-1",
          sequence: 1,
          content: "循环结构",
          page_start: null,
          page_end: null,
          metadata: { location: "文档内容" },
          is_quarantined: false,
          quarantine_reason: null,
          knowledge_point_ids: ["point-1"],
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
    });
    const retrieval: RetrievalResponse = {
      subject_id: "subject-1",
      query: "循环",
      chapter_id: null,
      knowledge_point_ids: [],
      top_k: 3,
      min_similarity: 0.3,
      results: [],
    };
    vi.mocked(knowledgeBaseApi.retrieveTest).mockResolvedValue(retrieval);
    const store = useKnowledgeBaseStore();

    await store.openDocument("doc-1");
    await store.retrieve({
      subject_id: "subject-1",
      query: "循环",
      top_k: 3,
      min_similarity: 0.3,
    });

    expect(store.chunks[0]?.content).toBe("循环结构");
    expect(store.retrievalResult).toEqual(retrieval);
  });
});
