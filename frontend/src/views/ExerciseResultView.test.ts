import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as exercisesApi from "@/api/exercises";
import ExerciseResultView from "./ExerciseResultView.vue";

vi.mock("@/api/exercises", () => ({
  getExerciseResult: vi.fn(),
}));

vi.mock("vue-router", () => ({
  useRoute: () => ({ params: { id: "exercise-1" } }),
}));

describe("练习结果诊断展示", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python" },
      correct_count: 0,
      total: 1,
      started_at: "2026-12-15T08:00:00Z",
      submitted_at: "2026-12-15T08:01:00Z",
      mastery_changes: [],
      items: [
        {
          item_id: "item-1",
          seq: 1,
          type: "single_choice",
          stem: "break 的作用是什么？",
          options: [
            { key: "A", text: "结束循环" },
            { key: "B", text: "跳过本次循环" },
          ],
          submitted_answer: {
            keys: ["B"],
            judge_value: null,
            blanks: [],
            text: null,
          },
          is_correct: false,
          score: 0,
          correct_answer: { correct_keys: ["A"] },
          analysis: "break 结束循环。",
          error_cause_hint: "概念理解",
          duration_ms: 1000,
          attribution: {
            version: 1,
            conclusion: "self_weak",
            suspect_kp_id: null,
            current_kp_id: "point-current",
            bloom_level: "understand",
            thresholds: { intervention: 0.6, attribution: 0.4 },
            reason: "当前掌握度需要干预，应优先补当前考点。",
            computed_at: "2026-12-15T08:01:00+00:00",
            evidence: [
              {
                kp_id: "point-current",
                kp_name: "循环应用",
                role: "current",
                bloom_level: "understand",
                mastery: 0.28,
                mastery_degraded: false,
                recent_accuracy: 0.4,
                recent_sample_count: 5,
                relation_strength: null,
              },
            ],
          },
        },
      ],
    });
  });

  it("提交后的结果项展示诊断结论和证据入口", async () => {
    const wrapper = mount(ExerciseResultView, {
      global: {
        stubs: {
          RouterLink: { template: "<a><slot /></a>" },
        },
      },
    });
    await flushPromises();

    expect(wrapper.text()).toContain("当前考点薄弱");
    expect(wrapper.text()).toContain("干预阈值 60%");
    expect(wrapper.text()).toContain("归因阈值 40%");
  });
});
