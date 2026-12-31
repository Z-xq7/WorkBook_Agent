import { execFileSync } from "node:child_process";
import { readFileSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";
import type { APIRequestContext, Download, Page } from "@playwright/test";

const frontendRoot = resolve(fileURLToPath(new URL("..", import.meta.url)));
const repositoryRoot = resolve(frontendRoot, "..");
const backendRoot = resolve(repositoryRoot, "backend");
const python = resolve(repositoryRoot, ".venv", "Scripts", "python.exe");

const admin = {
  login: "e2e.admin@example.com",
  password: "E2E admin password 2026",
};

function testDatabaseUrl(): string {
  const content = readFileSync(
    resolve(repositoryRoot, ".local", "env.local"),
    "utf8",
  );
  const match = /^TEST_DATABASE_URL=(.*)$/m.exec(content);
  if (!match?.[1]) throw new Error("TEST_DATABASE_URL 未配置");
  return match[1].trim();
}

function createStudentAccount(login: string, password: string): void {
  const output = execFileSync(
    python,
    [
      "-m",
      "app.manage",
      "create-account",
      "--role",
      "student",
      "--login",
      login,
    ],
    {
      cwd: backendRoot,
      env: {
        ...process.env,
        DATABASE_URL: testDatabaseUrl(),
        ACCOUNT_PASSWORD: password,
      },
      encoding: "utf8",
    },
  );
  expect(output).toContain("Account created:");
}

async function loginApi(
  request: APIRequestContext,
  login: string,
  password: string,
): Promise<Record<string, string>> {
  const response = await request.post("/api/v1/auth/login", {
    data: { login, password },
  });
  expect(response.status()).toBe(200);
  return { Authorization: `Bearer ${(await response.json()).access_token as string}` };
}

async function createKnowledgeScope(
  request: APIRequestContext,
  headers: Record<string, string>,
  suffix: string,
): Promise<{
  subjectId: string;
  subjectName: string;
  pointIds: string[];
}> {
  const subjectName = `导出练习册课程-${suffix}`;
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers,
    data: { code: `e2e-export-${suffix}`, name: subjectName, sort_order: 0 },
  });
  expect(subject.status()).toBe(201);
  const subjectId = (await subject.json()).id as string;

  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers,
    data: { subject_id: subjectId, code: "loops", name: "循环结构", sort_order: 0 },
  });
  expect(chapter.status()).toBe(201);
  const chapterId = (await chapter.json()).id as string;

  const pointIds: string[] = [];
  for (const [index, code] of [`loops.for.${suffix}`, `loops.while.${suffix}`].entries()) {
    const point = await request.post("/api/v1/admin/knowledge/knowledge-points", {
      headers,
      data: {
        subject_id: subjectId,
        chapter_id: chapterId,
        code,
        name: index === 0 ? "for 循环" : "while 循环",
        reference_difficulty: "basic",
        bloom_levels: index === 0 ? ["remember", "understand"] : ["understand"],
        sort_order: index,
      },
    });
    expect(point.status()).toBe(201);
    pointIds.push((await point.json()).id as string);
  }
  return { subjectId, subjectName, pointIds };
}

async function createGenerationTask(
  request: APIRequestContext,
  headers: Record<string, string>,
  data: { subjectId: string; pointIds: string[] },
  key: string,
): Promise<{ taskId: string; exerciseId: string }> {
  const response = await request.post("/api/v1/generation-tasks", {
    headers: { ...headers, "Idempotency-Key": key },
    data: {
      subject_id: data.subjectId,
      knowledge_point_ids: data.pointIds,
      question_counts: { single_choice: 10 },
      difficulty: "basic",
      bloom_levels: ["understand"],
    },
  });
  expect(response.status(), await response.text()).toBe(202);
  const body = await response.json();
  return {
    taskId: body.task_id as string,
    exerciseId: body.exercise_id as string,
  };
}

async function submitEmptyExercise(
  request: APIRequestContext,
  headers: Record<string, string>,
  exerciseId: string,
  key: string,
): Promise<void> {
  const response = await request.post(
    `/api/v1/exercises/${encodeURIComponent(exerciseId)}/submit`,
    {
      headers: { ...headers, "Idempotency-Key": key },
      data: { answers: [] },
    },
  );
  expect(response.status(), await response.text()).toBe(200);
}

