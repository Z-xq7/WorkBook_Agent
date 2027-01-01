import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as exercisesApi from "@/api/exercises";
import * as exportsApi from "@/api/workbookExports";
import { ApiError } from "@/api/http";
import HistoryView from "./HistoryView.vue";

const pushMock = vi.hoisted(() => vi.fn());
const replaceMock = vi.hoisted(() => vi.fn());
const routeMock = vi.hoisted(() => ({ query: {} as Record<string, string> }));

vi.mock("@/api/exercises", () => ({
  listExercises: vi.fn(),
}));

vi.mock("@/api/workbookExports", () => ({
  createWorkbookExport: vi.fn(),
}));

vi.mock("vue-router", () => ({
  useRouter: () => ({ push: pushMock, replace: replaceMock }),
  useRoute: () => routeMock,
}));

describe("练习历史来源", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    routeMock.query = {};
    vi.mocked(exercisesApi.listExercises).mockResolvedValue({
      items: [
        {
          id: "exercise-generation",
          subject: { id: "subject-1", code: "python", name: "Python" },
          source: "generation",
          status: "submitted",
          item_count: 13,
          answered_count: 13,
          correct_count: 1,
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

  function mountView() {
    return mount(HistoryView, {
      global: {
        stubs: {
          RouterLink: { template: "<a><slot /></a>" },
        },
      },
    });
  }

  it("maps generation variant review and preset paper sources to Chinese labels", async () => {
    const wrapper = mountView();
    await flushPromises();

    const articles = wrapper.findAll(".history-item");
    expect(articles[0]!.text()).toContain("智能生成");
    expect(articles[1]!.text()).toContain("错题变式");
    expect(articles[2]!.text()).toContain("错题复习");
    expect(articles[3]!.text()).toContain("预置练习册");
    // 作答结果列改为正确率 + 迷你进度条 + 原分数作为副文案。
    expect(articles[0]!.text()).toContain("正确率 8%");
    expect(articles[0]!.find(".history-rate__bar").exists()).toBe(true);
    expect(articles[0]!.text()).toContain("1 / 13 正确");
    expect(articles[1]!.text()).toContain("已答 1 / 2 题");
    // 常驻的导出格式卡片已移除，格式面板仅在点击“导出”后出现。
    expect(wrapper.find(".history-export-bar").exists()).toBe(false);
    expect(wrapper.find(".history-table-head").exists()).toBe(false);
    expect(wrapper.find('input[name="history_export_pdf"]').exists()).toBe(false);
    const metrics = wrapper.find(".history-metrics").text();
    expect(metrics).toContain("共 4 份练习");
    expect(metrics).toContain("可导出 3 份");
    expect(metrics).not.toContain("本页可导出");
  });

  it("点击行内导出才展开格式面板，默认仅导出 PDF 并跳转", async () => {
    const wrapper = mountView();
    await flushPromises();
    const articles = wrapper.findAll(".history-item");
    expect(articles[1]!.text()).not.toContain("导出");
    expect(articles[0]!.text()).toContain("导出");
    expect(articles[2]!.text()).toContain("导出");
    expect(articles[3]!.text()).toContain("导出");

    const exportButton = articles[0]!.findAll("button").find((b) => b.text() === "导出")!;
    expect(exportButton.attributes("aria-expanded")).toBe("false");
    await exportButton.trigger("click");
    expect(exportButton.attributes("aria-expanded")).toBe("true");
    expect(wrapper.find(".history-export-panel").exists()).toBe(true);
    const pdf = wrapper.find('input[name="history_export_pdf"]');
    expect((pdf.element as HTMLInputElement).checked).toBe(true);
    expect(exportsApi.createWorkbookExport).not.toHaveBeenCalled();

    const confirm = wrapper
      .findAll(".history-export-panel button")
      .find((button) => button.text() === "确认导出")!;
    await confirm.trigger("click");
    await flushPromises();
    expect(exportsApi.createWorkbookExport).toHaveBeenCalledWith(
      "exercise",
      "exercise-generation",
      ["pdf"],
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
    expect(pushMock).toHaveBeenCalledWith("/workbooks");
  });

  it("导出格式默认仅勾选 PDF，改格式换幂等键且全部取消时禁用", async () => {
    vi.mocked(exportsApi.createWorkbookExport)
      .mockRejectedValueOnce(
        new ApiError(409, "EXPORT_ACTIVE_EXISTS", "已有进行中的导出任务"),
      )
      .mockResolvedValueOnce({ workbook_id: "workbook-1", task_id: "task-1" });
    const wrapper = mountView();
    await flushPromises();
    const article = wrapper.findAll(".history-item")[0]!;
    await article.findAll("button").find((b) => b.text() === "导出")!.trigger("click");
    const docx = wrapper.find('input[name="history_export_docx"]');
    const pdf = wrapper.find('input[name="history_export_pdf"]');
    const markdown = wrapper.find('input[name="history_export_markdown"]');
    expect((docx.element as HTMLInputElement).checked).toBe(false);
    expect((pdf.element as HTMLInputElement).checked).toBe(true);
    expect((markdown.element as HTMLInputElement).checked).toBe(false);
    const confirmButton = () =>
      wrapper
        .findAll(".history-export-panel button")
        .find((button) => button.text() === "确认导出")!;

    await confirmButton().trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("已有进行中的导出任务");
    expect(exportsApi.createWorkbookExport).toHaveBeenCalledWith(
      "exercise",
      "exercise-generation",
      ["pdf"],
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
    const firstKey = vi.mocked(exportsApi.createWorkbookExport).mock.calls[0]?.[3];

    await pdf.setValue(false);
    await markdown.setValue(true);
    await docx.setValue(true);
    await confirmButton().trigger("click");
    await flushPromises();
    expect(exportsApi.createWorkbookExport).toHaveBeenLastCalledWith(
      "exercise",
      "exercise-generation",
      ["docx", "markdown"],
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
    const secondKey = vi.mocked(exportsApi.createWorkbookExport).mock.calls[1]?.[3];
    expect(secondKey).not.toBe(firstKey);
    expect(pushMock).toHaveBeenCalledWith("/workbooks");
  });

  it("全部取消勾选时提示并禁用确认导出", async () => {
    const wrapper = mountView();
    await flushPromises();
    await wrapper
      .findAll(".history-item")[0]!
      .findAll("button")
      .find((b) => b.text() === "导出")!
      .trigger("click");
    await wrapper.find('input[name="history_export_pdf"]').setValue(false);
    expect(wrapper.text()).toContain("请至少选择一种导出格式。");
    const confirm = wrapper
      .findAll(".history-export-panel button")
      .find((button) => button.text() === "确认导出")!;
    expect(confirm.attributes("disabled")).toBeDefined();
  });

  it("历史页导出失败展示错误并复用同一行的幂等键", async () => {
    vi.mocked(exportsApi.createWorkbookExport)
      .mockRejectedValueOnce(new ApiError(409, "EXPORT_ACTIVE_EXISTS", "已有进行中的导出任务"))
      .mockResolvedValueOnce({ workbook_id: "workbook-1", task_id: "task-1" });
    const wrapper = mountView();
    await flushPromises();
    const article = wrapper.findAll(".history-item")[0]!;
    await article.findAll("button").find((b) => b.text() === "导出")!.trigger("click");
    const confirm = () =>
      wrapper
        .findAll(".history-export-panel button")
        .find((button) => button.text() === "确认导出")!;
    await confirm().trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("已有进行中的导出任务");
    expect(pushMock).not.toHaveBeenCalled();
    await confirm().trigger("click");
    await flushPromises();
    const firstKey = vi.mocked(exportsApi.createWorkbookExport).mock.calls[0]?.[3];
    const secondKey = vi.mocked(exportsApi.createWorkbookExport).mock.calls[1]?.[3];
    expect(secondKey).toBe(firstKey);
    expect(pushMock).toHaveBeenCalledWith("/workbooks");
  });

  it("携带 date 查询参数时按日期筛选并展示可清除的日期胶囊", async () => {
    routeMock.query = { date: "2026-12-31" };
    const wrapper = mountView();
    await flushPromises();
    expect(exercisesApi.listExercises).toHaveBeenCalledWith(
      "",
      1,
      20,
      "2026-12-31",
    );
    const chip = wrapper.find(".history-date-filter");
    expect(chip.exists()).toBe(true);
    expect(chip.text()).toContain("2026-12-31");
    expect(chip.text()).toContain("清除日期");
    await chip.findAll("button").find((b) => b.text() === "清除日期")!.trigger("click");
    await flushPromises();
    expect(replaceMock).toHaveBeenCalledWith({ path: "/history" });
    expect(exercisesApi.listExercises).toHaveBeenLastCalledWith("", 1, 20, "");
    expect(wrapper.find(".history-date-filter").exists()).toBe(false);
  });

  it("日期筛选无结果时提示当日无记录并可清除筛选", async () => {
    routeMock.query = { date: "2026-12-31" };
    vi.mocked(exercisesApi.listExercises).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      size: 20,
    });
    const wrapper = mountView();
    await flushPromises();
    const empty = wrapper.find(".history-empty");
    expect(empty.text()).toContain("2026-12-31 没有练习记录");
    const clear = empty.findAll("button").find((b) => b.text() === "清除日期筛选")!;
    await clear.trigger("click");
    await flushPromises();
    expect(replaceMock).toHaveBeenCalledWith({ path: "/history" });
    expect(exercisesApi.listExercises).toHaveBeenLastCalledWith("", 1, 20, "");
    expect(wrapper.find(".history-empty").text()).toContain("还没有练习记录");
  });

  it("非法日期查询参数被忽略，不向后端传递", async () => {
    routeMock.query = { date: "2026-02-30" };
    const wrapper = mountView();
    await flushPromises();
    expect(exercisesApi.listExercises).toHaveBeenCalledWith("", 1, 20, "");
    expect(wrapper.find(".history-date-filter").exists()).toBe(false);
  });
});
