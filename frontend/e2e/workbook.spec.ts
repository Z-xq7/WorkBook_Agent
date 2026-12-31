import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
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

async function loginAdmin(
  request: APIRequestContext,
): Promise<Record<string, string>> {
  const response = await request.post("/api/v1/auth/login", { data: admin });
  expect(response.status()).toBe(200);
  return {
    Authorization: `Bearer ${(await response.json()).access_token as string}`,
  };
}

async function createKnowledgeScope(
  request: APIRequestContext,
  headers: Record<string, string>,
  suffix: string,
): Promise<{
  subjectId: string;
  subjectName: string;
  point1Id: string;
  point1Name: string;
  point2Id: string;
  point2Name: string;
}> {
  const subjectName = `自动组卷课程-${suffix}`;
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers,
    data: {
      code: `e2e-workbook-${suffix}`,
      name: subjectName,
      sort_order: 0,
    },
  });
  expect(subject.status()).toBe(201);
  const subjectId = (await subject.json()).id as string;

  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers,
    data: {
      subject_id: subjectId,
      code: "loops",
      name: "循环结构",
      sort_order: 0,
    },
  });
  expect(chapter.status()).toBe(201);
  const chapterId = (await chapter.json()).id as string;

  const point1Name = `for 循环-${suffix}`;
  const point1 = await request.post(
    "/api/v1/admin/knowledge/knowledge-points",
    {
      headers,
      data: {
        subject_id: subjectId,
        chapter_id: chapterId,
        code: `loops.for.${suffix}`,
        name: point1Name,
        reference_difficulty: "basic",
        bloom_levels: ["remember", "understand"],
        sort_order: 0,
      },
    },
  );
  expect(point1.status()).toBe(201);

  const point2Name = `while 循环-${suffix}`;
  const point2 = await request.post(
    "/api/v1/admin/knowledge/knowledge-points",
    {
      headers,
      data: {
        subject_id: subjectId,
        chapter_id: chapterId,
        code: `loops.while.${suffix}`,
        name: point2Name,
        reference_difficulty: "basic",
        bloom_levels: ["understand"],
        sort_order: 1,
      },
    },
  );
  expect(point2.status()).toBe(201);

  return {
    subjectId,
    subjectName,
    point1Id: (await point1.json()).id as string,
    point1Name,
    point2Id: (await point2.json()).id as string,
    point2Name,
  };
}

