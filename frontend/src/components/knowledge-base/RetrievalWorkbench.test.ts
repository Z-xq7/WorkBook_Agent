import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import type { KnowledgeTree } from "@/api/knowledge";
import type { RetrievalResponse } from "@/api/knowledgeBase";
import RetrievalWorkbench from "./RetrievalWorkbench.vue";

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
          ],
        },
      ],
    },
  ],
  relations: [],
};

const response: RetrievalResponse = {
  subject_id: "subject-1",
  query: "可变参数如何工作",
  chapter_id: "chapter-1",
  knowledge_point_ids: ["point-1"],
  top_k: 3,
  min_similarity: 0.3,
  results: [
    {
      chunk_id: "chunk-1",
      document_id: "doc-1",
      document_title: "函数与作用域讲义",
      page: 4,
      page_end: 4,
      snippet: "可变参数会收集多余的位置参数。",
      similarity: 0.82,
      knowledge_point_ids: ["point-1"],
      metadata: { location: "第 4 页" },
    },
  ],
};

describe("retrieval workbench", () => {
  it("requires a course and query before calling the API", async () => {
    const retrieveApi = vi.fn();
    const wrapper = mount(RetrievalWorkbench, {
      props: { tree, retrieveApi },
    });

    await wrapper.get("form").trigger("submit");

    expect(retrieveApi).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("请选择课程");
    expect(wrapper.text()).toContain("请输入检索问题");
  });

  it("submits filters once and renders evidence with page and score", async () => {
    let resolveRetrieval: ((value: RetrievalResponse) => void) | undefined;
    const retrieveApi = vi.fn(
      () =>
        new Promise<RetrievalResponse>((resolve) => {
          resolveRetrieval = resolve;
        }),
    );
    const wrapper = mount(RetrievalWorkbench, {
      props: { tree, retrieveApi },
    });
    await wrapper.get<HTMLTextAreaElement>('textarea[name="query"]').setValue("可变参数如何工作");
    await wrapper.get<HTMLSelectElement>('select[name="subject_id"]').setValue("subject-1");
    await wrapper.get<HTMLSelectElement>('select[name="chapter_id"]').setValue("chapter-1");
    await wrapper.get<HTMLSelectElement>('select[name="knowledge_point_id"]').setValue("point-1");
    await wrapper.get<HTMLInputElement>('input[name="top_k"]').setValue("5");
    await wrapper.get<HTMLInputElement>('input[name="min_similarity"]').setValue("0.5");

    await wrapper.get("form").trigger("submit");
    await wrapper.get("form").trigger("submit");
    expect(retrieveApi).toHaveBeenCalledTimes(1);
    expect(retrieveApi).toHaveBeenCalledWith({
      subject_id: "subject-1",
      query: "可变参数如何工作",
      chapter_id: "chapter-1",
      knowledge_point_ids: ["point-1"],
      top_k: 5,
      min_similarity: 0.5,
    });

    resolveRetrieval?.(response);
    await flushPromises();
    expect(wrapper.text()).toContain("函数与作用域讲义");
    expect(wrapper.text()).toContain("第 4 页");
    expect(wrapper.text()).toContain("0.82");
    expect(wrapper.text()).toContain("可变参数会收集多余的位置参数");

    await wrapper.get<HTMLSelectElement>('select[name="chapter_id"]').setValue("");
    await flushPromises();
    expect(wrapper.find(".retrieval-card").exists()).toBe(false);
  });

  it("explains applied conditions when retrieval has no hits", async () => {
    const retrieveApi = vi.fn().mockResolvedValue({
      ...response,
      knowledge_point_ids: [],
      results: [],
      chapter_id: null,
    } satisfies RetrievalResponse);
    const wrapper = mount(RetrievalWorkbench, {
      props: { tree, retrieveApi },
    });
    await wrapper.get<HTMLTextAreaElement>('textarea[name="query"]').setValue("不存在的概念");
    await wrapper.get<HTMLSelectElement>('select[name="subject_id"]').setValue("subject-1");

    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(wrapper.text()).toContain("没有找到符合条件的资料片段");
    expect(wrapper.text()).toContain("Python 程序设计");
    expect(wrapper.text()).toContain("全部章节");
  });
});
