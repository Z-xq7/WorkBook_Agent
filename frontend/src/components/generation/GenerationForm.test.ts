import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { nextTick } from "vue";
import { beforeEach, describe, expect, it } from "vitest";

import type { Chapter, Subject } from "@/api/knowledge";
import { DEFAULT_PREFERENCES, useUserSettingsStore } from "@/stores/userSettings";
import GenerationForm from "./GenerationForm.vue";

const subjects: Subject[] = [
  {
    id: "subject-1",
    code: "python",
    name: "Python 程序设计",
    description: null,
    sort_order: 0,
    is_active: true,
  },
  {
    id: "subject-2",
    code: "data",
    name: "数据结构",
    description: null,
    sort_order: 1,
    is_active: true,
  },
];

const chapters: Chapter[] = [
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
        bloom_levels: ["understand", "apply"],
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
        bloom_levels: ["apply", "analyze"],
        sort_order: 1,
        is_active: true,
      },
    ],
  },
];

function mountForm() {
  return mount(GenerationForm, {
    props: {
      subjects,
      chapters,
      selectedSubjectId: "subject-1",
      loading: false,
      creating: false,
      serverError: "",
      conflictTaskId: null,
    },
  });
}

describe("generation form", () => {
  const points = async (wrapper: ReturnType<typeof mountForm>) => {
    await wrapper.find('input[value="point-1"]').setValue(true);
  };
  const countInput = (
    wrapper: ReturnType<typeof mountForm>,
    type: string,
  ) => wrapper.find(`input[name="count-${type}"]`);

  it("defaults to fifteen single choice questions and requires points", async () => {
    const wrapper = mountForm();
    const submit = wrapper.find('button[type="submit"]');

    expect((countInput(wrapper, "single_choice").element as HTMLInputElement).value).toBe("15");
    for (const type of [
      "multiple_choice",
      "judge",
      "fill_blank",
      "code_fill",
      "short_answer",
      "coding",
    ]) {
      expect((countInput(wrapper, type).element as HTMLInputElement).value).toBe("0");
    }
    expect(wrapper.findAll(".generation-count-row")).toHaveLength(7);
    expect(wrapper.find(".generation-mix-bar").attributes("aria-label")).toContain(
      "单选题 15 题",
    );
    expect(wrapper.find('[data-testid="generation-count-summary"]').text()).toContain(
      "合计 15 题（需 5–20 题）",
    );
    expect(submit.attributes("disabled")).toBeDefined();
    await submit.trigger("submit");
    expect(wrapper.emitted("submit")).toBeUndefined();

    await points(wrapper);
    expect(submit.attributes("disabled")).toBeUndefined();
  });

  it("disables submit when total is outside five to twenty", async () => {
    const wrapper = mountForm();
    const summary = wrapper.find('[data-testid="generation-count-summary"]');
    const submit = wrapper.find('button[type="submit"]');
    await points(wrapper);

    await countInput(wrapper, "single_choice").setValue("4");
    expect(summary.text()).toContain("合计 4 题（需 5–20 题）");
    expect(submit.attributes("disabled")).toBeDefined();

    await countInput(wrapper, "single_choice").setValue("5");
    expect(summary.text()).toContain("合计 5 题（需 5–20 题）");
    expect(submit.attributes("disabled")).toBeUndefined();

    await countInput(wrapper, "single_choice").setValue("20");
    await countInput(wrapper, "judge").setValue("1");
    expect(summary.text()).toContain("合计 21 题（需 5–20 题）");
    expect(submit.attributes("disabled")).toBeDefined();

    await countInput(wrapper, "single_choice").setValue("21");
    await countInput(wrapper, "judge").setValue("0");
    expect(submit.attributes("disabled")).toBeDefined();
    expect(summary.text()).toContain("每种题型数量需为 0 到 20 的整数");

    await countInput(wrapper, "single_choice").setValue("20");
    expect(submit.attributes("disabled")).toBeUndefined();
  });

  it("adjusts counts through visual steppers and keeps the mix graphic in sync", async () => {
    const wrapper = mountForm();

    await wrapper
      .find('button[aria-label="增加多选题数量"]')
      .trigger("click");

    expect(
      (countInput(wrapper, "multiple_choice").element as HTMLInputElement).value,
    ).toBe("1");
    expect(wrapper.find(".generation-mix-bar").attributes("aria-label")).toContain(
      "多选题 1 题",
    );
    expect(
      wrapper.find(".generation-count-row--multiple_choice .generation-count-track > i").attributes("style"),
    ).toContain("width: 5%");
  });

  it("offers only bloom levels allowed by selected points", async () => {
    const wrapper = mountForm();

    await wrapper.find('input[value="point-1"]').setValue(true);
    expect(
      wrapper
        .findAll('input[name="bloom"]')
        .map((input) => input.attributes("value")),
    ).toEqual(["understand", "apply"]);

    await wrapper.find('input[value="point-2"]').setValue(true);
    expect(
      wrapper
        .findAll('input[name="bloom"]')
        .map((input) => input.attributes("value")),
    ).toEqual(["apply"]);
  });

  it("submits positive question counts and subject changes", async () => {
    const wrapper = mountForm();
    await wrapper.find('input[value="point-2"]').setValue(true);
    await wrapper.find('input[value="point-1"]').setValue(true);
    await countInput(wrapper, "single_choice").setValue("10");
    await countInput(wrapper, "multiple_choice").setValue("3");
    await countInput(wrapper, "judge").setValue("2");
    await wrapper.find('select[name="difficulty"]').setValue("advanced");
    await wrapper.find('input[name="bloom"][value="apply"]').setValue(true);

    await wrapper.find("form").trigger("submit");

    expect(wrapper.emitted("submit")?.[0]?.[0]).toEqual({
      subjectId: "subject-1",
      knowledgePointIds: ["point-1", "point-2"],
      questionCounts: {
        single_choice: 10,
        multiple_choice: 3,
        judge: 2,
      },
      difficulty: "advanced",
      bloomLevels: ["apply"],
    });

    await wrapper.find('select[name="subject"]').setValue("subject-2");
    expect(wrapper.emitted("select-subject")?.[0]).toEqual(["subject-2"]);
  });

  it("submits short answer and coding counts through the visual quantity controls", async () => {
    const wrapper = mountForm();
    await points(wrapper);
    await countInput(wrapper, "single_choice").setValue("12");
    await countInput(wrapper, "short_answer").setValue("1");
    await countInput(wrapper, "coding").setValue("2");
    expect(wrapper.find('[data-testid="generation-count-summary"]').text()).toContain(
      "合计 15 题（需 5–20 题）",
    );

    await wrapper.find("form").trigger("submit");
    const emitted = wrapper.emitted("submit")?.[0]?.[0] as {
      questionCounts: Record<string, number>;
    };
    expect(emitted.questionCounts).toEqual({
      single_choice: 12,
      short_answer: 1,
      coding: 2,
    });
  });

  it("omits question types cleared back to zero", async () => {
    const wrapper = mountForm();
    await points(wrapper);
    await countInput(wrapper, "judge").setValue("5");
    await countInput(wrapper, "judge").setValue("0");

    await wrapper.find("form").trigger("submit");

    const emitted = wrapper.emitted("submit")?.[0]?.[0] as {
      questionCounts: Record<string, number>;
    };
    expect(emitted.questionCounts).toEqual({ single_choice: 15 });
  });

  it("shows conflict action and preserves existing task entry", async () => {
    const wrapper = mount(GenerationForm, {
      props: {
        subjects,
        chapters,
        selectedSubjectId: "subject-1",
        loading: false,
        creating: false,
        serverError: "该考点范围已有进行中的练习",
        conflictTaskId: "task-current",
      },
    });

    expect(wrapper.text()).toContain("已有进行中的练习");
    const view = wrapper.find('[data-testid="view-existing-task"]');
    expect(view.exists()).toBe(true);
    await view.trigger("click");
    expect(wrapper.emitted("view-existing")).toHaveLength(1);
  });
});

