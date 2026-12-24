import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as exercisesApi from "@/api/exercises";
import * as exportsApi from "@/api/workbookExports";
import { ApiError } from "@/api/http";
import HistoryView from "./HistoryView.vue";

const pushMock = vi.hoisted(() => vi.fn());

vi.mock("@/api/exercises", () => ({
  listExercises: vi.fn(),
}));

vi.mock("@/api/workbookExports", () => ({
  createWorkbookExport: vi.fn(),
}));

vi.mock("vue-router", () => ({
  useRouter: () => ({ push: pushMock }),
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
    vi.mocked(exportsApi.createWorkbookExport).mockResolvedValue({
      workbook_id: "workbook-1",
      task_id: "task-1",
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

  it("仅已提交记录显示导出按钮，点击默认导出双格式并跳转", async () => {
    const wrapper = mount(HistoryView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();
    const articles = wrapper.findAll(".history-item");
    expect(articles[1]!.text()).not.toContain("导出");
    expect(articles[0]!.text()).toContain("导出");
    expect(articles[2]!.text()).toContain("导出");
    expect(articles[3]!.text()).toContain("导出");

    const exportButton = articles[0]!.findAll("button").find((b) => b.text() === "导出")!;
    await exportButton.trigger("click");
    await flushPromises();
    expect(exportsApi.createWorkbookExport).toHaveBeenCalledWith(
      "exercise",
      "exercise-generation",
      ["docx", "pdf"],
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
    expect(pushMock).toHaveBeenCalledWith("/workbooks");
  });

  it("历史页导出失败展示错误并复用同一行的幂等键", async () => {
    vi.mocked(exportsApi.createWorkbookExport)
      .mockRejectedValueOnce(new ApiError(409, "EXPORT_ACTIVE_EXISTS", "已有进行中的导出任务"))
      .mockResolvedValueOnce({ workbook_id: "workbook-1", task_id: "task-1" });
    const wrapper = mount(HistoryView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();
    const article = wrapper.findAll(".history-item")[0]!;
    await article.findAll("button").find((b) => b.text() === "导出")!.trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("已有进行中的导出任务");
    expect(pushMock).not.toHaveBeenCalled();
    await article.findAll("button").find((b) => b.text() === "导出")!.trigger("click");
    await flushPromises();
    const firstKey = vi.mocked(exportsApi.createWorkbookExport).mock.calls[0]?.[3];
    const secondKey = vi.mocked(exportsApi.createWorkbookExport).mock.calls[1]?.[3];
    expect(secondKey).toBe(firstKey);
    expect(pushMock).toHaveBeenCalledWith("/workbooks");
  });
});
