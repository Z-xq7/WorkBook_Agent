import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as feedbackApi from "@/api/feedback";
import type { AdminQuestionFeedbacks } from "@/api/feedback";
import * as knowledgeApi from "@/api/knowledge";
import * as reviewApi from "@/api/review";
import ReviewView from "./ReviewView.vue";
import { reviewQuestion } from "@/components/review/reviewFixture";

const routeState = vi.hoisted(() => ({ query: {} as Record<string, string> }));

vi.mock("vue-router", () => ({
  useRoute: () => ({ query: routeState.query }),
}));

vi.mock("@/api/knowledge", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/knowledge")>();
  return { ...original, listTree: vi.fn() };
});

vi.mock("@/api/review", () => ({
  listReviewQueue: vi.fn(),
  resolveQuestion: vi.fn(),
  suspendQuestion: vi.fn(),
  batchResolveReview: vi.fn(),
}));

vi.mock("@/api/feedback", () => ({
  listQuestionFeedbacks: vi.fn(),
  resolveQuestionFeedback: vi.fn(),
}));

const activeQuestion = {
  ...reviewQuestion,
  status: "active" as const,
  visibility: "public" as const,
  feedback_count: 1,
};

const feedbacks: AdminQuestionFeedbacks = {
  question_id: "question-1",
  items: [
    {
      id: "feedback-1",
      feedback_type: "wrong_answer",
      feedback_type_label: "答案错误",
      description: "答案应为 B",
      status: "pending",
      status_label: "待处理",
      resolution_kind: null,
      resolution_label: null,
      resolution_note: null,
      student: { id: "student-1", login: "student@example.com" },
      resolved_by_login: null,
      created_at: "2026-12-25T09:00:00Z",
      resolved_at: null,
      read_at: null,
    },
  ],
  summary: { pending: 1, adopted: 0, rejected: 0, by_type: [] },
};

describe("题目审核页反馈处理联动", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    routeState.query = {};
    vi.mocked(knowledgeApi.listTree).mockResolvedValue({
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
                  code: "loops.break",
                  name: "break 语句",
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
                  code: "loops.continue",
                  name: "continue 语句",
                  description: null,
                  reference_difficulty: "basic",
                  bloom_levels: ["understand", "apply"],
                  sort_order: 1,
                  is_active: true,
                },
              ],
            },
          ],
        },
      ],
      relations: [],
    });
    vi.mocked(reviewApi.listReviewQueue).mockImplementation(async (filters) => {
      if (filters.queue === "revision") {
        return {
          items: [activeQuestion],
          total: 1,
          page: 1,
          size: 20,
          counts: { pending: 0, revision: 1 },
        };
      }
      return {
        items: [],
        total: 0,
        page: 1,
        size: 20,
        counts: { pending: 0, revision: 1 },
      };
    });
    vi.mocked(feedbackApi.listQuestionFeedbacks).mockResolvedValue(feedbacks);
  });

  it("从反馈卡片采纳并改题时复用编辑弹窗并调用反馈处理接口", async () => {
    vi.mocked(feedbackApi.resolveQuestionFeedback).mockResolvedValue({
      id: "feedback-1",
      question_id: "question-1",
      status: "adopted",
      status_label: "已采纳",
      resolution_kind: "question_edit",
      resolution_label: "已修改题目",
      resolution_note: "已按反馈修正",
      resolved_at: "2026-12-25T10:00:00Z",
      question_version: 2,
      question_status: "active",
      question_visibility: "public",
      pending_count: 0,
    });
    const wrapper = mount(ReviewView, {
      global: {
        stubs: { RouterLink: { template: "<a><slot /></a>" } },
      },
    });
    await flushPromises();

    await wrapper
      .findAll('[role="tab"]')
      .find((tab) => tab.text().includes("复核池"))!
      .trigger("click");
    await flushPromises();
    await wrapper.find(".review-table tbody tr").trigger("click");
    await flushPromises();

    const note = wrapper.find(
      'input[aria-label="反馈处理说明 答案错误"]',
    );
    expect(note.exists()).toBe(true);
    await note.setValue(" 已按反馈修正 ");
    await wrapper.find('[data-feedback-action="adopt-edit"]').trigger("click");
    await flushPromises();

    const dialog = wrapper.find(".review-edit-dialog");
    expect(dialog.text()).toContain("按反馈修改题目");
    expect(dialog.text()).toContain("保存修改并采纳");
    await dialog.trigger("submit");
    await flushPromises();

    expect(feedbackApi.resolveQuestionFeedback).toHaveBeenCalledWith(
      "feedback-1",
      expect.objectContaining({
        action: "adopt_edit",
        version: 1,
        note: "已按反馈修正",
      }),
    );
    const payload = vi.mocked(feedbackApi.resolveQuestionFeedback).mock.calls[0]?.[1];
    expect(payload && "patch" in payload && payload.patch.stem).toBe(
      "break 语句的作用是什么？",
    );
    wrapper.unmount();
  });

  it("从反馈卡片采纳并改知识体系时打开考点弹窗并提交考点补丁", async () => {
    vi.mocked(feedbackApi.resolveQuestionFeedback).mockResolvedValue({
      id: "feedback-1",
      question_id: "question-1",
      status: "adopted",
      status_label: "已采纳",
      resolution_kind: "knowledge_edit",
      resolution_label: "已调整考点",
      resolution_note: null,
      resolved_at: "2026-12-25T10:00:00Z",
      question_version: 2,
      question_status: "active",
      question_visibility: "public",
      pending_count: 0,
    });
    const wrapper = mount(ReviewView, {
      global: {
        stubs: { RouterLink: { template: "<a><slot /></a>" } },
      },
    });
    await flushPromises();
    await wrapper
      .findAll('[role="tab"]')
      .find((tab) => tab.text().includes("复核池"))!
      .trigger("click");
    await flushPromises();
    await wrapper.find(".review-table tbody tr").trigger("click");
    await flushPromises();

    await wrapper
      .find('[data-feedback-action="adopt-knowledge"]')
      .trigger("click");
    await flushPromises();
    const dialog = wrapper.find(".knowledge-edit-dialog");
    expect(dialog.exists()).toBe(true);
    await dialog
      .find('select[name="primary-knowledge-point"]')
      .setValue("point-2");
    await dialog.find('input[name="knowledge-point-point-2"]').setValue(true);
    await dialog.trigger("submit");
    await flushPromises();

    expect(feedbackApi.resolveQuestionFeedback).toHaveBeenCalledWith(
      "feedback-1",
      expect.objectContaining({
        action: "adopt_knowledge",
        version: 1,
        knowledge_patch: {
          primary_knowledge_point_id: "point-2",
          knowledge_point_ids: ["point-1", "point-2"],
        },
      }),
    );
    wrapper.unmount();
  });
});

