import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import type { WorkbookExportItem, WorkbookExportPage } from "@/api/workbookExports";
import * as exportsApi from "@/api/workbookExports";
import * as downloadUtil from "@/utils/download";
import WorkbookExportView from "./WorkbookExportView.vue";

vi.mock("@/api/workbookExports", () => ({
  listWorkbookExports: vi.fn(),
  retryWorkbookExport: vi.fn(),
  downloadWorkbookExportFile: vi.fn(),
}));

vi.mock("@/utils/download", () => ({
  triggerBlobDownload: vi.fn(),
}));

const RouterLinkStub = {
  props: ["to"],
  template: "<a :data-to='typeof to === \"string\" ? to : \"\"'><slot /></a>",
};

function makeItem(overrides: Partial<WorkbookExportItem> = {}): WorkbookExportItem {
  return {
    id: "workbook-1",
    task_id: "task-1",
    source: "preset_paper",
    source_id: "paper-1",
    title: "循环结构专项",
    subject_name: "Python 程序设计",
    item_count: 5,
    replaced_count: 0,
    formats: ["docx", "pdf"],
    status: "succeeded",
    progress: { done: 4, total: 4 },
    error_code: null,
    error_message: null,
    files: [
      {
        kind: "question",
        format: "docx",
        size_bytes: 1000,
        created_at: "2026-12-24T00:00:00Z",
      },
      {
        kind: "answer",
        format: "pdf",
        size_bytes: 2000,
        created_at: "2026-12-24T00:00:00Z",
      },
    ],
    created_at: "2026-12-24T00:00:00Z",
    finished_at: "2026-12-24T00:00:05Z",
    ...overrides,
  };
}

function makePage(items: WorkbookExportItem[], total = items.length): WorkbookExportPage {
  return { items, total, page: 1, size: 20 };
}

function mountView() {
  return mount(WorkbookExportView, {
    global: { stubs: { RouterLink: RouterLinkStub } },
  });
}

