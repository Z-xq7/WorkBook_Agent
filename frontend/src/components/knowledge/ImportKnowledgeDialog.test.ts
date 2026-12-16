import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import type { ImportCommit, ImportPreview } from "@/api/knowledge";
import ImportKnowledgeDialog from "./ImportKnowledgeDialog.vue";


const validPreview: ImportPreview = {
  valid: true,
  format: "json",
  course_code: "python",
  course_name: "Python 程序设计",
  counts: { chapters: 2, knowledge_points: 4, relations: 3 },
  issues: [],
};

describe("import knowledge dialog", () => {
  it("previews before enabling commit and prevents duplicate requests", async () => {
    let resolvePreview: ((value: ImportPreview) => void) | undefined;
    const previewApi = vi.fn(
      () =>
        new Promise<ImportPreview>((resolve) => {
          resolvePreview = resolve;
        }),
    );
    const commitApi = vi.fn().mockResolvedValue({
      subject_id: "subject-1",
      code: "python",
      counts: validPreview.counts,
    } satisfies ImportCommit);
    const wrapper = mount(ImportKnowledgeDialog, {
      props: { open: true, previewApi, commitApi },
    });

    const file = new File(['{"course":{}}'], "course.json", {
      type: "application/json",
    });
    const firstInput = wrapper.get<HTMLInputElement>("input[type=file]");
    Object.defineProperty(firstInput.element, "files", {
      value: [file],
      configurable: true,
    });
    await firstInput.trigger("change");
    const previewButton = wrapper
      .findAll("button")
      .find((button) => button.text().includes("验证并预览"));
    expect(previewButton).toBeDefined();
    await previewButton!.trigger("click");
    await previewButton!.trigger("click");
    await vi.waitFor(() => expect(previewApi).toHaveBeenCalledTimes(1));

    resolvePreview?.(validPreview);
    await flushPromises();
    expect(wrapper.text()).toContain("文件验证通过");
    const commitButton = wrapper
      .findAll("button")
      .find((button) => button.text().includes("确认导入课程"));
    expect(commitButton).toBeDefined();
    await commitButton!.trigger("click");
    await vi.waitFor(() => expect(commitApi).toHaveBeenCalledTimes(1));
    await flushPromises();
    expect(wrapper.emitted("imported")?.[0]?.[0]).toMatchObject({
      subject_id: "subject-1",
    });
  });

  it("shows issue paths and keeps commit unavailable", async () => {
    const previewApi = vi.fn().mockResolvedValue({
      ...validPreview,
      valid: false,
      issues: [
        {
          path: "relations[2].knowledge_point_code",
          code: "UNKNOWN_KNOWLEDGE_POINT",
          message: "后继考点不存在",
        },
      ],
    });
    const wrapper = mount(ImportKnowledgeDialog, {
      props: { open: true, previewApi, commitApi: vi.fn() },
    });
    const file = new File(["bad"], "course.csv", { type: "text/csv" });
    const secondInput = wrapper.get<HTMLInputElement>("input[type=file]");
    Object.defineProperty(secondInput.element, "files", {
      value: [file],
      configurable: true,
    });
    await secondInput.trigger("change");
    const previewButton = wrapper
      .findAll("button")
      .find((button) => button.text().includes("验证并预览"));
    await previewButton!.trigger("click");
    await vi.waitFor(() => expect(previewApi).toHaveBeenCalledTimes(1));
    await flushPromises();

    expect(wrapper.text()).toContain("relations[2].knowledge_point_code");
    expect(wrapper.text()).toContain("后继考点不存在");
    expect(wrapper.text()).not.toContain("确认导入课程");
  });
});
