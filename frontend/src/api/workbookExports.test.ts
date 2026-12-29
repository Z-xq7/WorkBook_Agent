import { beforeEach, describe, expect, it, vi } from "vitest";

const requestMock = vi.hoisted(() => vi.fn());
const downloadMock = vi.hoisted(() => vi.fn());

vi.mock("./http", () => ({
  apiClient: { request: requestMock, download: downloadMock },
}));

import {
  createWorkbookExport,
  createWrongQuestionsExport,
  downloadWorkbookExportFile,
  exportPresetPaper,
  getWorkbookExport,
  listWorkbookExports,
  retryWorkbookExport,
} from "./workbookExports";

describe("workbookExports api", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("creates a unified export with source, formats and idempotency key", async () => {
    requestMock.mockResolvedValue({ workbook_id: "w1", task_id: "t1" });
    await expect(
      createWorkbookExport("exercise", "exercise-1", ["docx", "pdf"], "key-00000000000001"),
    ).resolves.toEqual({ workbook_id: "w1", task_id: "t1" });
    expect(requestMock).toHaveBeenCalledWith("/workbooks", {
      method: "POST",
      headers: { "Idempotency-Key": "key-00000000000001" },
      body: {
        source: "exercise",
        source_id: "exercise-1",
        formats: ["docx", "pdf"],
      },
    });
  });

  it("creates a wrong-questions export with selected ids and formats", async () => {
    requestMock.mockResolvedValue({ workbook_id: "w2", task_id: "t2" });
    await expect(
      createWrongQuestionsExport(
        ["wrong-1", "wrong-2"],
        ["pdf", "markdown"],
        "key-wrong-00000001",
      ),
    ).resolves.toEqual({ workbook_id: "w2", task_id: "t2" });
    expect(requestMock).toHaveBeenCalledWith("/wrong-questions/export", {
      method: "POST",
      headers: { "Idempotency-Key": "key-wrong-00000001" },
      body: {
        wrong_ids: ["wrong-1", "wrong-2"],
        formats: ["pdf", "markdown"],
      },
    });
  });

  it("uses the preset export alias", async () => {
    requestMock.mockResolvedValue({ workbook_id: "w1", task_id: "t1" });
    await exportPresetPaper("paper 1", ["docx"], "key-00000000000002");
    expect(requestMock).toHaveBeenCalledWith("/preset-papers/paper%201/export", {
      method: "POST",
      headers: { "Idempotency-Key": "key-00000000000002" },
      body: { formats: ["docx"] },
    });
  });

  it("lists, reads and retries export records", async () => {
    requestMock.mockResolvedValue({ items: [], total: 0, page: 2, size: 20 });
    await listWorkbookExports(2, 20);
    expect(requestMock).toHaveBeenLastCalledWith("/workbooks?page=2&size=20");

    requestMock.mockResolvedValue({ id: "w1" });
    await getWorkbookExport("w 1");
    expect(requestMock).toHaveBeenLastCalledWith("/workbooks/w%201");

    requestMock.mockResolvedValue({ workbook_id: "w1", task_id: "t1" });
    await retryWorkbookExport("w1");
    expect(requestMock).toHaveBeenLastCalledWith("/workbooks/w1/retry", {
      method: "POST",
    });
  });

  it("downloads a selected kind and format through the auth helper", async () => {
    downloadMock.mockResolvedValue({
      blob: new Blob(["docx"]),
      filename: "题目卷_Python_2026-12-24_1a2b3c4d.docx",
      contentType: "application/octet-stream",
    });
    const controller = new AbortController();
    await downloadWorkbookExportFile("w1", "question", "docx", controller.signal);
    expect(downloadMock).toHaveBeenCalledWith(
      "/workbooks/w1/download?kind=question&format=docx",
      controller.signal,
    );
  });
});