describe("导出记录页", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(exportsApi.listWorkbookExports).mockResolvedValue(
      makePage([makeItem({ replaced_count: 1 })]),
    );
    vi.mocked(exportsApi.retryWorkbookExport).mockResolvedValue({
      workbook_id: "workbook-failed",
      task_id: "task-failed",
    });
    vi.mocked(exportsApi.downloadWorkbookExportFile).mockResolvedValue({
      blob: new Blob(["docx"]),
      filename: "题目卷_Python 程序设计_2026-12-24_1a2b3c4d.docx",
      contentType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("展示导出记录元数据、状态、替换提示与可下载文件", async () => {
    const wrapper = mountView();
    await flushPromises();
    const text = wrapper.text();
    expect(text).toContain("导出记录");
    expect(text).toContain("预置卷");
    expect(text).toContain("循环结构专项");
    expect(text).toContain("Python 程序设计");
    expect(text).toContain("5 题");
    expect(text).toContain("Word + PDF");
    expect(text).toContain("已完成");
    expect(text).toContain("本卷已更新 1 道题。");
    const buttons = wrapper.findAll(".export-file-actions button");
    expect(buttons.map((button) => button.text())).toEqual([
      "题目卷 Word",
      "答案卷 PDF",
    ]);

    await buttons[0]!.trigger("click");
    await flushPromises();
    expect(exportsApi.downloadWorkbookExportFile).toHaveBeenCalledWith(
      "workbook-1",
      "question",
      "docx",
    );
    expect(downloadUtil.triggerBlobDownload).toHaveBeenCalledWith(
      expect.any(Blob),
      "题目卷_Python 程序设计_2026-12-24_1a2b3c4d.docx",
    );
  });

  it("展示空态并跳转预置书架或历史记录", async () => {
    vi.mocked(exportsApi.listWorkbookExports).mockResolvedValue(makePage([]));
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.text()).toContain("还没有导出记录");
    expect(wrapper.find('a[data-to="/preset-papers"]').text()).toContain("去预置练习册");
    expect(wrapper.find('a[data-to="/history"]').text()).toContain("去练习记录");
  });

  it("首次加载失败展示错误并支持重新加载", async () => {
    vi.mocked(exportsApi.listWorkbookExports)
      .mockRejectedValueOnce(new ApiError(500, "INTERNAL_ERROR", "导出记录加载失败"))
      .mockResolvedValueOnce(makePage([makeItem()]));
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("导出记录加载失败");
    await wrapper.findAll("button").find((b) => b.text() === "重新加载")!.trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("循环结构专项");
  });

  it("失败记录展示原因并支持重试后刷新", async () => {
    const failed = makeItem({
      id: "workbook-failed",
      status: "failed",
      files: [],
      error_code: "EXPORT_FAILED",
      error_message: "导出失败，请重试",
      progress: { done: 1, total: 4 },
    });
    const pending = makeItem({
      id: "workbook-failed",
      status: "pending",
      files: [],
      error_message: null,
      progress: { done: 0, total: 4 },
    });
    vi.mocked(exportsApi.listWorkbookExports)
      .mockResolvedValueOnce(makePage([failed]))
      .mockResolvedValueOnce(makePage([pending]));
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.text()).toContain("导出失败，请重试");
    await wrapper.findAll("button").find((b) => b.text() === "重试")!.trigger("click");
    await flushPromises();
    expect(exportsApi.retryWorkbookExport).toHaveBeenCalledWith("workbook-failed");
    expect(wrapper.text()).toContain("排队中");
  });

  it("存在进行中记录时按 1.5 秒轮询并在终态停止", async () => {
    vi.useFakeTimers();
    vi.mocked(exportsApi.listWorkbookExports)
      .mockResolvedValueOnce(makePage([makeItem({ status: "running", files: [] })]))
      .mockResolvedValueOnce(makePage([makeItem({ status: "succeeded" })]));
    const wrapper = mountView();
    await flushPromises();
    expect(exportsApi.listWorkbookExports).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(1500);
    await flushPromises();
    expect(exportsApi.listWorkbookExports).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain("已完成");

    await vi.advanceTimersByTimeAsync(4500);
    await flushPromises();
    expect(exportsApi.listWorkbookExports).toHaveBeenCalledTimes(2);
    wrapper.unmount();
  });

  it("卸载时清理轮询定时器", async () => {
    vi.useFakeTimers();
    vi.mocked(exportsApi.listWorkbookExports).mockResolvedValue(
      makePage([makeItem({ status: "pending", files: [] })]),
    );
    const wrapper = mountView();
    await flushPromises();
    expect(exportsApi.listWorkbookExports).toHaveBeenCalledTimes(1);
    wrapper.unmount();
    await vi.advanceTimersByTimeAsync(6000);
    await flushPromises();
    expect(exportsApi.listWorkbookExports).toHaveBeenCalledTimes(1);
  });

  it("超过一页时支持上一页与下一页", async () => {
    vi.mocked(exportsApi.listWorkbookExports)
      .mockResolvedValueOnce({ ...makePage([makeItem()], 25), page: 1 })
      .mockResolvedValueOnce({ ...makePage([makeItem()], 25), page: 2 });
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.text()).toContain("第 1 / 2 页 · 共 25 份");
    await wrapper.findAll("button").find((b) => b.text() === "下一页")!.trigger("click");
    await flushPromises();
    expect(exportsApi.listWorkbookExports).toHaveBeenLastCalledWith(2, 20);
    expect(wrapper.text()).toContain("第 2 / 2 页 · 共 25 份");
  });

  it("展示错题集记录与 Markdown 下载按钮", async () => {
    vi.mocked(exportsApi.listWorkbookExports).mockResolvedValue(
      makePage([
        makeItem({
          id: "workbook-wrong",
          source: "wrong_questions",
          source_id: null,
          title: "错题集",
          subject_name: "多门课程",
          item_count: 2,
          formats: ["pdf", "markdown"],
          progress: { done: 2, total: 2 },
          files: [
            {
              kind: "wrong",
              format: "markdown",
              size_bytes: 320,
              created_at: "2026-12-29T00:00:00Z",
            },
            {
              kind: "wrong",
              format: "pdf",
              size_bytes: 480,
              created_at: "2026-12-29T00:00:00Z",
            },
          ],
        }),
      ]),
    );
    const wrapper = mountView();
    await flushPromises();
    const text = wrapper.text();
    expect(text).toContain("错题 · 多门课程");
    expect(text).toContain("错题集");
    expect(text).toContain("PDF + Markdown");
    const buttons = wrapper.findAll(".export-file-actions button");
    expect(buttons.map((button) => button.text())).toEqual([
      "错题集 Markdown",
      "错题集 PDF",
    ]);
    await buttons[0]!.trigger("click");
    await flushPromises();
    expect(exportsApi.downloadWorkbookExportFile).toHaveBeenCalledWith(
      "workbook-wrong",
      "wrong",
      "markdown",
    );
  });

  it("空态指向练习记录并保留预置练习册次级入口", async () => {
    vi.mocked(exportsApi.listWorkbookExports).mockResolvedValue(makePage([]));
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.text()).toContain("从练习记录或预置练习册导出后");
    expect(wrapper.findAll(".primary-action")).toHaveLength(1);
    expect(wrapper.find(".quiet-link").text()).toBe("去预置练习册");
  });

  it("下载失败时在页面展示错误", async () => {
    vi.mocked(exportsApi.downloadWorkbookExportFile).mockRejectedValue(
      new ApiError(409, "EXPORT_NOT_READY", "导出任务尚未完成"),
    );
    const wrapper = mountView();
    await flushPromises();
    await wrapper.findAll(".export-file-actions button")[0]!.trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("导出任务尚未完成");
  });
});
