import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import type { KnowledgeTree } from "@/api/knowledge";
import type { LibraryDocument } from "@/api/knowledgeBase";
import DocumentUploadDialog from "./DocumentUploadDialog.vue";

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
          knowledge_points: [
            {
              id: "point-1",
              subject_id: "subject-1",
              chapter_id: "chapter-1",
              code: "loops.for",
              name: "for 循环",
              description: null,
              reference_difficulty: "basic",
              bloom_levels: ["understand"],
              sort_order: 0,
              is_active: true,
            },
            {
              id: "point-2",
              subject_id: "subject-1",
              chapter_id: "chapter-1",
              code: "loops.while",
              name: "while 循环",
              description: null,
              reference_difficulty: "basic",
              bloom_levels: ["understand"],
              sort_order: 1,
              is_active: true,
            },
          ],
        },
      ],
    },
  ],
  relations: [],
};

const uploaded: LibraryDocument = {
  id: "doc-1",
  subject_id: "subject-1",
  chapter_id: "chapter-1",
  title: "loops",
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

function chooseFile(wrapper: ReturnType<typeof mount>, file: File): Promise<void> {
  const input = wrapper.get<HTMLInputElement>('input[name="file"]');
  Object.defineProperty(input.element, "files", {
    value: [file],
    configurable: true,
  });
  return input.trigger("change");
}

describe("document upload dialog", () => {
  it("shows field-specific validation and does not call upload for an incomplete form", async () => {
    const uploadApi = vi.fn();
    const wrapper = mount(DocumentUploadDialog, {
      props: { open: true, tree, uploadApi },
    });

    await wrapper.get("form").trigger("submit");

    expect(uploadApi).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("请选择资料文件");
    expect(wrapper.text()).toContain("请输入资料标题");
    expect(wrapper.text()).toContain("请选择所属课程");
  });

  it("rejects files over 20 MiB before sending a request", async () => {
    const uploadApi = vi.fn();
    const wrapper = mount(DocumentUploadDialog, {
      props: { open: true, tree, uploadApi },
    });
    const file = new File(["x"], "large.txt", { type: "text/plain" });
    Object.defineProperty(file, "size", { value: 20 * 1024 * 1024 + 1 });

    await chooseFile(wrapper, file);
    await wrapper.get("form").trigger("submit");

    expect(uploadApi).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("资料文件不能超过 20 MiB");
  });

  it("submits selected course, chapter, points, and file only once", async () => {
    let resolveUpload: ((value: LibraryDocument) => void) | undefined;
    const uploadApi = vi.fn(
      () =>
        new Promise<LibraryDocument>((resolve) => {
          resolveUpload = resolve;
        }),
    );
    const wrapper = mount(DocumentUploadDialog, {
      props: { open: true, tree, uploadApi },
    });
    const file = new File(["循环结构"], "loops.txt", { type: "text/plain" });
    await chooseFile(wrapper, file);
    await wrapper.get<HTMLInputElement>('input[name="title"]').setValue("循环结构讲义");
    await wrapper.get<HTMLSelectElement>('select[name="subject_id"]').setValue("subject-1");
    await wrapper.get<HTMLSelectElement>('select[name="chapter_id"]').setValue("chapter-1");
    await wrapper.get<HTMLInputElement>('input[name="knowledge_point_ids"][value="point-1"]').setValue(true);
    await wrapper.get<HTMLInputElement>('input[name="knowledge_point_ids"][value="point-2"]').setValue(true);

    await wrapper.get("form").trigger("submit");
    await wrapper.get("form").trigger("submit");
    expect(uploadApi).toHaveBeenCalledTimes(1);
    expect(uploadApi).toHaveBeenCalledWith({
      file,
      title: "循环结构讲义",
      subject_id: "subject-1",
      chapter_id: "chapter-1",
      knowledge_point_ids: ["point-1", "point-2"],
    });

    resolveUpload?.(uploaded);
    await flushPromises();
    expect(wrapper.emitted("uploaded")?.[0]?.[0]).toEqual(uploaded);
  });
});
