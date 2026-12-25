import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as feedbackApi from "@/api/feedback";
import type { FeedbackItem, MyFeedbackPage } from "@/api/feedback";
import { ApiError } from "@/api/http";
import QuestionFeedback from "./QuestionFeedback.vue";

vi.mock("@/api/feedback", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/feedback")>();
  return {
    ...original,
    listMyFeedbacks: vi.fn(),
    submitQuestionFeedback: vi.fn(),
  };
});

function page(items: FeedbackItem[] = []): MyFeedbackPage {
  return {
    items,
    total: items.length,
    page: 1,
    size: 20,
    unread_count: items.filter((item) => item.unread).length,
  };
}

function item(overrides: Partial<FeedbackItem> = {}): FeedbackItem {
  return {
    id: "feedback-1",
    question_id: "question-1",
    question_stem_preview: "题干",
    exercise_id: "exercise-1",
    feedback_type: "wrong_answer",
    feedback_type_label: "答案错误",
    description: "答案应为 B",
    status: "pending",
    status_label: "待处理",
    resolution_kind: null,
    resolution_label: null,
    resolution_note: null,
    created_at: "2026-12-25T09:00:00Z",
    resolved_at: null,
    read_at: null,
    unread: false,
    ...overrides,
  };
}

function mountComponent() {
  return mount(QuestionFeedback, {
    props: { exerciseId: "exercise-1", questionId: "question-1" },
  });
}

async function expand(existing: FeedbackItem[] = []) {
  vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page(existing));
  const wrapper = mountComponent();
  await wrapper.find(".question-feedback__toggle").trigger("click");
  await flushPromises();
  return wrapper;
}

describe("题目反馈组件", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page());
  });

  it("默认折叠，展开后才加载已有反馈并展示唯一面板 id", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(
      page([
        item({
          status: "adopted",
          status_label: "已采纳",
          resolution_kind: "question_edit",
          resolution_label: "已修改题目",
          resolution_note: "已修正答案",
        }),
      ]),
    );
    const wrapper = mountComponent();
    expect(feedbackApi.listMyFeedbacks).not.toHaveBeenCalled();
    const toggle = wrapper.find(".question-feedback__toggle");
    expect(toggle.attributes("aria-expanded")).toBe("false");
    expect(
      toggle.attributes("aria-controls")?.startsWith(
        "question-feedback-panel-question-1-",
      ),
    ).toBe(true);

    await toggle.trigger("click");
    await flushPromises();
    expect(toggle.attributes("aria-expanded")).toBe("true");
    expect(feedbackApi.listMyFeedbacks).toHaveBeenCalledWith({
      questionId: "question-1",
      page: 1,
      size: 20,
    });
    expect(wrapper.find(".question-feedback__panel").attributes("id")).toBe(
      toggle.attributes("aria-controls"),
    );
    const text = wrapper.text();
    expect(text).toContain("答案错误");
    expect(text).toContain("已采纳");
    expect(text).toMatch(/处理结果：已修改题目\s*·\s*已修正答案/);
    const wrongAnswerInput = wrapper.find('input[value="wrong_answer"]');
    expect((wrongAnswerInput.element as HTMLInputElement).disabled).toBe(true);
    for (const forbidden of ["余额", "免费", "付费", "元", "cost"]) {
      expect(text).not.toContain(forbidden);
    }
    wrapper.unmount();
  });

  it("加载失败可重试", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks)
      .mockRejectedValueOnce(
        new ApiError(500, "SERVER_ERROR", "反馈记录暂时无法加载"),
      )
      .mockResolvedValueOnce(page());
    const wrapper = mountComponent();
    await wrapper.find(".question-feedback__toggle").trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "反馈记录暂时无法加载",
    );
    await wrapper.find(".question-feedback__load-error button").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("发现题目有问题？");
    wrapper.unmount();
  });

  it("选择类型提交成功并刷新列表，重复提交给出提示", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks)
      .mockResolvedValueOnce(page())
      .mockResolvedValueOnce(
        page([
          item({
            feedback_type: "other",
            feedback_type_label: "其他",
            description: "补充说明",
          }),
        ]),
      );
    vi.mocked(feedbackApi.submitQuestionFeedback).mockResolvedValue({
      id: "feedback-1",
      question_id: "question-1",
      exercise_id: "exercise-1",
      feedback_type: "other",
      feedback_type_label: "其他",
      description: "补充说明",
      status: "pending",
      status_label: "待处理",
      already_submitted: false,
      auto_suspended: false,
      created_at: "2026-12-25T09:00:00Z",
    });
    const wrapper = await expand();

    const textarea = wrapper.find("textarea");
    await wrapper.find('input[value="wrong_answer"]').setValue(true);
    await wrapper.find('input[value="other"]').setValue(true);
    await textarea.setValue("  补充说明  ");
    await wrapper.findAll("button").find((button) => button.text() === "提交反馈")!.trigger("click");
    await flushPromises();

    expect(feedbackApi.submitQuestionFeedback).toHaveBeenCalledWith(
      "question-1",
      {
        exercise_id: "exercise-1",
        feedback_type: "other",
        description: "补充说明",
      },
    );
    expect(wrapper.find('[role="status"].question-feedback__notice').text()).toContain(
      "反馈已提交，等待管理员处理",
    );
    expect(wrapper.text()).toContain("本题已提交的反馈");
    expect((textarea.element as HTMLTextAreaElement).value).toBe("");

    // 自动停用提示与重复提交提示
    vi.mocked(feedbackApi.submitQuestionFeedback).mockResolvedValueOnce({
      id: "feedback-2",
      question_id: "question-1",
      exercise_id: "exercise-1",
      feedback_type: "wrong_answer",
      feedback_type_label: "答案错误",
      description: null,
      status: "pending",
      status_label: "待处理",
      already_submitted: true,
      auto_suspended: false,
      created_at: "2026-12-25T09:00:00Z",
    });
    await wrapper.find('input[value="wrong_answer"]').setValue(true);
    await wrapper.findAll("button").find((button) => button.text() === "提交反馈")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("你已提交过该类型反馈");
  });

  it("校验类型必选、其他类型必填与 500 字上限，失败保留输入", async () => {
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page());
    const wrapper = await expand();
    const submit = () =>
      wrapper.findAll("button").find((button) => button.text() === "提交反馈")!;

    await submit().trigger("click");
    expect(wrapper.find('[role="alert"]').text()).toContain("请选择反馈类型");
    expect(feedbackApi.submitQuestionFeedback).not.toHaveBeenCalled();

    await wrapper.find('input[value="other"]').setValue(true);
    await submit().trigger("click");
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "选择“其他”时必须填写补充说明",
    );
    expect(feedbackApi.submitQuestionFeedback).not.toHaveBeenCalled();

    await wrapper.find("textarea").setValue("字".repeat(501));
    await submit().trigger("click");
    expect(wrapper.find('[role="alert"]').text()).toContain("不能超过 500 字");

    await wrapper.find("textarea").setValue("正常说明");
    vi.mocked(feedbackApi.submitQuestionFeedback).mockRejectedValueOnce(
      new ApiError(409, "FEEDBACK_NOT_AVAILABLE", "该题当前状态不支持提交反馈。"),
    );
    await submit().trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "该题当前状态不支持提交反馈",
    );
    expect((wrapper.find("textarea").element as HTMLTextAreaElement).value).toBe(
      "正常说明",
    );
    expect(
      (wrapper.find('input[value="other"]').element as HTMLInputElement).checked,
    ).toBe(true);
    wrapper.unmount();
  });
});

