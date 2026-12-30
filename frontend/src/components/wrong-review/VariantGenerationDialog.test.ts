import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import type { WrongQuestion } from "@/api/wrongReview";
import VariantGenerationDialog from "./VariantGenerationDialog.vue";

vi.mock("@/api/wrongReview", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/wrongReview")>();
  return {
    ...original,
    createVariants: vi.fn(),
  };
});

import { createVariants } from "@/api/wrongReview";

const wrong: WrongQuestion = {
  id: "wrong-1",
  question_id: "question-1",
  exercise_id: "exercise-1",
  type: "single_choice",
  stem: "break 语句会做什么？",
  options: [
    { key: "A", text: "结束循环" },
    { key: "B", text: "跳过本次循环" },
    { key: "C", text: "定义函数" },
    { key: "D", text: "创建列表" },
  ],
  correct_answer: { correct_keys: ["A"] },
  analysis: "break 立即结束当前循环。",
  last_submitted_answer: {
    keys: ["B"],
    judge_value: null,
    blanks: [],
    text: null,
  },
  attribution: null,
  knowledge_point_codes: ["loops.break"],
  wrong_count: 1,
  error_cause: "concept",
  interval_round: 0,
  consecutive_correct: 0,
  status: "active",
  is_favorite: false,
  question_available: true,
  last_wrong_at: "2026-12-15T08:00:00+00:00",
};

const created = {
  task_id: "task-1",
  exercise_id: "exercise-1",
  status: "pending" as const,
  queued: false,
  queue_position: null,
};

describe("变式生成弹窗", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("已保存错因自动带入并按未手动数量跟随策略默认值", async () => {
    const wrapper = mount(VariantGenerationDialog, {
      props: { wrong },
    });

    expect(wrapper.get<HTMLSelectElement>('[aria-label="变式错因"]').element.value).toBe(
      "concept",
    );
    expect(wrapper.get<HTMLSelectElement>('[aria-label="变式数量"]').element.value).toBe(
      "3",
    );
    expect(wrapper.text()).toContain("更换情境与表述");

    await wrapper.get('[aria-label="变式错因"]').setValue("method");
    expect(wrapper.get<HTMLSelectElement>('[aria-label="变式数量"]').element.value).toBe(
      "2",
    );
    expect(wrapper.text()).toContain("拆解为引导性子题");

    await wrapper.get('[aria-label="变式数量"]').setValue("3");
    await wrapper.get('[aria-label="变式错因"]').setValue("calculation");
    expect(wrapper.get<HTMLSelectElement>('[aria-label="变式数量"]').element.value).toBe(
      "3",
    );
  });

  it("没有错因时要求主动选择，提交中禁用重复点击", async () => {
    vi.mocked(createVariants).mockResolvedValue(created);
    const wrapper = mount(VariantGenerationDialog, {
      props: { wrong: { ...wrong, error_cause: null } },
    });

    const submit = wrapper.get<HTMLButtonElement>('button[type="submit"]');
    expect(submit.element.disabled).toBe(true);
    expect(wrapper.text()).toContain("请选择错因后再生成");

    await wrapper.get('[aria-label="变式错因"]').setValue("method");
    let resolveRequest: ((value: typeof created) => void) | undefined;
    vi.mocked(createVariants).mockReturnValueOnce(
      new Promise((resolve) => {
        resolveRequest = resolve;
      }),
    );
    await wrapper.get("form").trigger("submit");
    await wrapper.get("form").trigger("submit");
    expect(createVariants).toHaveBeenCalledTimes(1);
    expect(submit.element.disabled).toBe(true);
    resolveRequest?.(created);
    await flushPromises();
    expect(wrapper.emitted("created")?.[0]?.[0]).toEqual(created);
  });

  it("相同参数失败重试沿用幂等键，参数变化后轮换并显示服务端错误", async () => {
    vi.mocked(createVariants)
      .mockRejectedValueOnce(
        new ApiError(503, "REQUEST_FAILED", "变式任务创建失败"),
      )
      .mockRejectedValueOnce(
        new ApiError(503, "REQUEST_FAILED", "变式任务仍不可用"),
      )
      .mockResolvedValueOnce(created);
    const wrapper = mount(VariantGenerationDialog, {
      props: { wrong: { ...wrong, error_cause: null } },
    });
    await wrapper.get('[aria-label="变式错因"]').setValue("concept");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.get('[role="alert"]').text()).toContain("变式任务创建失败");

    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(createVariants).toHaveBeenCalledTimes(2);
    expect(vi.mocked(createVariants).mock.calls[1]![2]).toBe(
      vi.mocked(createVariants).mock.calls[0]![2],
    );

    await wrapper.get('[aria-label="变式数量"]').setValue("2");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(vi.mocked(createVariants).mock.calls[2]![2]).not.toBe(
      vi.mocked(createVariants).mock.calls[0]![2],
    );
  });
});
