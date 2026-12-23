import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as exercisesApi from "@/api/exercises";
import * as generationApi from "@/api/generation";
import type { ExerciseDetail } from "@/api/generation";
import { useExerciseStore } from "@/stores/exercise";
import ExerciseView from "./ExerciseView.vue";

vi.mock("@/api/generation", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/generation")>();
  return { ...original, getExercise: vi.fn() };
});

vi.mock("@/api/exercises", () => ({
  abandonExercise: vi.fn(),
  getExerciseResult: vi.fn(),
  saveDraft: vi.fn(),
  submitExercise: vi.fn(),
}));

vi.mock("vue-router", () => ({
  useRoute: () => ({ params: { id: "exercise-1" } }),
  useRouter: () => ({ replace: vi.fn() }),
}));

const detail: ExerciseDetail = {
  id: "exercise-1",
  subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
  source: "generation",
  status: "ongoing",
  total_count: 2,
  started_at: "2026-12-23T00:00:00Z",
  submitted_at: null,
  items: [
    {
      id: "item-code",
      seq: 1,
      question_id: "question-code",
      type: "code_fill",
      stem: "补全代码使循环提前结束：____",
      options: [],
      difficulty: "basic",
      bloom_level: "apply",
      knowledge_point_codes: ["loops.break"],
      primary_knowledge_point_code: "loops.break",
      disclaimer: "AI 生成，仅供练习参考",
      blank_count: 2,
      draft_answer: null,
    },
    {
      id: "item-fill",
      seq: 2,
      question_id: "question-fill",
      type: "fill_blank",
      stem: "输出结果是____",
      options: [],
      difficulty: "basic",
      bloom_level: "understand",
      knowledge_point_codes: ["loops.break"],
      primary_knowledge_point_code: "loops.break",
      disclaimer: "AI 生成，仅供练习参考",
      blank_count: 1,
      draft_answer: null,
    },
  ],
};

async function mountView() {
  const wrapper = mount(ExerciseView, {
    global: {
      stubs: {
        RouterLink: { template: "<a><slot /></a>" },
      },
    },
  });
  await flushPromises();
  return wrapper;
}

describe("练习作答页多题型展示", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(generationApi.getExercise).mockResolvedValue(detail);
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
  });

  it("shows Chinese type labels and code_fill multi-line monospace inputs", async () => {
    const wrapper = await mountView();

    expect(wrapper.text()).toContain("1 / 2 · 代码填空题");
    const textareas = wrapper.findAll("textarea.exercise-code-input");
    expect(textareas).toHaveLength(2);
    expect(wrapper.find('input[aria-label="第 1 空"]').exists()).toBe(false);

    await textareas[0]!.setValue("break");
    const store = useExerciseStore();
    expect(store.answers["item-code"]?.blanks).toEqual(["break", ""]);
    wrapper.unmount();
  });

  it("keeps fill_blank single-line inputs and Chinese labels", async () => {
    const wrapper = await mountView();
    await wrapper.findAll("button").find((button) => button.text() === "下一题")!.trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("2 / 2 · 填空题");
    expect(wrapper.findAll("textarea")).toHaveLength(0);
    const input = wrapper.find('input[aria-label="第 1 空"]');
    expect(input.exists()).toBe(true);

    await input.setValue("4");
    const store = useExerciseStore();
    expect(store.answers["item-fill"]?.blanks).toEqual(["4"]);
    wrapper.unmount();
  });

  it("does not show a source tag when paper_source is absent", async () => {
    const wrapper = await mountView();

    expect(wrapper.find(".exercise-source-tag").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("预置题");
    expect(wrapper.text()).not.toContain("个人薄弱题");
  });

  it("shows preset and personal weak source tags only for matching items", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...detail,
      source: "preset_paper",
      total_count: 3,
      items: [
        { ...detail.items[0]!, paper_source: "preset" },
        { ...detail.items[1]!, paper_source: "personal_weak" },
        {
          ...detail.items[0]!,
          id: "item-other",
          seq: 3,
          question_id: "question-other",
          paper_source: "other",
        },
      ],
    });
    const wrapper = await mountView();

    expect(wrapper.find(".exercise-source-tag").text()).toBe("预置题");
    await wrapper.findAll("button").find((button) => button.text() === "下一题")!.trigger("click");
    await flushPromises();
    expect(wrapper.find(".exercise-source-tag").text()).toBe("个人薄弱题");
    await wrapper.findAll("button").find((button) => button.text() === "下一题")!.trigger("click");
    await flushPromises();
    expect(wrapper.find(".exercise-source-tag").exists()).toBe(false);
    wrapper.unmount();
  });
});