describe("题目反馈组件多实例与提交状态", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page());
  });

  it("同一页面两个实例使用不同的 radio name 与 DOM id", async () => {
    const first = await expand();
    vi.mocked(feedbackApi.listMyFeedbacks).mockResolvedValue(page());
    const secondWrapper = mount(QuestionFeedback, {
      props: { exerciseId: "exercise-1", questionId: "question-2" },
    });
    await secondWrapper.find(".question-feedback__toggle").trigger("click");
    await flushPromises();

    const nameOne = first
      .find('input[value="wrong_answer"]')
      .attributes("name");
    const nameTwo = secondWrapper
      .find('input[value="wrong_answer"]')
      .attributes("name");
    expect(nameOne).toBeTruthy();
    expect(nameTwo).toBeTruthy();
    expect(nameOne).not.toBe(nameTwo);
    expect(
      first.find(".question-feedback__panel").attributes("id"),
    ).not.toBe(secondWrapper.find(".question-feedback__panel").attributes("id"));
    first.unmount();
    secondWrapper.unmount();
  });

  it("提交过程中禁用类型与说明输入并显示正在提交", async () => {
    let resolveSubmit: ((value: Awaited<ReturnType<typeof feedbackApi.submitQuestionFeedback>>) => void) | undefined;
    vi.mocked(feedbackApi.submitQuestionFeedback).mockReturnValue(
      new Promise((resolve) => {
        resolveSubmit = resolve;
      }),
    );
    const wrapper = await expand();
    await wrapper.find('input[value="wrong_answer"]').setValue(true);
    await wrapper.findAll("button").find((button) => button.text() === "提交反馈")!.trigger("click");

    expect(
      (wrapper.find('input[value="wrong_answer"]').element as HTMLInputElement)
        .disabled,
    ).toBe(true);
    expect(
      (wrapper.find('input[value="ambiguous_stem"]').element as HTMLInputElement)
        .disabled,
    ).toBe(true);
    expect(
      (wrapper.find("textarea").element as HTMLTextAreaElement).disabled,
    ).toBe(true);
    expect(wrapper.text()).toContain("正在提交…");

    resolveSubmit?.({
      id: "feedback-1",
      question_id: "question-1",
      exercise_id: "exercise-1",
      feedback_type: "wrong_answer",
      feedback_type_label: "答案错误",
      description: null,
      status: "pending",
      status_label: "待处理",
      already_submitted: false,
      auto_suspended: false,
      created_at: "2026-12-25T09:00:00Z",
    });
    await flushPromises();
    expect(wrapper.text()).toContain("反馈已提交，等待管理员处理");
    expect(wrapper.text()).not.toContain("复核池");
    wrapper.unmount();
  });
});
