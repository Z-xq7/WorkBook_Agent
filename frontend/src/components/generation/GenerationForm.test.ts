import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { Chapter, Subject } from "@/api/knowledge";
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
  it("requires subject points and count before submit", async () => {
    const wrapper = mountForm();
    const submit = wrapper.find('button[type="submit"]');

    expect(submit.attributes("disabled")).toBeDefined();
    await submit.trigger("submit");
    expect(wrapper.emitted("submit")).toBeUndefined();

    await wrapper.find('input[value="point-1"]').setValue(true);
    expect(submit.attributes("disabled")).toBeUndefined();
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

  it("submits canonical generation input and subject changes", async () => {
    const wrapper = mountForm();
    await wrapper.find('input[value="point-2"]').setValue(true);
    await wrapper.find('input[value="point-1"]').setValue(true);
    await wrapper.find('select[name="count"]').setValue("3");
    await wrapper.find('select[name="difficulty"]').setValue("advanced");
    await wrapper.find('input[name="bloom"][value="apply"]').setValue(true);

    await wrapper.find("form").trigger("submit");

    expect(wrapper.emitted("submit")?.[0]?.[0]).toEqual({
      subjectId: "subject-1",
      knowledgePointIds: ["point-1", "point-2"],
      singleChoiceCount: 3,
      difficulty: "advanced",
      bloomLevels: ["apply"],
    });

    await wrapper.find('select[name="subject"]').setValue("subject-2");
    expect(wrapper.emitted("select-subject")?.[0]).toEqual(["subject-2"]);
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
