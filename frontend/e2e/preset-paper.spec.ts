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
  const subjectName = `预置练习册课程-${suffix}`;
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers,
    data: {
      code: `e2e-preset-${suffix}`,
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

async function expectNoHorizontalOverflow(
  page: Page,
  label: string,
): Promise<void> {
  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    const fits = await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    );
    expect(fits, `${label} 在 ${width}px 视口出现横向溢出`).toBe(true);
  }
  await page.setViewportSize({ width: 1366, height: 900 });
}

test("administrator publishes a preset paper and a student finishes it with appended weak questions", async ({
  page,
  request,
}) => {
  test.setTimeout(240_000);
  const suffix =
    Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const studentLogin = `e2e.preset.${suffix}@example.com`;
  const studentPassword = "E2E preset password 2026";
  createStudentAccount(studentLogin, studentPassword);

  const adminHeaders = await loginAdmin(request);
  const scope = await createKnowledgeScope(request, adminHeaders, suffix);
  const task = await createGenerationTask(
    request,
    adminHeaders,
    {
      subjectId: scope.subjectId,
      pointIds: [scope.point1Id, scope.point2Id],
    },
    `e2e-preset-${suffix}`,
  );
  await waitForTaskSucceeded(request, adminHeaders, task.taskId, page);
  await submitEmptyExercise(
    request,
    adminHeaders,
    task.exerciseId,
    `e2e-preset-${suffix}-submit`,
  );
  await publishQuestions(request, adminHeaders, scope.subjectId, 10);

  const title = `预置题型专练-${suffix}`;
  const intro = "确定性假模型生成的题型专练卷，用于预置练习册端到端验证。";

  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(admin.login);
  await page.getByLabel("密码").fill(admin.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);

  await page.getByRole("link", { name: "进入预置卷管理" }).click();
  await expect(page).toHaveURL(/\/admin\/preset-papers$/);
  await expect(
    page.getByRole("heading", { name: "预置卷管理", exact: true }),
  ).toBeVisible();

  await page
    .getByRole("link", { name: "新建预置卷", exact: true })
    .click();
  await expect(page).toHaveURL(/\/admin\/preset-papers\/new$/);
  await expect(
    page.getByRole("heading", { name: "预置卷编排", exact: true }),
  ).toBeVisible();

  await expect(
    page.locator(`#preset-subject option[value="${scope.subjectId}"]`),
  ).toHaveCount(1);
  await page.locator("#preset-title").fill(title);
  await page.locator("#preset-subject").selectOption(scope.subjectId);
  await page.locator("#preset-kind").selectOption("type_drill");
  await page.locator("#preset-question-type").selectOption("single_choice");
  await page.locator(".preset-editor__more > summary").click();
  await page.locator("#preset-intro").fill(intro);
  await page.locator("#preset-target-count").fill("5");
  await expect(page.locator("#preset-est-minutes")).toHaveValue("10");
  await page.locator("#preset-ratio-basic").fill("100");
  await page.locator("#preset-ratio-intermediate").fill("0");
  await page.locator("#preset-ratio-advanced").fill("0");
  await expect(page.locator(".preset-ratio-fieldset")).toContainText(
    "基础 100% / 提高 0% / 综合 0%",
  );

  const candidates = page.locator(".preset-candidate");
  await expect(candidates).toHaveCount(10);
  for (let index = 0; index < 5; index += 1) {
    await candidates
      .nth(index)
      .getByRole("button", { name: "加入", exact: true })
      .click();
  }
  await expect(
    page.locator('[aria-label="已选题目列表"] .preset-item'),
  ).toHaveCount(5);
  await expect(page.locator(".preset-selected .kb-count")).toHaveText(
    "已选 5 / 50 题",
  );

  const saveResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/admin/preset-papers") &&
      response.request().method() === "POST",
  );
  await page.locator('.preset-editor__actions button[type="submit"]').click();
  const saveResponse = await saveResponsePromise;
  expect(saveResponse.status(), await saveResponse.text()).toBe(201);
  const paper = (await saveResponse.json()) as {
    id: string;
    status: string;
    version: number;
  };
  const paperId = paper.id;
  const savePayload = saveResponse.request().postDataJSON() as {
    title: string;
    subject_id: string;
    kind: string;
    intro: string | null;
    question_type: string | null;
    target_count: number;
    est_minutes: number;
    difficulty_ratio: Record<string, number>;
    items: { question_id: string }[];
  };
  expect(savePayload.title).toBe(title);
  expect(savePayload.subject_id).toBe(scope.subjectId);
  expect(savePayload.kind).toBe("type_drill");
  expect(savePayload.intro).toBe(intro);
  expect(savePayload.question_type).toBe("single_choice");
  expect(savePayload.target_count).toBe(5);
  expect(savePayload.est_minutes).toBe(10);
  expect(savePayload.difficulty_ratio).toEqual({
    basic: 100,
    intermediate: 0,
    advanced: 0,
  });
  expect(savePayload.items).toHaveLength(5);
  expect(paper.status).toBe("draft");
  expect(paper.version).toBe(1);

  await expect(page).toHaveURL(
    new RegExp(`/admin/preset-papers/${paperId}$`),
  );
  const statusNote = page.locator('.preset-status-note[role="status"]');
  await expect(statusNote).toContainText("草稿已保存。");

  const validation = page.locator(".preset-validation");
  await expect(validation).toBeVisible();
  await expect(validation.locator("header .tag")).toHaveText("通过");
  await expect(validation).toContainText("实际 5 题 / 目标 5 题");
  await expect(validation).toContainText("命中 5 / 需求 5");
  await expect(validation).toContainText("实际 基础 5 题");
  await expect(validation).toContainText("目标 基础 100%");
  await expect(validation).toContainText("重复对 0 组");
  await expect(validation).toContainText("不可用题 0 题");
  await expect(validation).toContainText("范围有效");
  await expect(validation.locator(".preset-issue-list")).toHaveCount(0);
  await expect(page.locator('[role="alert"]')).toHaveCount(0);

  const validateUrl = `/api/v1/admin/preset-papers/${paperId}/validate`;
  const validateResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith(validateUrl) &&
      response.request().method() === "POST",
  );
  const validateButton = page.getByRole("button", {
    name: "校验并更新",
    exact: true,
  });
  await expect(validateButton).toBeEnabled();
  await validateButton.click();
  const validateResponse = await validateResponsePromise;
  expect(validateResponse.status()).toBe(200);
  const validated = (await validateResponse.json()) as {
    version: number;
    validity: { replaced_count: number; invalid_count: number };
    validation: { passed: boolean };
  };
  expect(validated.version).toBe(1);
  expect(validated.validity).toEqual({
    replaced_count: 0,
    invalid_count: 0,
  });
  expect(validated.validation.passed).toBe(true);
  await expect(statusNote).toContainText("校验完成。");
  await expect(validation.locator("header .tag")).toHaveText("通过");

  await expectNoHorizontalOverflow(page, "预置卷编排页");

  await page.getByRole("link", { name: "返回列表", exact: true }).click();
  await expect(page).toHaveURL(/\/admin\/preset-papers$/);
  await expect(
    page.getByRole("heading", { name: "预置卷管理", exact: true }),
  ).toBeVisible();
  await expect(
    page.locator(`#preset-admin-subject option[value="${scope.subjectId}"]`),
  ).toHaveCount(1);
  await page.locator("#preset-admin-subject").selectOption(scope.subjectId);

  const adminCard = page.locator(".preset-admin-card").filter({ hasText: title });
  await expect(adminCard).toHaveCount(1);
  await expect(adminCard).toContainText("题型专练");
  await expect(adminCard).toContainText(scope.subjectName);
  await expect(adminCard).toContainText("草稿");
  await expect(adminCard).toContainText("5 题（已选 5 题）");
  await expect(adminCard).toContainText("10 分钟");
  await expect(adminCard).toContainText("基础 100% / 提高 0% / 综合 0%");
  await expect(adminCard).toContainText("v1");
  await expect(adminCard).not.toContainText("尚未校验");

  await expectNoHorizontalOverflow(page, "预置卷管理列表");

  const publishResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/api/v1/admin/preset-papers/${paperId}/publish`) &&
      response.request().method() === "POST",
  );
  await adminCard.getByRole("button", { name: "上架", exact: true }).click();
  const publishResponse = await publishResponsePromise;
  expect(publishResponse.status()).toBe(200);
  expect(publishResponse.request().postDataJSON()).toEqual({
    expected_version: 1,
  });
  const published = (await publishResponse.json()) as {
    status: string;
    version: number;
  };
  expect(published.status).toBe("published");
  expect(published.version).toBe(2);
  await expect(statusNote).toContainText("已上架");
  await expect(adminCard).toContainText("已上架");
  await expect(adminCard).toContainText("v2");
  await expect(
    adminCard.getByRole("button", { name: "下架", exact: true }),
  ).toBeVisible();

  await page.locator(".sidebar-user__avatar").click();
  await page.locator(".user-menu").getByRole("menuitem", { name: "退出登录" }).click();
  await expect(page).toHaveURL(/\/login$/);

  await page.getByLabel("学号 / 邮箱").fill(studentLogin);
  await page.getByLabel("密码").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("heading", { name: /欢迎回来/ })).toBeVisible();
  await page
    .getByRole("navigation", { name: "主导航" })
    .getByRole("link", { name: "预置练习册" })
    .click();
  await expect(page).toHaveURL(/\/preset-papers$/);
  await expect(
    page.getByRole("heading", { name: "预置练习册", exact: true }),
  ).toBeVisible();

  await expect(
    page.locator(`#preset-filter-subject option[value="${scope.subjectId}"]`),
  ).toHaveCount(1);
  const subjectListResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/v1/preset-papers?") &&
      response.request().method() === "GET" &&
      new URL(response.url()).searchParams.get("subject_id") === scope.subjectId,
  );
  await page.locator("#preset-filter-subject").selectOption(scope.subjectId);
  await subjectListResponse;

  const shelfCard = page.locator(".preset-card").filter({ hasText: title });
  await expect(shelfCard).toHaveCount(1);
  await expect(shelfCard).toContainText("题型专练");
  await expect(shelfCard).toContainText(scope.subjectName);
  await expect(shelfCard).toContainText(intro);
  await expect(shelfCard).toContainText("共 5 题 · 预计 10 分钟");
  await expect(shelfCard).toContainText("基础 100% / 提高 0% / 综合 0%");
  await expect(shelfCard).toContainText("尚未练习");
  await expect(
    shelfCard.getByRole("link", { name: "查看详情", exact: true }),
  ).toBeVisible();

  const kindListResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/v1/preset-papers?") &&
      response.request().method() === "GET" &&
      new URL(response.url()).searchParams.get("kind") === "type_drill",
  );
  await page
    .locator(".preset-kind-tabs")
    .getByRole("tab", { name: "题型专练", exact: true })
    .click();
  await kindListResponse;
  await expect(shelfCard).toHaveCount(1);

  const difficultyListResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/v1/preset-papers?") &&
      response.request().method() === "GET" &&
      new URL(response.url()).searchParams.get("difficulty") === "basic",
  );
  await page.locator(".preset-difficulty-chips").getByRole("button", { name: "基础", exact: true }).click();
  await difficultyListResponse;
  await expect(shelfCard).toHaveCount(1);

  const searchListResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/api/v1/preset-papers?") &&
      response.request().method() === "GET" &&
      new URL(response.url()).searchParams.get("search") === title,
  );
  // 输入即搜：300ms 防抖后自动请求，不再有独立的“搜索”按钮。
  await expect(page.getByRole("button", { name: "搜索", exact: true })).toHaveCount(0);
  await page.locator("#preset-search").fill(title);
  await searchListResponse;
  await expect(shelfCard).toHaveCount(1);

  await expectNoHorizontalOverflow(page, "预置练习册书架");

  await shelfCard.getByRole("link", { name: "查看详情", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/preset-papers/${paperId}$`));
  await expect(
    page.getByRole("heading", { name: title, exact: true }),
  ).toBeVisible();

  const detailCard = page.locator(".preset-detail__card");
  await expect(detailCard).toContainText("题型专练");
  await expect(detailCard).toContainText(scope.subjectName);
  await expect(detailCard).toContainText(intro);
  await expect(detailCard).toContainText("开练不调用模型");
  const detailPreview = detailCard.locator(".paper-preview");
  await expect(detailPreview).toContainText("5 / 5 题");
  await expect(detailPreview).toContainText("单选题");
  await expect(detailPreview).toContainText("基础");
  await expect(detailPreview).toContainText(scope.point1Name);
  await expect(detailPreview).toContainText(scope.point2Name);
  const detailMeta = page.locator(".preset-detail__meta");
  await expect(detailMeta).toContainText("10 分钟");
  await expect(detailMeta).toContainText("尚未练习");

  const presetItems = page.locator(
    '[aria-label="预置卷题目列表"] .preset-item',
  );
  await expect(presetItems).toHaveCount(5);
  const firstPresetItem = presetItems.first();
  await expect(firstPresetItem).toContainText("第 1 题");
  await expect(firstPresetItem).toContainText("单选题");
  await expect(firstPresetItem).toContainText("基础");
  await expect(firstPresetItem).toContainText("理解");
  await expect(firstPresetItem).toContainText("主考点：");
  await expect(firstPresetItem.locator(".question-stem")).toContainText("单选题（第");
  const detailText = await page.locator(".preset-detail").innerText();
  expect(detailText).not.toContain("正确答案");
  expect(detailText).not.toContain("correct_keys");
  expect(detailText).not.toContain("解析：");

  await expectNoHorizontalOverflow(page, "预置卷详情页");

  const weakCheckbox = page.locator('input[name="append_weak"]');
  await expect(weakCheckbox).toBeChecked();
  const appendInput = page.locator("#preset-append-count");
  await expect(appendInput).toHaveValue("5");
  const startButton = page.getByRole("button", {
    name: "开始练习（预置 + 5 道薄弱题）",
    exact: true,
  });
  await expect(startButton).toBeEnabled();

  await appendInput.fill("11");
  await expect(
    page
      .getByRole("alert")
      .filter({ hasText: "追加题量须为 0 到 10 的整数。" }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "开始练习", exact: true }),
  ).toBeDisabled();
  await appendInput.fill("5");
  await expect(startButton).toBeEnabled();

  await weakCheckbox.focus();
  await page.keyboard.press("Space");
  await expect(weakCheckbox).not.toBeChecked();
  await expect(
    page.getByRole("button", { name: "开始练习", exact: true }),
  ).toBeEnabled();
  await page.keyboard.press("Space");
  await expect(weakCheckbox).toBeChecked();
  await expect(startButton).toBeEnabled();

  const startUrl = `/api/v1/preset-papers/${paperId}/start`;
  const startRequestPromise = page.waitForRequest(
    (candidate) => candidate.url().endsWith(startUrl) && candidate.method() === "POST",
  );
  const startResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith(startUrl) &&
      response.request().method() === "POST",
  );
  await startButton.focus();
  await page.keyboard.press("Enter");
  const startRequest = await startRequestPromise;
  expect(startRequest.headers()["idempotency-key"]).toMatch(
    /^[A-Za-z0-9_-]{16,64}$/,
  );
  expect(startRequest.postDataJSON()).toEqual({ append_weak_count: 5 });
  const startResponse = await startResponsePromise;
  expect(startResponse.status()).toBe(201);
  const started = (await startResponse.json()) as {
    exercise_id: string;
    source: string;
    mode: string;
    item_count: number;
    append_requested: number;
    appended_count: number;
    replaced_count: number;
    offline_mode: boolean;
  };
  expect(started.source).toBe("preset_paper");
  expect(started.offline_mode).toBe(true);
  expect(started.append_requested).toBe(5);
  expect(started.replaced_count).toBe(0);
  expect(started.appended_count).toBe(5);
  expect(started.mode).toBe("hybrid");
  expect(started.item_count).toBe(10);

  const total = started.item_count;
  await expect(page).toHaveURL(
    new RegExp(`/exercises/${started.exercise_id}$`),
  );
  await expect(
    page.getByRole("heading", { name: "第 1 题", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".exercise-numbers button")).toHaveCount(total);

  for (let index = 0; index < total; index += 1) {
    await expect(
      page.getByRole("heading", {
        name: `第 ${index + 1} 题`,
        exact: true,
      }),
    ).toBeVisible();
    await expect(page.locator(".exercise-source-tag")).toHaveText(
      index < 5 ? "预置题" : "个人薄弱题",
    );
    await page.locator(".exercise-option").first().click();
    if (index < total - 1) {
      await page.getByRole("button", { name: "下一题" }).click();
    }
  }

  const submitResponsePromise = page.waitForResponse(
    (response) =>
      response
        .url()
        .endsWith(`/api/v1/exercises/${started.exercise_id}/submit`) &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "提交整卷" }).click();
  const submitResponse = await submitResponsePromise;
  expect(submitResponse.status()).toBe(200);
  await expect(page).toHaveURL(
    new RegExp(`/exercises/${started.exercise_id}/result$`),
  );
  const summary = page.locator(".result-summary");
  await expect(summary).toContainText(`答对 ${total} / ${total} 题`);
  await expect(summary).not.toContainText(`共 ${total} 题`);
  await expect(page.locator(".result-item")).toHaveCount(total);
  await expect(page.locator(".result-item .tag.red")).toHaveCount(0);
  await expect(page.locator(".result-item").first()).toContainText("得分");

  await page.goto("/history");
  const historyItem = page
    .locator(".history-item")
    .filter({ hasText: scope.subjectName });
  await expect(historyItem).toHaveCount(1);
  await expect(historyItem).toContainText("预置练习册");
  await expect(historyItem).toContainText(`${total} / ${total} 正确`);
  await expect(historyItem).toContainText("已提交");

  await page
    .getByRole("navigation")
    .getByRole("link", { name: "预置练习册", exact: true })
    .click();
  await expect(page).toHaveURL(/\/preset-papers$/);
  await expect(
    page.locator(`#preset-filter-subject option[value="${scope.subjectId}"]`),
  ).toHaveCount(1);
  await page.locator("#preset-filter-subject").selectOption(scope.subjectId);
  const completedCard = page.locator(".preset-card").filter({ hasText: title });
  await expect(completedCard).toHaveCount(1);
  await expect(completedCard).toContainText(
    `已完成 · 最近成绩 ${total}/${total}（100%）`,
  );
  await expect(
    completedCard.getByRole("link", { name: "查看详情", exact: true }),
  ).toBeVisible();
});



