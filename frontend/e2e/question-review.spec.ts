import { expect, test } from "@playwright/test";

const admin = {
  login: "e2e.admin@example.com",
  password: "E2E admin password 2026",
};

test("administrator edits, publishes, suspends and restores a generated question", async ({
  page,
  request,
}) => {
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const pointName = `审核循环-${suffix}`;
  const revisedStem = `端到端审核修订-${suffix}`;
  const login = await request.post("/api/v1/auth/login", { data: admin });
  expect(login.status()).toBe(200);
  const headers = {
    Authorization: `Bearer ${(await login.json()).access_token as string}`,
  };
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers,
    data: { code: `e2e-review-${suffix}`, name: `审核课程-${suffix}`, sort_order: 0 },
  });
  expect(subject.status()).toBe(201);
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers,
    data: { subject_id: subjectId, code: "loops", name: "循环结构", sort_order: 0 },
  });
  expect(chapter.status()).toBe(201);
  const point = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers,
    data: {
      subject_id: subjectId,
      chapter_id: (await chapter.json()).id,
      code: `loops.review.${suffix}`,
      name: pointName,
      reference_difficulty: "basic",
      bloom_levels: ["understand", "apply"],
      sort_order: 0,
    },
  });
  expect(point.status()).toBe(201);
  const created = await request.post("/api/v1/generation-tasks", {
    headers: {
      ...headers,
      "Idempotency-Key": `e2e-review-${suffix}-0001`,
    },
    data: {
      subject_id: subjectId,
      knowledge_point_ids: [(await point.json()).id],
      question_counts: { single_choice: 5 },
      difficulty: "basic",
      bloom_levels: ["understand"],
    },
  });
  expect(created.status()).toBe(202);
  const taskId = (await created.json()).task_id as string;
  for (let attempt = 0; attempt < 120; attempt += 1) {
    const task = await request.get(`/api/v1/generation-tasks/${taskId}`, { headers });
    expect(task.status()).toBe(200);
    if ((await task.json()).status === "succeeded") {
      break;
    }
    await page.waitForTimeout(250);
  }

  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(admin.login);
  await page.getByLabel("密码").fill(admin.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await page.getByRole("link", { name: "题目审核" }).click();
  await expect(page.getByRole("heading", { name: "题目审核" })).toBeVisible();
  const row = page
    .locator(".review-table tbody tr")
    .filter({ hasText: pointName })
    .first();
  await expect(row).toBeVisible({ timeout: 15_000 });
  await row.click();
  await page.locator('[data-action="edit"]').click();
  const dialog = page.getByRole("form", { name: "编辑题目" });
  await dialog.locator('textarea[name="stem"]').fill(revisedStem);
  await dialog.getByRole("button", { name: "保存并提交审核" }).click();
  await expect(page.locator(".review-detail")).toContainText(revisedStem);
  await expect(page.locator(".review-detail")).toContainText("公共题目详情");
  await page.keyboard.press("a");
  await page.waitForTimeout(100);
  await expect(page.locator(".form-notice")).toHaveCount(0);

  await page.locator('[data-action="suspend"]').click();
  const suspendDialog = page.getByRole("alertdialog", {
    name: "确定停用这道题并送入复核池吗？",
  });
  await suspendDialog.getByRole("button", { name: "停用并送入复核池" }).click();
  await expect(suspendDialog).toHaveCount(0);
  await page.getByRole("tab", { name: /复核池/ }).click();
  const suspendedRow = page.locator(".review-table tbody tr").filter({ hasText: revisedStem });
  await expect(suspendedRow).toBeVisible();
  await suspendedRow.click();
  await expect(page.locator(".review-detail")).toContainText("将恢复为：公共可用");
  await page.locator('[data-action="restore"]').click();
  await expect(page.locator(".review-detail")).toContainText(revisedStem);
  await expect(page.locator(".review-detail")).toContainText("公共题目详情");

  await page.evaluate(() => window.scrollTo(0, 0));
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.screenshot({
    path: "../.local/visual-review/question-review-1366.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 375, height: 812 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "../.local/visual-review/question-review-375.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 320, height: 800 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});