describe("题目审核页深链定位", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    routeState.query = {};
    vi.mocked(knowledgeApi.listTree).mockResolvedValue({
      subjects: [],
      relations: [],
    } as never);
    vi.mocked(feedbackApi.listQuestionFeedbacks).mockResolvedValue(feedbacks);
  });

  it("按 question_id 直达指定题目并显示定位条，可返回队列", async () => {
    const targetId = "22222222-2222-4222-8222-222222222222";
    const targetQuestion = { ...activeQuestion, id: targetId };
    routeState.query = { question_id: targetId };
    vi.mocked(reviewApi.listReviewQueue).mockImplementation(async (filters) => {
      if (filters.question_id) {
        return {
          items: [targetQuestion],
          total: 1,
          page: 1,
          size: 20,
          counts: { pending: 2, revision: 1 },
        };
      }
      return {
        items: [reviewQuestion],
        total: 1,
        page: 1,
        size: 20,
        counts: { pending: 2, revision: 1 },
      };
    });
    const wrapper = mount(ReviewView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();

    expect(reviewApi.listReviewQueue).toHaveBeenCalledWith(
      expect.objectContaining({ question_id: targetId }),
    );
    const pinned = wrapper.get(".review-pinned");
    expect(pinned.text()).toContain("正在查看指定题目");
    expect(wrapper.get(".review-detail").text()).toContain(targetQuestion.stem);
    expect(wrapper.find(".review-batch-bar").exists()).toBe(false);
    expect(
      wrapper.get(".review-queue-card .workspace-section-heading h2").text(),
    ).toBe("指定题目");

    await pinned.get("button").trigger("click");
    await flushPromises();
    const lastArgs = vi.mocked(reviewApi.listReviewQueue).mock.calls.at(-1)?.[0];
    expect(lastArgs?.question_id).toBeUndefined();
    expect(wrapper.find(".review-pinned").exists()).toBe(false);
    expect(
      wrapper.get(".review-queue-card .workspace-section-heading h2").text(),
    ).toBe("待公共化题目");
    wrapper.unmount();
  });

  it("未找到指定题目时提示错误且不显示定位条", async () => {
    routeState.query = { question_id: "11111111-1111-1111-1111-111111111111" };
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      size: 20,
      counts: { pending: 2, revision: 1 },
    });
    const wrapper = mount(ReviewView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();

    expect(wrapper.get('[role="alert"]').text()).toContain(
      "未找到该题目或题目已删除",
    );
    expect(wrapper.find(".review-pinned").exists()).toBe(false);
    wrapper.unmount();
  });

  it("queue=revision 直接进入复核池", async () => {
    routeState.query = { queue: "revision" };
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue({
      items: [activeQuestion],
      total: 1,
      page: 1,
      size: 20,
      counts: { pending: 2, revision: 1 },
    });
    const wrapper = mount(ReviewView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();

    expect(reviewApi.listReviewQueue).toHaveBeenCalledWith(
      expect.objectContaining({ queue: "revision" }),
    );
    const tabs = wrapper.findAll('[role="tab"]');
    expect(tabs[1]!.attributes("aria-selected")).toBe("true");
    expect(wrapper.find(".review-pinned").exists()).toBe(false);
    wrapper.unmount();
  });

  it("非法 question_id 忽略并按普通队列加载", async () => {
    routeState.query = { question_id: "not-a-uuid" };
    vi.mocked(reviewApi.listReviewQueue).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      size: 20,
      counts: { pending: 0, revision: 0 },
    });
    const wrapper = mount(ReviewView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();

    const firstArg = vi.mocked(reviewApi.listReviewQueue).mock.calls[0]?.[0];
    expect(firstArg?.question_id).toBeUndefined();
    expect(firstArg?.queue).toBe("pending");
    wrapper.unmount();
  });
});
