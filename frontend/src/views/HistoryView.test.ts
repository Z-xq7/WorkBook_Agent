import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as exercisesApi from "@/api/exercises";
import HistoryView from "./HistoryView.vue";

vi.mock("@/api/exercises", () => ({
  listExercises: vi.fn(),
}));

describe("练习历史来源", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(exercisesApi.listExercises).mockResolvedValue({
      items: [
        {
          id: "exercise-generation",
          subject: { id: "subject-1", code: "python", name: "Python" },
          source: "generation",
          status: "submitted",
          item_count: 3,
          answered_count: 3,
          correct_count: 2,
          started_at: "2026-12-15T00:00:00Z",
          submitted_at: "2026-12-15T00:05:00Z",
        },
        {
          id: "exercise-variant",
          subject: { id: "subject-1", code: "python", name: "Python" },
          source: "variant",
          status: "ongoing",
          item_count: 2,
          answered_count: 1,
          correct_count: null,
          started_at: "2026-12-15T00:00:00Z",
          submitted_at: null,
        },
        {
          id: "exercise-review",
          subject: { id: "subject-1", code: "python", name: "Python" },
          source: "wrong_review",
          status: "submitted",
          item_count: 1,
          answered_count: 1,
          correct_count: 1,
          started_at: "2026-12-15T00:00:00Z",
          submitted_at: "2026-12-15T00:01:00Z",
        },
        {
          id: "exercise-preset",
          subject: { id: "subject-1", code: "python", name: "Python" },
          source: "preset_paper",
          status: "submitted",
          item_count: 5,
          answered_count: 5,
          correct_count: 4,
          started_at: "2026-12-16T00:00:00Z",
          submitted_at: "2026-12-16T00:10:00Z",
        },
      ],
      total: 4,
      page: 1,
      size: 20,
    });
  });

  it("maps generation variant review and preset paper sources to Chinese labels", async () => {
    const wrapper = mount(HistoryView, {
      global: {
        stubs: {
          RouterLink: { template: "<a><slot /></a>" },
        },
      },
    });
    await flushPromises();

    const articles = wrapper.findAll(".history-item");
    expect(articles[0]!.text()).toContain("智能生成");
    expect(articles[1]!.text()).toContain("错题变式");
    expect(articles[2]!.text()).toContain("错题复习");
    expect(articles[3]!.text()).toContain("预置练习册");
  });
});
