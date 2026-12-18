import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { KnowledgeTree } from "@/api/knowledge";
import type { LibraryDocument } from "@/api/knowledgeBase";
import DocumentTable from "./DocumentTable.vue";

const tree: KnowledgeTree = {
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
          knowledge_points: [],
        },
      ],
    },
  ],
  relations: [],
};

const failedDocument: LibraryDocument = {
  id: "doc-1",
  subject_id: "subject-1",
  chapter_id: "chapter-1",
  title: "失败讲义",
  original_filename: "empty.pdf",
  media_type: "application/pdf",
  file_size: 120,
  status: "failed",
  parser_version: "1",
  embedding_model: null,
  embedding_dimension: null,
  chunk_count: 0,
  quarantined_count: 0,
  processing_error: "PDF 中没有可提取文本",
  created_at: "2026-12-18T08:00:00Z",
  updated_at: "2026-12-18T08:00:00Z",
};

describe("document table", () => {
  it("shows a Chinese failure reason and emits reprocess for a failed document", async () => {
    const wrapper = mount(DocumentTable, {
      props: {
        documents: [failedDocument],
        tree,
        total: 1,
        page: 1,
        pageSize: 10,
        loading: false,
        mutating: false,
      },
    });

    expect(wrapper.text()).toContain("处理失败");
    expect(wrapper.text()).toContain("PDF 中没有可提取文本");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "重新处理")!
      .trigger("click");
    expect(wrapper.emitted("reprocess")?.[0]?.[0]).toEqual(failedDocument);
  });

  it("disables unsafe status actions while a document is processing", () => {
    const wrapper = mount(DocumentTable, {
      props: {
        documents: [{ ...failedDocument, status: "processing", processing_error: null }],
        tree,
        total: 1,
        page: 1,
        pageSize: 10,
        loading: false,
        mutating: false,
      },
    });

    expect(wrapper.text()).toContain("处理中");
    expect(wrapper.findAll("button").some((button) => button.text() === "重新处理")).toBe(
      false,
    );
    const disable = wrapper
      .findAll("button")
      .find((button) => button.text() === "停用");
    expect(disable?.attributes("disabled")).toBeDefined();
  });
});
