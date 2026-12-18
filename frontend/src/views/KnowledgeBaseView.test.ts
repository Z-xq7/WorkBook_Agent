import { flushPromises, shallowMount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as knowledgeApi from "@/api/knowledge";
import * as knowledgeBaseApi from "@/api/knowledgeBase";
import { useKnowledgeBaseStore } from "@/stores/knowledgeBase";
import KnowledgeBaseView from "./KnowledgeBaseView.vue";

vi.mock("@/api/knowledge", () => ({
  listTree: vi.fn(),
}));

vi.mock("@/api/knowledgeBase", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/knowledgeBase")>();
  return {
    ...original,
    listDocuments: vi.fn(),
  };
});

describe("knowledge base view lifecycle", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.resetAllMocks();
    vi.mocked(knowledgeApi.listTree).mockResolvedValue({
      subjects: [],
      relations: [],
    });
    vi.mocked(knowledgeBaseApi.listDocuments).mockResolvedValue({
      items: [
        {
          id: "doc-1",
          subject_id: "subject-1",
          chapter_id: null,
          title: "处理中资料",
          original_filename: "pending.txt",
          media_type: "text/plain",
          file_size: 10,
          status: "pending",
          parser_version: "1",
          embedding_model: null,
          embedding_dimension: null,
          chunk_count: 0,
          quarantined_count: 0,
          processing_error: null,
          created_at: "2026-12-18T08:00:00Z",
          updated_at: "2026-12-18T08:00:00Z",
        },
      ],
      total: 1,
      page: 1,
      page_size: 10,
    });
  });

  it("starts polling for active documents and stops immediately on unmount", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const wrapper = shallowMount(KnowledgeBaseView, {
      global: { plugins: [pinia] },
    });
    await flushPromises();

    const store = useKnowledgeBaseStore();
    expect(store.hasActiveDocuments).toBe(true);
    expect(store.polling).toBe(true);

    wrapper.unmount();
    expect(store.polling).toBe(false);
    vi.useRealTimers();
  });
});