describe("generation form preference defaults", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  function setPreferences(overrides: Partial<typeof DEFAULT_PREFERENCES>): void {
    const store = useUserSettingsStore();
    store.settings = {
      account: { login: "student@example.com", role: "student" },
      profile: {
        nickname: null,
        display_name: "student",
        gender: "unspecified",
        age: null,
        email: null,
        student_no: null,
      },
      preferences: { ...DEFAULT_PREFERENCES, ...overrides },
      deletion: null,
    };
    store.loaded = true;
  }

  const countInput = (wrapper: ReturnType<typeof mountForm>, type: string) =>
    wrapper.find(`input[name="count-${type}"]`);
  const points = async (wrapper: ReturnType<typeof mountForm>) => {
    await wrapper.find('input[value="point-1"]').setValue(true);
  };

  it("applies loaded preferences once and keeps user edits afterwards", async () => {
    const store = useUserSettingsStore();
    const wrapper = mountForm();
    expect(
      (countInput(wrapper, "single_choice").element as HTMLInputElement).value,
    ).toBe("15");
    expect(
      (wrapper.find("#generation-difficulty").element as HTMLSelectElement).value,
    ).toBe("auto");

    setPreferences({ default_question_count: 8, default_difficulty: "basic" });
    await nextTick();
    expect(
      (countInput(wrapper, "single_choice").element as HTMLInputElement).value,
    ).toBe("8");
    expect(
      (wrapper.find("#generation-difficulty").element as HTMLSelectElement).value,
    ).toBe("basic");
    await points(wrapper);

    await wrapper.find("#generation-difficulty").setValue("advanced");
    await countInput(wrapper, "single_choice").setValue("10");
    store.loaded = false;
    await nextTick();
    setPreferences({ default_question_count: 12, default_difficulty: "intermediate" });
    await nextTick();
    expect(
      (countInput(wrapper, "single_choice").element as HTMLInputElement).value,
    ).toBe("10");
    expect(
      (wrapper.find("#generation-difficulty").element as HTMLSelectElement).value,
    ).toBe("advanced");
    wrapper.unmount();
  });
  it("applies the count preference independently from an edited difficulty", async () => {
    const wrapper = mountForm();
    await wrapper.find("#generation-difficulty").setValue("advanced");
    setPreferences({ default_question_count: 7, default_difficulty: "intermediate" });
    await nextTick();
    expect(
      (countInput(wrapper, "single_choice").element as HTMLInputElement).value,
    ).toBe("7");
    expect(
      (wrapper.find("#generation-difficulty").element as HTMLSelectElement).value,
    ).toBe("advanced");
    wrapper.unmount();
  });

  it("prefers configured question type counts over the single default count", async () => {
    const wrapper = mountForm();
    setPreferences({
      default_question_count: 15,
      default_question_type_counts: {
        single_choice: 6,
        multiple_choice: 2,
        judge: 1,
        fill_blank: 1,
        code_fill: 0,
        short_answer: 1,
        coding: 0,
      },
    });
    await nextTick();
    expect(
      (countInput(wrapper, "single_choice").element as HTMLInputElement).value,
    ).toBe("6");
    expect(
      (countInput(wrapper, "short_answer").element as HTMLInputElement).value,
    ).toBe("1");
    expect(
      (countInput(wrapper, "multiple_choice").element as HTMLInputElement).value,
    ).toBe("2");
    expect(wrapper.find('[data-testid="generation-count-summary"]').text()).toContain(
      "合计 11 题",
    );

    await countInput(wrapper, "single_choice").setValue("8");
    setPreferences({
      default_question_count: 20,
      default_question_type_counts: null,
    });
    await nextTick();
    expect(
      (countInput(wrapper, "single_choice").element as HTMLInputElement).value,
    ).toBe("8");
    expect(
      (countInput(wrapper, "short_answer").element as HTMLInputElement).value,
    ).toBe("1");
    wrapper.unmount();
  });

  it("falls back to the single default count when type counts are not configured", async () => {
    const wrapper = mountForm();
    setPreferences({
      default_question_count: 9,
      default_question_type_counts: null,
    });
    await nextTick();
    expect(
      (countInput(wrapper, "single_choice").element as HTMLInputElement).value,
    ).toBe("9");
    expect(
      (countInput(wrapper, "short_answer").element as HTMLInputElement).value,
    ).toBe("0");
    wrapper.unmount();
  });

});