async function createGenerationTask(
  request: APIRequestContext,
  headers: Record<string, string>,
  data: {
    subjectId: string;
    pointIds: string[];
    difficulty: "basic" | "intermediate";
  },
  key: string,
): Promise<{ taskId: string; exerciseId: string }> {
  const response = await request.post("/api/v1/generation-tasks", {
    headers: { ...headers, "Idempotency-Key": key },
    data: {
      subject_id: data.subjectId,
      knowledge_point_ids: data.pointIds,
      question_counts: { single_choice: 5 },
      difficulty: data.difficulty,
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
    if (task.status === "succeeded") {
      return;
    }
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
): Promise<void> {
  const queue = await request.get(
    `/api/v1/admin/review-queue?queue=pending&subject_id=${subjectId}&size=100`,
    { headers },
  );
  expect(queue.status()).toBe(200);
  const items = ((await queue.json()).items as {
    id: string;
    version: number;
  }[]).map((item) => ({ id: item.id, version: item.version }));
  expect(items).toHaveLength(expectedCount);

  const resolved = await request.post("/api/v1/admin/review/resolve", {
    headers,
    data: { action: "publish", items },
  });
  expect(resolved.status()).toBe(200);
  const body = await resolved.json();
  expect(body.resolved).toHaveLength(expectedCount);
  expect(body.conflicts).toEqual([]);
  expect(body.unavailable).toEqual([]);
}

test("student previews and confirms an auto-assembled workbook exercise", async ({
  page,
  request,
}) => {
  test.setTimeout(180_000);
  const suffix =
    Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const studentLogin = `e2e.workbook.${suffix}@example.com`;
  const studentPassword = "E2E workbook password 2026";
  createStudentAccount(studentLogin, studentPassword);

  const adminHeaders = await loginAdmin(request);
  const scope = await createKnowledgeScope(request, adminHeaders, suffix);
  const pointIds = [scope.point1Id, scope.point2Id];
  for (const [difficulty, tag] of [
    ["basic", "basic"],
    ["intermediate", "inter"],
  ] as const) {
    const task = await createGenerationTask(
      request,
      adminHeaders,
      { subjectId: scope.subjectId, pointIds, difficulty },
      `e2e-workbook-${suffix}-${tag}`,
    );
    await waitForTaskSucceeded(request, adminHeaders, task.taskId, page);
    await submitEmptyExercise(
      request,
      adminHeaders,
      task.exerciseId,
      `e2e-workbook-${suffix}-${tag}-submit`,
    );
  }
  await publishQuestions(request, adminHeaders, scope.subjectId, 10);

  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(studentLogin);
  await page.getByLabel("密码").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);

  const mainNav = page.getByRole("navigation", { name: "主导航" });
  await expect(mainNav.getByRole("link", { name: "自动组卷" })).toBeVisible();
  await mainNav.getByRole("link", { name: "自动组卷" }).click();
  await expect(page).toHaveURL(/\/workbook\/new$/);
  await expect(
    page.getByRole("heading", { name: "自动组卷", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("navigation").getByRole("link", { name: "自动组卷" }),
  ).toBeVisible();

  await expect(
    page.locator(`#workbook-subject option[value="${scope.subjectId}"]`),
  ).toHaveCount(1);
  await page.locator("#workbook-subject").selectOption(scope.subjectId);
  await page
    .locator('input[name="workbook-scope-mode"][value="point"]')
    .check();
  const pointCheckbox = (name: string) =>
    page
      .locator(".workbook-check-option")
      .filter({ hasText: name })
      .locator('input[type="checkbox"]');
  await pointCheckbox(scope.point1Name).check();
  await pointCheckbox(scope.point2Name).check();
  await page
    .locator('input[name="workbook-strategy"][value="difficulty_gradient"]')
    .check();
  await page.locator("#workbook-total-count").fill("6");

  const previewRequestPromise = page.waitForRequest(
    (candidate) =>
      candidate.url().endsWith("/api/v1/exercises/preview") &&
      candidate.method() === "POST",
  );
  await page.getByRole("button", { name: "预览组卷" }).click();
  const previewRequest = await previewRequestPromise;
  expect(previewRequest.postDataJSON()).toEqual({
    subject_id: scope.subjectId,
    strategy: "difficulty_gradient",
    total_count: 6,
    chapter_ids: [],
    knowledge_point_ids: [scope.point1Id, scope.point2Id],
  });

  const preview = page.locator(".workbook-preview");
  await expect(preview).toBeVisible();
  await expect(preview.locator(".workbook-summary")).toContainText(
    "可组 6/6 题",
  );
  await expect(preview.locator(".workbook-summary")).toContainText(
    "本次为题库组卷（离线模式）",
  );
  await expect(preview.locator(".workbook-pool-metrics")).toContainText(/可用\s*10\s*题/);
  await expect(preview.locator(".workbook-pool-metrics")).toContainText(/共享\s*10\s*题/);
  await expect(preview.locator(".workbook-pool-metrics")).toContainText(/我的\s*0\s*题/);
  await expect(preview.locator(".workbook-pool-metrics")).toContainText(
    /近 30 天已答\s*0\s*题/,
  );
  await expect(preview).toContainText("难度梯度");
  await expect(preview).toContainText("实际 6 题 / 目标 6 题");
  await expect(preview).toContainText("无缺口");
  await expect(preview).toContainText("目标：基础 4 题、提高 2 题、综合 0 题");
  await expect(preview).toContainText("实际：基础 4 题、提高 2 题、综合 0 题");
  await expect(preview).toContainText("达标");
  await expect(preview).toContainText("已覆盖 2/2 个所选考点");
  await expect(preview).toContainText("卷内无重复");
  await expect(preview).toContainText("共 6 题");

  const previewItems = preview.locator(
    '[aria-label="组卷题目预览"] .workbook-item',
  );
  await expect(previewItems).toHaveCount(6);
  await expect(previewItems.first()).toContainText("第 1 题");
  await expect(previewItems.first()).toContainText("单选题");
  await expect(preview).not.toContainText("正确答案");
  const previewText = await preview.textContent();
  expect(previewText).toContain(scope.point1Name);
  expect(previewText).toContain(scope.point2Name);

  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }
  await page.setViewportSize({ width: 1366, height: 900 });

  const createResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/exercises") &&
      response.request().method() === "POST",
  );
  await page
    .getByRole("button", { name: "确认创建并开始作答", exact: true })
    .click();
  const createResponse = await createResponsePromise;
  expect(createResponse.status()).toBe(201);
  const created = await createResponse.json();
  expect(created.source).toBe("workbook");
  expect(created.offline_mode).toBe(true);
  expect(created.total_count).toBe(6);
  expect(created.item_count).toBe(6);

  const confirmRequest = createResponse.request();
  expect(confirmRequest.headers()["idempotency-key"]).toMatch(
    /^[A-Za-z0-9_-]{16,64}$/,
  );
  const confirmBody = confirmRequest.postDataJSON() as {
    question_ids: string[];
    strategy: string;
    total_count: number;
  };
  expect(confirmBody.strategy).toBe("difficulty_gradient");
  expect(confirmBody.total_count).toBe(6);
  expect(confirmBody.question_ids).toHaveLength(6);

  await expect(page).toHaveURL(
    new RegExp(`/exercises/${created.exercise_id}$`),
  );
  await expect(
    page.getByRole("heading", { name: "第 1 题", exact: true }),
  ).toBeVisible();

  for (let index = 0; index < 6; index += 1) {
    await expect(
      page.getByRole("heading", {
        name: `第 ${index + 1} 题`,
        exact: true,
      }),
    ).toBeVisible();
    await page.locator(".exercise-option").first().click();
    if (index < 5) {
      await page.getByRole("button", { name: "下一题" }).click();
    }
  }
  await page.getByRole("button", { name: "提交整卷" }).click();
  await expect(page).toHaveURL(
    new RegExp(`/exercises/${created.exercise_id}/result$`),
  );
  await expect(page.locator(".result-summary")).toContainText("/ 6");

  await page.goto("/history");
  const historyItem = page
    .locator(".history-item")
    .filter({ hasText: scope.subjectName });
  await expect(historyItem).toHaveCount(1);
  await expect(historyItem).toContainText("练习册");
  await expect(historyItem).toContainText("/ 6 正确");
  await expect(historyItem).toContainText("已提交");
});

test("student manually adjusts a workbook preview and supplements the gap", async ({
  page,
  request,
}) => {
  test.setTimeout(180_000);
  const suffix =
    Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const studentLogin = `e2e.workbook.manual.${suffix}@example.com`;
  const studentPassword = "E2E workbook manual password 2026";
  createStudentAccount(studentLogin, studentPassword);

  const adminHeaders = await loginAdmin(request);
  const scope = await createKnowledgeScope(request, adminHeaders, suffix);
  const generation = await createGenerationTask(
    request,
    adminHeaders,
    {
      subjectId: scope.subjectId,
      pointIds: [scope.point1Id, scope.point2Id],
      difficulty: "basic",
    },
    `e2e-workbook-manual-${suffix}`,
  );
  await waitForTaskSucceeded(
    request,
    adminHeaders,
    generation.taskId,
    page,
  );
  await submitEmptyExercise(
    request,
    adminHeaders,
    generation.exerciseId,
    `e2e-workbook-manual-${suffix}-submit`,
  );

  // 只公开 3 道共享题，目标 6 题以内留出 2 题缺口。
  const queueResponse = await request.get(
    `/api/v1/admin/review-queue?queue=pending&subject_id=${scope.subjectId}&size=100`,
    { headers: adminHeaders },
  );
  expect(queueResponse.status()).toBe(200);
  const queueItems = (
    (await queueResponse.json()).items as { id: string; version: number }[]
  )
    .slice(0, 3)
    .map((item) => ({ id: item.id, version: item.version }));
  expect(queueItems).toHaveLength(3);
  const publishResponse = await request.post(
    "/api/v1/admin/review/resolve",
    {
      headers: adminHeaders,
      data: { action: "publish", items: queueItems },
    },
  );
  expect(publishResponse.status()).toBe(200);
  expect((await publishResponse.json()).resolved).toHaveLength(3);

  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(studentLogin);
  await page.getByLabel("密码").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);

  await page.goto("/workbook/new");
  await expect(
    page.getByRole("heading", { name: "自动组卷", exact: true }),
  ).toBeVisible();
  await page.locator("#workbook-subject").selectOption(scope.subjectId);
  await page
    .locator('input[name="workbook-scope-mode"][value="point"]')
    .check();
  const pointCheckbox = (name: string) =>
    page
      .locator(".workbook-check-option")
      .filter({ hasText: name })
      .locator('input[type="checkbox"]');
  await pointCheckbox(scope.point1Name).check();
  await pointCheckbox(scope.point2Name).check();
  await page
    .locator('input[name="workbook-strategy"][value="difficulty_gradient"]')
    .check();
  await page.locator("#workbook-total-count").fill("5");
  await page.getByRole("button", { name: "预览组卷" }).click();

  const preview = page.locator(".workbook-preview");
  await expect(preview).toBeVisible();
  await expect(preview).toContainText("可组 3/5 题");
  await expect(preview).toContainText("缺口 2 题");
  await expect(preview.locator(".workbook-gap-hint")).toHaveCount(0);
  const items = preview.locator('[aria-label="组卷题目预览"] .workbook-item');
  await expect(items).toHaveCount(3);
  const beforeStems = await items.locator(".workbook-item__stem .question-stem").allTextContents();

  const moveResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/exercises/preview") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "下移第 1 题", exact: true }).click();
  const moveResponse = await moveResponsePromise;
  expect(moveResponse.status()).toBe(200);
  const movedIds = (
    moveResponse.request().postDataJSON() as { question_ids: string[] }
  ).question_ids;
  expect(movedIds).toHaveLength(3);
  const afterMoveStems = await items.locator(".workbook-item__stem .question-stem").allTextContents();
  expect(afterMoveStems[0]).toBe(beforeStems[1]);
  expect(afterMoveStems[1]).toBe(beforeStems[0]);
  expect(afterMoveStems[2]).toBe(beforeStems[2]);
  await expect(
    page.getByRole("button", { name: "恢复自动组卷", exact: true }),
  ).toBeVisible();

  const removeResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/exercises/preview") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "移除第 3 题", exact: true }).click();
  const removeResponse = await removeResponsePromise;
  expect(removeResponse.status()).toBe(200);
  expect(
    (
      removeResponse.request().postDataJSON() as { question_ids: string[] }
    ).question_ids,
  ).toEqual(movedIds.slice(0, 2));
  await expect(items).toHaveCount(2);
  await expect(preview).toContainText("缺口 3 题");

  const candidatesResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/exercises/candidates") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "添加题目", exact: true }).click();
  const candidatesResponse = await candidatesResponsePromise;
  expect(candidatesResponse.status()).toBe(200);
  const candidatesBody = (await candidatesResponse.json()) as {
    total: number;
    items: { question_id: string; stem: string }[];
  };
  expect(candidatesBody.total).toBe(1);
  expect(candidatesBody.items).toHaveLength(1);
  const panel = page.locator('[aria-label="添加题目"]');
  await expect(panel).toBeVisible();
  await expect(panel.locator(".workbook-candidate")).toHaveCount(1);
  await expect(panel).toContainText("第 1/1 页，共 1 题");

  const addPreviewPromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/exercises/preview") &&
      response.request().method() === "POST",
  );
  const refreshCandidatesPromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/exercises/candidates") &&
      response.request().method() === "POST",
  );
  await panel.getByRole("button", { name: "添加", exact: true }).click();
  const addPreview = await addPreviewPromise;
  expect(addPreview.status()).toBe(200);
  const addedIds = (
    addPreview.request().postDataJSON() as { question_ids: string[] }
  ).question_ids;
  expect(addedIds).toEqual([
    movedIds[0],
    movedIds[1],
    candidatesBody.items[0]!.question_id,
  ]);
  await refreshCandidatesPromise;
  await expect(items).toHaveCount(3);
  await expect(panel).toContainText("当前条件下没有可添加的题目");

  const createResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/exercises") &&
      response.request().method() === "POST",
  );
  await page
    .getByRole("button", { name: "确认创建并开始作答", exact: true })
    .click();
  const createResponse = await createResponsePromise;
  expect(createResponse.status()).toBe(201);
  const created = (await createResponse.json()) as {
    exercise_id: string;
    total_count: number;
    item_count: number;
  };
  expect(created.item_count).toBe(3);
  expect(
    (createResponse.request().postDataJSON() as { question_ids: string[] })
      .question_ids,
  ).toEqual(addedIds);
  await expect(page).toHaveURL(
    new RegExp(`/exercises/${created.exercise_id}$`),
  );

  const banner = page.locator(".workbook-gap-banner");
  await expect(banner).toContainText("当前练习册目标 5 题，已有 3 题，还差 2 题");
  const submitButton = page.getByRole("button", { name: "提交整卷" });
  await expect(submitButton).toBeEnabled();

  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }
  await page.setViewportSize({ width: 1366, height: 900 });

  // 延迟一次详情刷新以稳定观察“补题进行中”的禁用态。
  let delayedDetail = false;
  await page.route(
    `**/api/v1/exercises/${created.exercise_id}`,
    async (route) => {
      if (route.request().method() === "GET" && !delayedDetail) {
        delayedDetail = true;
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
      await route.continue();
    },
  );
  const supplementResponsePromise = page.waitForResponse(
    (response) =>
      response
        .url()
        .endsWith(`/exercises/${created.exercise_id}/supplement`) &&
      response.request().method() === "POST",
  );
  await page
    .getByRole("button", { name: "一键补题（补 2 题）", exact: true })
    .click();
  const supplementResponse = await supplementResponsePromise;
  expect(supplementResponse.status()).toBe(202);
  const supplementBody = (await supplementResponse.json()) as {
    task_id: string;
    requested_count: number;
  };
  expect(supplementBody.requested_count).toBe(2);
  expect(supplementResponse.request().headers()["idempotency-key"]).toMatch(
    /^[A-Za-z0-9_-]{16,64}$/,
  );
  await expect(banner).toContainText("正在补题：已生成 0/2 题");
  await expect(
    page.getByRole("button", { name: "取消补题", exact: true }),
  ).toBeVisible();
  await expect(submitButton).toBeDisabled();
  await expect(page.getByRole("button", { name: "放弃练习" })).toBeDisabled();
  await expect(
    page.getByText("补题进行中，完成或取消补题后可提交 / 放弃。", {
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.locator(".exercise-numbers button")).toHaveCount(5, {
    timeout: 30_000,
  });
  await expect(banner).toContainText("题量已补齐", { timeout: 30_000 });
  await expect(banner).toContainText("补题完成：已新增 2 题。", {
    timeout: 30_000,
  });
  await expect(submitButton).toBeEnabled();

  for (let index = 0; index < 5; index += 1) {
    await expect(
      page.getByRole("heading", {
        name: `第 ${index + 1} 题`,
        exact: true,
      }),
    ).toBeVisible();
    await page.locator(".exercise-option").first().click();
    if (index < 4) {
      await page.getByRole("button", { name: "下一题" }).click();
    }
  }
  await submitButton.click();
  await expect(page).toHaveURL(
    new RegExp(`/exercises/${created.exercise_id}/result$`),
  );
  await expect(page.locator(".result-summary")).toContainText("/ 5");
});
