import { mount } from "@vue/test-utils";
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
    expect(wrapper.text()).toContain("部分题目未通过校验");
    expect(wrapper.find('a[href="#ready-questions"]').exists()).toBe(true);

    await wrapper.setProps({
      task: task({ status: "pending", stage: "retrieving", succeeded: 0 }),
      readyCount: 0,
    });
    expect(wrapper.text()).toContain("等待 Worker 领取");
  });

  it("cancel requires confirmation and is disabled while cancelling", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false);
    const wrapper = mount(GenerationProgress, {
      props: {
        task: task(),
        mode: "stream",
        cancelling: false,
        error: "",
        readyCount: 1,
      },
    });

    await wrapper.find('[data-testid="cancel-generation"]').trigger("click");
    expect(wrapper.emitted("cancel")).toBeUndefined();

    confirm.mockReturnValueOnce(true);
    await wrapper.find('[data-testid="cancel-generation"]').trigger("click");
    expect(wrapper.emitted("cancel")).toHaveLength(1);

    await wrapper.setProps({ cancelling: true });
    expect(
      wrapper.find('[data-testid="cancel-generation"]').attributes("disabled"),
    ).toBeDefined();
  });
});
