import { execFileSync } from "node:child_process";
import { readFileSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";
import type { APIRequestContext, Page } from "@playwright/test";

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
  return {
    Authorization: `Bearer ${(await response.json()).access_token as string}`,
  };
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
): Promise<string> {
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
  return path as string;
}

async function prepareWrongQuestions(
  request: APIRequestContext,
  adminHeaders: Record<string, string>,
  studentHeaders: Record<string, string>,
  suffix: string,
): Promise<{ subjectName: string; wrongs: { id: string; stem: string }[] }> {
  const subjectName = `错题导出课程-${suffix}`;
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: { code: `e2e-wrong-export-${suffix}`, name: subjectName, sort_order: 0 },
  });
  expect(subject.status()).toBe(201);
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: { subject_id: subjectId, code: "wrong-export", name: "错题导出章节", sort_order: 0 },
  });
  expect(chapter.status()).toBe(201);
  const point = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: (await chapter.json()).id as string,
      code: `wrong.export.${suffix}`,
      name: "错题导出考点",
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 0,
    },
  });
  expect(point.status()).toBe(201);
  const created = await request.post("/api/v1/generation-tasks", {
    headers: { ...studentHeaders, "Idempotency-Key": `e2e-wrong-export-${suffix}-gen` },
    data: {
      subject_id: subjectId,
      knowledge_point_ids: [(await point.json()).id as string],
      question_counts: { single_choice: 5 },
      difficulty: "basic",
      bloom_levels: ["understand"],
    },
  });
  expect(created.status(), await created.text()).toBe(202);
  const taskId = (await created.json()).task_id as string;
  let exerciseId = "";
  for (let attempt = 0; attempt < 120; attempt += 1) {
    const task = await (
      await request.get(`/api/v1/generation-tasks/${taskId}`, { headers: studentHeaders })
    ).json();
    if (task.status === "succeeded") {
      exerciseId = task.exercise_id as string;
      break;
    }
    await new Promise((resolveDelay) => setTimeout(resolveDelay, 250));
  }
  expect(exerciseId).not.toBe("");
  const submitted = await request.post(`/api/v1/exercises/${exerciseId}/submit`, {
    headers: { ...studentHeaders, "Idempotency-Key": `e2e-wrong-export-${suffix}-submit` },
    data: { answers: [] },
  });
  expect(submitted.status(), await submitted.text()).toBe(200);
  const wrongPage = await request.get("/api/v1/wrong-questions?size=100&status=active", {
    headers: studentHeaders,
  });
  expect(wrongPage.status()).toBe(200);
  const wrongs = ((await wrongPage.json()).items as { id: string; stem: string }[]).map(
    (item) => ({ id: item.id, stem: item.stem }),
  );
  expect(wrongs).toHaveLength(5);
  return { subjectName, wrongs };
}

test("student selects wrong questions and exports markdown, and history export offers three formats", async ({
  page,
  request,
}) => {
  test.setTimeout(240_000);
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const studentLogin = `e2e.wrong-export.${suffix}@example.com`;
  const studentPassword = "E2E wrong export password 2026";
  createStudentAccount(studentLogin, studentPassword);
  const adminHeaders = await loginApi(request, admin.login, admin.password);
  const studentHeaders = await loginApi(request, studentLogin, studentPassword);
  const { subjectName, wrongs } = await prepareWrongQuestions(
    request,
    adminHeaders,
    studentHeaders,
    suffix,
  );

  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(studentLogin);
  await page.getByLabel("密码").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);

  await page.goto("/wrong");
  await expect(page.getByRole("heading", { name: "错题复习" })).toBeVisible();
  const cards = page.locator(".wrong-list-item");
  await expect(cards).toHaveCount(5);
  await expect(page.locator('input[name="wrong_export_pdf"]')).toBeChecked();
  await expect(page.locator('input[name="wrong_export_docx"]')).not.toBeChecked();
  await expect(page.locator('input[name="wrong_export_markdown"]')).not.toBeChecked();
  await expect(page.locator(".wrong-export-panel")).toBeHidden();

  await cards.nth(0).locator(".wrong-select input").check();
  await cards.nth(1).locator(".wrong-select input").check();
  await expect(page.getByText("已选 2 题")).toBeVisible();
  await page.locator('input[name="wrong_export_pdf"]').uncheck();
  await page.locator('input[name="wrong_export_docx"]').check();
  await page.locator('input[name="wrong_export_markdown"]').check();
  await expectNoHorizontalOverflow(page, "错题复习页（导出区）");

  await page.getByRole("button", { name: "导出所选错题（2）", exact: true }).click();
  await expect(page).toHaveURL(/\/workbooks$/);
  await expect(page.locator(".export-card").first()).toContainText("已完成", {
    timeout: 30_000,
  });
  const wrongCard = page.locator(".export-card").first();
  await expect(wrongCard).toContainText("错题 ·");
  await expect(wrongCard).toContainText("错题集");
  await expect(wrongCard.locator(".export-file-actions button")).toHaveCount(2);
  const markdownPath = await downloadAndVerify(page, "错题集 Markdown", /^错题集_.*\.md$/);
  const markdown = readFileSync(markdownPath, "utf8");
  expect(markdown.startsWith("# 错题集")).toBe(true);
  expect(markdown).toContain(wrongs[0]!.stem);
  expect(markdown).toContain(wrongs[1]!.stem);
  expect(markdown).not.toContain(wrongs[2]!.stem);
  expect(markdown).toContain("**答案：**");
  expect(markdown).toContain("**解析：**");
  expect(markdown).toContain("**考点：**");
  await downloadAndVerify(page, "错题集 Word", /^错题集_.*\.docx$/);
  await expectNoHorizontalOverflow(page, "导出记录页（错题集）");

  await page.goto("/wrong");
  await expect(page.getByRole("heading", { name: "错题复习" })).toBeVisible();
  await expect(page.locator(".wrong-export-panel")).toBeHidden();

  await page.goto("/history");
  await expect(page.getByRole("heading", { name: "练习记录", exact: true })).toBeVisible();
  // 导出格式面板改为点击行内“导出”后展开，默认仅勾选 PDF。
  await expect(page.locator('input[name="history_export_pdf"]')).toHaveCount(0);
  const historyItem = page.locator(".history-item", { hasText: subjectName });
  await expect(historyItem).toHaveCount(1);
  await historyItem.getByRole("button", { name: "导出", exact: true }).click();
  await expect(page.locator('input[name="history_export_pdf"]')).toBeChecked();
  await expect(page.locator('input[name="history_export_docx"]')).not.toBeChecked();
  await expect(page.locator('input[name="history_export_markdown"]')).not.toBeChecked();
  await page.locator('input[name="history_export_pdf"]').uncheck();
  await page.locator('input[name="history_export_markdown"]').check();
  await page.locator(".history-export-panel").getByRole("button", { name: "确认导出", exact: true }).click();
  await expect(page).toHaveURL(/\/workbooks$/);
  await expect(page.locator(".export-card").first()).toContainText("已完成", {
    timeout: 30_000,
  });
  await expect(
    page.locator(".export-card").first().locator(".export-file-actions button"),
  ).toHaveCount(2);
  await downloadAndVerify(page, "题目卷 Markdown", /^题目卷_.*\.md$/);
  await downloadAndVerify(page, "答案卷 Markdown", /^答案卷_.*\.md$/);
  await expectNoHorizontalOverflow(page, "导出记录页（历史 Markdown）");
});
