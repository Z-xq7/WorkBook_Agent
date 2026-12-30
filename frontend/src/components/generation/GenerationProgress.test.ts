import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import type { GenerationTask } from "@/api/generation";
import GenerationProgress from "./GenerationProgress.vue";

function task(
  overrides: Partial<GenerationTask> = {},
): GenerationTask {
  return {
    task_id: "task-1",
    exercise_id: "exercise-1",
    task_type: "generate",
    status: "running",
    stage: "generating",
    target: 3,
    succeeded: 1,
    failed: 0,
    result: null,
    error_code: null,
    error_message: null,
    model: "deepseek-flash",
    tokens_in: 10,
    tokens_out: 5,
    cached_tokens_in: 0,
    cost_yuan: 0,
    attempts: 1,
    created_at: "2026-12-15T00:00:00Z",
    started_at: "2026-12-15T00:00:01Z",
    finished_at: null,
    ...overrides,
  };
}

describe("generation progress", () => {
  it("shows queue stage partial failure and first question ready", async () => {
    const wrapper = mount(GenerationProgress, {
      props: {
        task: task({
          status: "partially_succeeded",
          stage: "persisting",
          succeeded: 2,
          failed: 1,
          error_message: "成功 2/3 题",
          finished_at: "2026-12-15T00:00:03Z",
        }),
        mode: "idle",
        cancelling: false,
        error: "",
        readyCount: 2,
      },
    });

    expect(wrapper.text()).toContain("首题已就绪");
    expect(wrapper.text()).toContain("2 / 3");
    expect(wrapper.text()).toContain("1 题未通过");
    expect(wrapper.text()).not.toContain("部分题目未通过校验");
    expect(wrapper.find('a[href="#ready-questions"]').exists()).toBe(true);

    await wrapper.setProps({
      task: task({ status: "pending", stage: "retrieving", succeeded: 0 }),
      readyCount: 0,
    });
    expect(wrapper.text()).toContain("等待 Worker 领取");
  });

  it("cancel requires confirmation and is disabled while cancelling", async () => {
    const wrapper = mount(GenerationProgress, {
      props: {
        task: task(),
        mode: "stream",
        cancelling: false,
        error: "",
        readyCount: 1,
      },
      attachTo: document.body,
    });

    await wrapper.find('[data-testid="cancel-generation"]').trigger("click");
    await flushPromises();
    const dialog = document.body.querySelector(".confirm-dialog");
    expect(dialog?.textContent).toContain("取消本次生成？");
    expect(dialog?.textContent).toContain("已生成的题目会保留");
    expect(wrapper.emitted("cancel")).toBeUndefined();

    (document.body.querySelector(".confirm-dialog__confirm") as HTMLButtonElement).click();
    await flushPromises();
    expect(wrapper.emitted("cancel")).toHaveLength(1);
    expect(document.body.querySelector(".confirm-dialog")).toBeNull();

    await wrapper.setProps({ cancelling: true });
    expect(
      wrapper.find('[data-testid="cancel-generation"]').attributes("disabled"),
    ).toBeDefined();
    wrapper.unmount();
  });
});