async function waitForTaskSucceeded(
  request: APIRequestContext,
  headers: Record<string, string>,
  taskId: string,
  page: Page,
): Promise<void> {
  for (let attempt = 0; attempt < 160; attempt += 1) {
    const response = await request.get(
      `/api/v1/generation-tasks/${encodeURIComponent(taskId)}`,
      { headers },
    );
    expect(response.status()).toBe(200);
    const task = await response.json();
    if (task.status === "succeeded") return;
    if (task.status === "failed" || task.status === "partially_succeeded") {
      throw new Error(`生成任务未完全成功：${JSON.stringify(task)}`);
    }
    await page.waitForTimeout(250);
  }
  throw new Error("生成任务等待超时");
}

async function publishQuestions(
  request: APIRequestContext,
  headers: Record<string, string>,
  subjectId: string,
  expectedCount: number,
): Promise<string[]> {
  const queue = await request.get(
    `/api/v1/admin/review-queue?queue=pending&subject_id=${subjectId}&size=100`,
    { headers },
  );
  expect(queue.status()).toBe(200);
  const items = ((await queue.json()).items as { id: string; version: number }[]).map(
    (item) => ({ id: item.id, version: item.version }),
  );
  expect(items).toHaveLength(expectedCount);
  const resolved = await request.post("/api/v1/admin/review/resolve", {
    headers,
    data: { action: "publish", items },
  });
  expect(resolved.status()).toBe(200);
  expect((await resolved.json()).resolved).toHaveLength(expectedCount);
  return items.map((item) => item.id);
}

async function createAndPublishPaper(
  request: APIRequestContext,
  headers: Record<string, string>,
  subjectId: string,
  questionIds: string[],
  title: string,
): Promise<string> {
  const created = await request.post("/api/v1/admin/preset-papers", {
    headers,
    data: {
      title,
      subject_id: subjectId,
      kind: "type_drill",
      intro: "双卷导出端到端验证用预置卷。",
      target_count: questionIds.length,
      question_type: "single_choice",
      difficulty_ratio: { basic: 100, intermediate: 0, advanced: 0 },
      items: questionIds.map((questionId) => ({ question_id: questionId })),
    },
  });
  expect(created.status(), await created.text()).toBe(201);
  const draft = await created.json();
  const published = await request.post(
    `/api/v1/admin/preset-papers/${draft.id}/publish`,
    { headers, data: { expected_version: draft.version } },
  );
  expect(published.status(), await published.text()).toBe(200);
  return draft.id as string;
}

async function expectNoHorizontalOverflow(page: Page, label: string): Promise<void> {
  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    const fits = await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    );
    expect(fits, `${label} 在 ${width}px 视口出现横向溢出`).toBe(true);
  }
  await page.setViewportSize({ width: 1366, height: 900 });
}

async function downloadAndVerify(
  page: Page,
  buttonName: string,
  expectedPattern: RegExp,
): Promise<Download> {
  const button = page.getByRole("button", { name: buttonName, exact: true }).first();
  const downloadPromise = page.waitForEvent("download");
  await button.click();
  const download = await downloadPromise;
  const filename = download.suggestedFilename();
  expect(filename).toMatch(expectedPattern);
  expect(await download.failure()).toBeNull();
  const path = await download.path();
  expect(path).not.toBeNull();
  expect(statSync(path as string).size).toBeGreaterThan(0);
  return download;
}

