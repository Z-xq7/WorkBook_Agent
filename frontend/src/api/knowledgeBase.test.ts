import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "./http";
import {
  buildUploadFormData,
  listDocuments,
  retrieveTest,
  uploadDocument,
} from "./knowledgeBase";

vi.mock("./http", () => ({
  apiClient: {
    request: vi.fn(),
  },
}));

describe("knowledge base api", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("builds multipart data without setting a boundary header", async () => {
    const file = new File(["循环结构"], "loops.txt", { type: "text/plain" });
    const form = buildUploadFormData({
      file,
      title: "循环结构讲义",
      subject_id: "subject-1",
      chapter_id: "chapter-1",
      knowledge_point_ids: ["point-1", "point-2"],
    });
    vi.mocked(apiClient.request).mockResolvedValue({
      document: { id: "doc-1" },
      job: { id: "job-1" },
    });

    await uploadDocument(form);

    expect(form.get("title")).toBe("循环结构讲义");
    expect(form.get("subject_id")).toBe("subject-1");
    expect(form.get("chapter_id")).toBe("chapter-1");
    expect(form.getAll("knowledge_point_ids")).toEqual(["point-1", "point-2"]);
    expect(form.get("file")).toBeInstanceOf(File);
    expect(apiClient.request).toHaveBeenCalledWith(
      "/admin/knowledge-base/documents",
      {
        method: "POST",
        rawBody: form,
      },
    );
  });

  it("serializes document filters and omits empty fields", async () => {
    vi.mocked(apiClient.request).mockResolvedValue({
      items: [],
      total: 0,
      page: 2,
      page_size: 10,
    });

    await listDocuments({
      title: "循环",
      subject_id: "subject-1",
      status: "failed",
      page: 2,
      page_size: 10,
    });

    expect(apiClient.request).toHaveBeenCalledWith(
      "/admin/knowledge-base/documents?title=%E5%BE%AA%E7%8E%AF&subject_id=subject-1&status=failed&page=2&page_size=10",
    );
  });

  it("posts retrieval filters as JSON", async () => {
    const payload = {
      subject_id: "subject-1",
      query: "循环结构",
      chapter_id: "chapter-1",
      knowledge_point_ids: ["point-1"],
      top_k: 3,
      min_similarity: 0.3,
    };
    vi.mocked(apiClient.request).mockResolvedValue({
      ...payload,
      results: [],
    });

    await retrieveTest(payload);

    expect(apiClient.request).toHaveBeenCalledWith(
      "/admin/knowledge-base/retrieve-test",
      {
        method: "POST",
        body: payload,
      },
    );
  });
});