test("preset paper and submitted exercise export both volumes as Word and PDF", async ({
  page,
  request,
}) => {
  test.setTimeout(240_000);
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const studentLogin = `e2e.export.${suffix}@example.com`;
  const studentPassword = "E2E export password 2026";
  createStudentAccount(studentLogin, studentPassword);

  const adminHeaders = await loginApi(request, admin.login, admin.password);
  const scope = await createKnowledgeScope(request, adminHeaders, suffix);
  const task = await createGenerationTask(
    request,
    adminHeaders,
    { subjectId: scope.subjectId, pointIds: scope.pointIds },
    `e2e-export-gen-${suffix}`,
  );
  await waitForTaskSucceeded(request, adminHeaders, task.taskId, page);
  await submitEmptyExercise(
    request,
    adminHeaders,
    task.exerciseId,
    `e2e-export-submit-${suffix}`,
  );
  const questionIds = await publishQuestions(
    request,
    adminHeaders,
    scope.subjectId,
    10,
  );
  const title = `导出专项-${suffix}`;
  const paperId = await createAndPublishPaper(
    request,
    adminHeaders,
    scope.subjectId,
    questionIds.slice(0, 5),
    title,
  );

  const studentHeaders = await loginApi(request, studentLogin, studentPassword);
  const started = await request.post(`/api/v1/preset-papers/${paperId}/start`, {
    headers: {
      ...studentHeaders,
      "Idempotency-Key": `e2e-start-${suffix}-0001`,
    },
    data: { append_weak_count: 0 },
  });
  expect(started.status(), await started.text()).toBe(201);
  const exerciseId = (await started.json()).exercise_id as string;
  await submitEmptyExercise(
    request,
    studentHeaders,
    exerciseId,
    `e2e-finish-${suffix}-0001`,
  );

  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(studentLogin);
  await page.getByLabel("密码").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);

  // 预置卷详情：默认仅勾选 PDF，自选三种格式后导出并进入导出记录页。
  await page.goto(`/preset-papers/${paperId}`);
  await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible();
  await expect(page.locator('input[name="export_docx"]')).not.toBeChecked();
  await expect(page.locator('input[name="export_pdf"]')).toBeChecked();
  await expect(page.locator('input[name="export_markdown"]')).not.toBeChecked();
  await page.locator('input[name="export_docx"]').check();
  await page.locator('input[name="export_markdown"]').check();
  await page.getByRole("button", { name: "导出练习册", exact: true }).click();
  await expect(page).toHaveURL(/\/workbooks$/);
  await expect(
    page.getByRole("heading", { name: "导出记录", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".export-card").first()).toContainText("已完成", {
    timeout: 30_000,
  });
  await expect(page.locator(".export-file-actions button")).toHaveCount(6);
  await downloadAndVerify(page, "题目卷 Word", /^题目卷_.*\.docx$/);
  await downloadAndVerify(page, "答案卷 Word", /^答案卷_.*\.docx$/);
  await downloadAndVerify(page, "题目卷 PDF", /^题目卷_.*\.pdf$/);
  await downloadAndVerify(page, "答案卷 PDF", /^答案卷_.*\.pdf$/);
  await downloadAndVerify(page, "题目卷 Markdown", /^题目卷_.*\.md$/);
  await downloadAndVerify(page, "答案卷 Markdown", /^答案卷_.*\.md$/);
  await expectNoHorizontalOverflow(page, "导出记录页");

  // 练习结果页：默认仅 PDF，改为 Word 与 Markdown 后导出。
  await page.goto(`/exercises/${exerciseId}/result`);
  await expect(page.getByRole("heading", { name: "作答结果", exact: true })).toBeVisible();
  await expect(page.locator('input[name="result_export_pdf"]')).toBeChecked();
  await expect(page.locator('input[name="result_export_docx"]')).not.toBeChecked();
  await expect(page.locator('input[name="result_export_markdown"]')).not.toBeChecked();
  await page.locator('input[name="result_export_docx"]').check();
  await page.locator('input[name="result_export_markdown"]').check();
  await page.locator('input[name="result_export_pdf"]').uncheck();
  await page.getByRole("button", { name: "导出练习册", exact: true }).click();
  await expect(page).toHaveURL(/\/workbooks$/);
  await expect(page.locator(".export-card").first()).toContainText("已完成", {
    timeout: 30_000,
  });
  await expect(
    page.locator(".export-card").first().locator(".export-file-actions button"),
  ).toHaveCount(4);
  await downloadAndVerify(page, "题目卷 Word", /^题目卷_.*\.docx$/);
  await downloadAndVerify(page, "答案卷 Word", /^答案卷_.*\.docx$/);
  await downloadAndVerify(page, "题目卷 Markdown", /^题目卷_.*\.md$/);
  await downloadAndVerify(page, "答案卷 Markdown", /^答案卷_.*\.md$/);

  // 练习历史：仅已提交记录显示导出按钮并可创建导出记录。
  await page.getByRole("link", { name: "练习记录", exact: true }).click();
  await expect(page).toHaveURL(/\/history$/);
  const historyItem = page.locator(".history-item", { hasText: scope.subjectName });
  await expect(historyItem).toHaveCount(1);
  await historyItem.getByRole("button", { name: "导出", exact: true }).click();
  await page.locator(".history-export-panel").getByRole("button", { name: "确认导出", exact: true }).click();
  await expect(page).toHaveURL(/\/workbooks$/);
  await expect(page.locator(".export-card")).toHaveCount(3);
  await expect(page.locator(".export-card").first()).toContainText("已完成", {
    timeout: 30_000,
  });
  await expectNoHorizontalOverflow(page, "导出记录页（历史导出后）");
});
