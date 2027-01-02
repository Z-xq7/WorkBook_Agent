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
const SUBJECT_CODE = "a-assistant-e2e";
const SUBJECT_NAME = "助手 E2E 课程";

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
  expect(response.status(), await response.text()).toBe(200);
  return {
    Authorization: `Bearer ${(await response.json()).access_token as string}`,
  };
}

interface AssistantScope {
  subjectId: string;
  pointIds: string[];
}

async function ensureKnowledgeScope(
  request: APIRequestContext,
  headers: Record<string, string>,
  suffix: string,
): Promise<AssistantScope & { pointNames: [string, string] }> {
  const treeResponse = await request.get(
    "/api/v1/kp/tree?include_inactive=false",
    { headers },
  );
  expect(treeResponse.status(), await treeResponse.text()).toBe(200);
  const subjects = ((await treeResponse.json()).subjects ?? []) as {
    id: string;
    code: string;
  }[];
  let subjectId = subjects.find((item) => item.code === SUBJECT_CODE)?.id;
  if (!subjectId) {
    const subject = await request.post("/api/v1/admin/knowledge/subjects", {
      headers,
      data: { code: SUBJECT_CODE, name: SUBJECT_NAME, sort_order: 0 },
    });
    expect(subject.status(), await subject.text()).toBe(201);
    subjectId = (await subject.json()).id as string;
  }

  // 每次运行创建独立的章节与考点，避免复用历史已发布题目触发重复校验。
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers,
    data: {
      subject_id: subjectId,
      code: `loops.0${suffix}`,
      name: `循环结构 ${suffix}`,
      sort_order: 0,
    },
  });
  expect(chapter.status(), await chapter.text()).toBe(201);
  const chapterId = (await chapter.json()).id as string;

  const pointNames: [string, string] = [
    `助手循环${suffix}`,
    `助手分支${suffix}`,
  ];
  const pointIds: string[] = [];
  for (const [index, entry] of [
    { code: `loops.0${suffix}.for`, name: pointNames[0] },
    { code: `loops.0${suffix}.while`, name: pointNames[1] },
  ].entries()) {
    const point = await request.post(
      "/api/v1/admin/knowledge/knowledge-points",
      {
        headers,
        data: {
          subject_id: subjectId,
          chapter_id: chapterId,
          code: entry.code,
          name: entry.name,
          reference_difficulty: "basic",
          bloom_levels: ["understand"],
          sort_order: index,
        },
      },
    );
    expect(point.status(), await point.text()).toBe(201);
    pointIds.push((await point.json()).id as string);
  }
  return { subjectId, pointIds, pointNames };
}

async function waitForTaskSucceeded(
  request: APIRequestContext,
  headers: Record<string, string>,
  taskId: string,
  page: Page,
): Promise<void> {
  for (let attempt = 0; attempt < 200; attempt += 1) {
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
  suffix: string,
): Promise<string[]> {
  const queue = await request.get(
    `/api/v1/admin/review-queue?queue=pending&subject_id=${subjectId}&size=100`,
    { headers },
  );
  expect(queue.status(), await queue.text()).toBe(200);
  const allItems = (await queue.json()).items as {
    id: string;
    version: number;
    stem?: string;
  }[];
  const items = allItems
    .filter((item) => typeof item.stem === "string" && item.stem.includes(suffix))
    .map((item) => ({ id: item.id, version: item.version }));
  expect(items).toHaveLength(expectedCount);
  const resolved = await request.post("/api/v1/admin/review/resolve", {
    headers,
    data: { action: "publish", items },
  });
  expect(resolved.status(), await resolved.text()).toBe(200);
  expect((await resolved.json()).resolved).toHaveLength(expectedCount);
  return items.map((item) => item.id);
}

async function waitIdle(page: Page): Promise<void> {
  await expect(page.locator(".assistant-send")).toHaveText("发送", {
    timeout: 20_000,
  });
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

test("AI 学习助手端到端：工具卡、讲解提示、确认卡、历史会话与模型设置", async ({
  page,
  request,
}) => {
  test.setTimeout(300_000);
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const studentLogin = `e2e.assistant.${suffix}@example.com`;
  const studentPassword = "E2E assistant password 2026";
  createStudentAccount(studentLogin, studentPassword);

  const adminHeaders = await loginApi(request, admin.login, admin.password);
  const scope = await ensureKnowledgeScope(request, adminHeaders, suffix);
  const studentHeaders = await loginApi(request, studentLogin, studentPassword);
  const created = await request.post("/api/v1/generation-tasks", {
    headers: {
      ...studentHeaders,
      "Idempotency-Key": `e2e-assistant-gen-${suffix}`,
    },
    data: {
      subject_id: scope.subjectId,
      knowledge_point_ids: scope.pointIds,
      question_counts: { single_choice: 8 },
      difficulty: "basic",
      bloom_levels: ["understand"],
    },
  });
  expect(created.status(), await created.text()).toBe(202);
  const createdBody = await created.json();
  await waitForTaskSucceeded(
    request,
    studentHeaders,
    createdBody.task_id as string,
    page,
  );
  // 放弃初始生成练习以释放进行中作用域，同时保持全部题目未作答，便于验证“方向提示”。
  const abandoned = await request.post(
    `/api/v1/exercises/${encodeURIComponent(createdBody.exercise_id as string)}/abandon`,
    { headers: studentHeaders },
  );
  expect(abandoned.status(), await abandoned.text()).toBe(200);
  await publishQuestions(request, adminHeaders, scope.subjectId, 8, suffix);

  await page.goto("/login");
  await page.locator("#login").fill(studentLogin);
  await page.locator("#password").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page
    .getByRole("navigation", { name: "主导航" })
    .getByRole("link", { name: "学习助手" })
    .click();
  await expect(page).toHaveURL(/\/assistant$/);
  await expect(page.locator(".assistant-model-line")).toHaveCount(0);
  await expect(page.getByText("可以这样问")).toBeVisible();
  const chatTextAtStart = await page.locator(".assistant-chat").innerText();
  expect(chatTextAtStart).not.toMatch(/费用|价格|付费|免费|余额/);

  // 第 1 轮：学情查询（只读工具）
  await page
    .getByRole("button", { name: "查一下我的学情", exact: true })
    .click();
  await expect(page.locator("#assistant-input")).toHaveValue("查一下我的学情");
  await page.locator(".assistant-send").click();
  await expect(page.getByText("学情摘要", { exact: true })).toBeVisible();
  await waitIdle(page);
  // 学情卡片位于 AI 回复文本之后、复制/重新生成/模型时间操作条之上。
  const firstTurn = page.locator(".assistant-turn-content").first();
  const cardBox = await firstTurn.locator(".assistant-card--learning").boundingBox();
  const firstActionsBox = await firstTurn.locator(".assistant-msg-actions").boundingBox();
  expect(cardBox).not.toBeNull();
  expect(firstActionsBox).not.toBeNull();
  expect(cardBox!.y + cardBox!.height).toBeLessThanOrEqual(firstActionsBox!.y + 1);

  // 第 2 轮：搜题（只读工具，题卡不展示答案与解析）
  await page.locator("#assistant-input").fill("帮我找一下循环的题");
  await page.locator(".assistant-send").click();
  await expect(page.getByText("题目检索", { exact: true })).toBeVisible();
  await waitIdle(page);
  const searchText = await page.locator(".assistant-chat").innerText();
  expect(searchText).not.toContain("correct_keys");
  expect(searchText).not.toContain("依据确定性教学规则");
  const explainButton = page
    .getByRole("button", { name: "让助手讲解", exact: true })
    .first();
  await expect(explainButton).toBeVisible();

  // 第 3 轮：点击“让助手讲解”，未作答题只给方向提示
  await explainButton.click();
  await expect(page.getByText("方向提示", { exact: true })).toBeVisible();
  await expect(
    page.getByText("该题尚未作答，仅提供方向提示，不展示答案。"),
  ).toBeVisible();
  await waitIdle(page);
  const hintText = await page.locator(".assistant-chat").innerText();
  expect(hintText).not.toContain("依据确定性教学规则");
  expect(hintText).not.toContain("correct_keys");

  // 第 4 轮：组卷导出（需确认；显示范围、格式与当前生效模型）
  await page
    .locator("#assistant-input")
    .fill("帮我组卷导出练习册，6 道，只要 Word");
  await page.locator(".assistant-send").click();
  await expect(page.getByText("等待确认", { exact: true })).toBeVisible();
  await expect(page.getByText("组卷并导出练习册", { exact: true })).toBeVisible();
  await expect(page.getByText("导出格式：Word（.docx）")).toBeVisible();
  await expect(
    page.getByText("组卷与导出不调用模型", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "确认执行", exact: true })
    .click();
  await expect(
    page.getByText("已组卷并创建导出任务", { exact: true }),
  ).toBeVisible({ timeout: 20_000 });
  await expect(
    page.getByRole("link", { name: "查看导出记录", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "进入练习", exact: true }).first(),
  ).toBeVisible();
  await waitIdle(page);

  // 第 5 轮：生成练习（需确认；结果卡展示任务与练习链接）
  await page
    .locator("#assistant-input")
    .fill(`生成 5 道关于${scope.pointNames[0]}的练习题`);
  await page.locator(".assistant-send").click();
  await expect(page.getByText("生成 5 道练习题", { exact: true })).toBeVisible();
  await page
    .getByRole("button", { name: "确认执行", exact: true })
    .click();
  await expect(page.getByText("已创建生成任务", { exact: true })).toBeVisible({
    timeout: 20_000,
  });
  await expect(
    page.getByRole("link", { name: "查看生成进度", exact: true }).last(),
  ).toBeVisible();
  await waitIdle(page);
  // 默认单会话上限 50 轮：第 5 轮后会话仍可继续提问，不再提前结束
  await expect(page.locator(".assistant-turn")).toHaveText("第 5 / 50 轮");
  await expect(page.locator(".assistant-ended-note")).toHaveCount(0);
  await expect(page.locator(".assistant-turn-limit")).toHaveCount(0);
  await expect(page.locator("#assistant-input")).toBeEnabled();

  // 结果卡可跳转到导出记录
  await page
    .getByRole("link", { name: "查看导出记录", exact: true })
    .click();
  await expect(page).toHaveURL(/\/workbooks$/);
  await expect(
    page.getByRole("heading", { name: "导出记录", exact: true }),
  ).toBeVisible();

  // 新建任务、回看历史与行内确认删除旧会话
  await page.goto("/assistant");
  await expect(page.locator(".assistant-turn")).toHaveText("第 5 / 50 轮");
  await page.locator(".assistant-new-btn").click();
  await expect(page.locator(".assistant-chat__title-wrap h2")).toHaveText(
    "新会话",
  );
  await page.locator("#assistant-input").fill("帮我找一下循环的题");
  await page.locator(".assistant-send").click();
  await expect(page.getByText("题目检索", { exact: true })).toBeVisible();
  await waitIdle(page);

  await page.reload();
  await expect(page.locator(".assistant-chat__title-wrap h2")).toHaveText(
    "帮我找一下循环的题",
  );
  await expect(page.locator(".assistant-conv-item")).toHaveCount(2);
  await expect(page.getByText("题目检索", { exact: true })).toBeVisible();
  const oldConversation = page
    .locator(".assistant-conv-item")
    .filter({ hasText: "查一下我的学情" });
  await oldConversation.hover();
  await oldConversation.locator(".assistant-conv-delete").click();
  await oldConversation
    .getByRole("button", { name: "确认删除", exact: true })
    .click();
  await expect(page.locator(".assistant-conv-item")).toHaveCount(1);
  await expect(page.locator(".assistant-chat__title-wrap h2")).toHaveText(
    "帮我找一下循环的题",
  );

  // 模型设置：添加多个 API 配置、用途分配、密钥不回显、测试连接、删除与跨页来源提示
  await page.goto("/settings/model");
  await expect(
    page.getByRole("heading", { name: "模型设置", exact: true }),
  ).toBeVisible();
  const settingsText = await page.locator("body").innerText();
  expect(settingsText).not.toMatch(/费用|价格|付费|免费|余额/);
  await expect(page.locator(".model-library-empty")).toBeVisible();
  await expect(page.locator(".model-library-count")).toHaveText("0 / 10");

  await page.getByRole("button", { name: "添加模型", exact: true }).click();
  await page.locator("#model-config-name").fill("E2E 生成模型");
  await page.locator("#model-config-base").fill("https://api.example.com/v1");
  await page.locator("#model-config-model").fill("e2e-gen-model");
  await page.locator("#model-config-key").fill("sk-e2e-gen-secret");
  await page
    .locator(".model-config-form")
    .getByRole("button", { name: "保存模型", exact: true })
    .click();
  await expect(page.locator(".model-library-count")).toHaveText("1 / 10");
  await expect(page.locator(".model-settings__page-status")).toContainText("已添加模型配置");

  await page.getByRole("button", { name: "添加模型", exact: true }).click();
  await page.locator("#model-config-name").fill("E2E 助手模型");
  await page.locator("#model-config-base").fill("https://api.example.com/v1");
  await page.locator("#model-config-model").fill("e2e-assistant-model");
  await page.locator("#model-config-key").fill("sk-e2e-assistant-secret");
  await page
    .locator(".model-config-form")
    .getByRole("button", { name: "保存模型", exact: true })
    .click();
  await expect(page.locator(".model-library-count")).toHaveText("2 / 10");
  await expect(page.locator(".model-config-card")).toHaveCount(2);

  const generationCard = page
    .locator(".model-config-card")
    .filter({ hasText: "E2E 生成模型" });
  const assistantCard = page
    .locator(".model-config-card")
    .filter({ hasText: "E2E 助手模型" });
  await expect(generationCard).toContainText("已保存（不回显）");
  await expect(generationCard.locator(".model-config-card__meta")).toContainText(
    "尚未测试",
  );
  await assistantCard.getByRole("button", { name: "测试连接", exact: true }).click();
  await expect(assistantCard).toContainText(
    "连接成功（模型 e2e-assistant-model，0 毫秒）",
  );
  await expect(assistantCard.locator(".model-config-card__meta")).not.toContainText(
    "尚未测试",
  );

  // 用途分配：题目生成与学习助手分别指向不同模型
  const generationValue = await page
    .locator("#model-assign-generation option")
    .filter({ hasText: "E2E 生成模型" })
    .getAttribute("value");
  const assistantValue = await page
    .locator("#model-assign-assistant option")
    .filter({ hasText: "E2E 助手模型" })
    .getAttribute("value");
  expect(generationValue).toBeTruthy();
  expect(assistantValue).toBeTruthy();
  await page.locator("#model-assign-generation").selectOption(generationValue!);
  await expect(
    page.locator(".model-assignment-row").filter({ hasText: "题目生成模型" }),
  ).toContainText("当前模型：自定义模型 E2E 生成模型（e2e-gen-model）");
  await expect(
    page.locator(".model-assignment-row").filter({ hasText: "题目生成模型" }),
  ).toContainText("已保存");
  await page.locator("#model-assign-assistant").selectOption(assistantValue!);
  await expect(
    page.locator(".model-assignment-row").filter({ hasText: "学习助手模型" }),
  ).toContainText("当前模型：自定义模型 E2E 助手模型（e2e-assistant-model）");
  await expect(generationCard.locator(".model-config-tag")).toHaveText("题目生成");
  await expect(assistantCard.locator(".model-config-tag")).toHaveText("学习助手");

  const bodyAfterSave = await page.locator("body").innerText();
  expect(bodyAfterSave).not.toContain("sk-e2e-gen-secret");
  expect(bodyAfterSave).not.toContain("sk-e2e-assistant-secret");

  await page.goto("/assistant");
  await expect(page.locator(".assistant-model-line")).toHaveCount(0);
  await expect(page.locator(".assistant-model-btn")).toContainText("e2e-assistant-model");
  await expectNoHorizontalOverflow(page, "AI 助手页");
  await page.goto("/generate");
  await expect(page.locator(".model-source-notice")).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "智能出题", exact: true }),
  ).toBeVisible();
  await page.goto("/workbook/new");
  await expect(page.locator(".workbook-offline-badge")).toHaveCount(0);

  await page.goto("/settings/model");
  await expect(
    page.getByRole("heading", { name: "模型设置", exact: true }),
  ).toBeVisible();
  await expectNoHorizontalOverflow(page, "模型设置页");
  await page.locator("#model-assign-generation").selectOption("");
  await expect(
    page.locator(".model-assignment-row").filter({ hasText: "题目生成模型" }),
  ).toContainText("当前模型：平台默认模型 deepseek-flash");
  await page.locator("#model-assign-assistant").selectOption("");
  await expect(
    page.locator(".model-assignment-row").filter({ hasText: "学习助手模型" }),
  ).toContainText("当前模型：平台默认模型 deepseek-flash");

  // 删除模型配置：行内二次确认后列表与计数同步收敛
  const assistantCardAgain = page
    .locator(".model-config-card")
    .filter({ hasText: "E2E 助手模型" });
  await assistantCardAgain.getByRole("button", { name: "删除", exact: true }).click();
  await expect(assistantCardAgain.locator(".model-config-confirm")).toContainText(
    "确认删除「E2E 助手模型」？",
  );
  await assistantCardAgain
    .locator(".model-config-confirm")
    .getByRole("button", { name: "确认删除", exact: true })
    .click();
  await expect(page.locator(".model-library-count")).toHaveText("1 / 10");
  const generationCardAgain = page
    .locator(".model-config-card")
    .filter({ hasText: "E2E 生成模型" });
  await generationCardAgain.getByRole("button", { name: "删除", exact: true }).click();
  await generationCardAgain
    .locator(".model-config-confirm")
    .getByRole("button", { name: "确认删除", exact: true })
    .click();
  await expect(page.locator(".model-library-count")).toHaveText("0 / 10");
  await expect(page.locator(".model-library-empty")).toBeVisible();
  await expect(page.locator(".model-settings__page-status")).toContainText("已删除模型配置");

  await page.goto("/generate");
  await expect(page.locator(".model-source-notice")).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "智能出题", exact: true }),
  ).toBeVisible();
  await page.goto("/assistant");
  await expect(page.locator(".assistant-model-line")).toHaveCount(0);
});


test("AI 学习助手生成一周学习计划卡片", async ({ page }) => {
  const suffix = Date.now().toString(36);
  const studentLogin = `e2e-plan-${suffix}@example.com`;
  const studentPassword = "E2E plan password 2026";
  createStudentAccount(studentLogin, studentPassword);

  await page.goto("/login");
  await page.locator("#login").fill(studentLogin);
  await page.locator("#password").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto("/assistant");
  await expect(
    page.getByRole("button", { name: "制定一周学习计划", exact: true }),
  ).toBeVisible();

  await page
    .getByRole("button", { name: "制定一周学习计划", exact: true })
    .click();
  await expect(page.locator("#assistant-input")).toHaveValue("帮我制定一周学习计划");
  await page.locator(".assistant-send").click();
  const planCard = page.locator(".assistant-card--plan");
  await expect(planCard).toBeVisible({ timeout: 15000 });
  await expect(planCard).toContainText("学习计划");
  await expect(planCard).toContainText("今天");
  await expect(planCard).toContainText("第 7 天");
  await expect(planCard).toContainText("本周复盘");
});

test("AI 学习助手直接文本回复并渲染 Markdown", async ({ page }) => {
  const suffix = Date.now().toString(36);
  const studentLogin = `e2e-md-${suffix}@example.com`;
  const studentPassword = "E2E markdown password 2026";
  createStudentAccount(studentLogin, studentPassword);

  await page.goto("/login");
  await page.locator("#login").fill(studentLogin);
  await page.locator("#password").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto("/assistant");

  await page.locator("#assistant-input").fill("你可以帮我做什么");
  await page.locator(".assistant-send").click();

  const bubble = page.locator(".assistant-bubble--assistant").last();
  const markdown = bubble.locator(".assistant-md");
  await expect(markdown.locator("h2")).toHaveText("我可以帮你", {
    timeout: 15000,
  });
  await expect(markdown.locator("h3")).toHaveText("怎么开始");
  await expect(markdown.locator("ul li strong").first()).toHaveText("查询学习情况");
  await expect(markdown.locator("ol li")).toHaveCount(3);
  await expect(markdown.locator("code").first()).toHaveText("pdf");
  await expect(markdown).not.toContainText("## 我可以帮你");
  await expect(page.locator(".assistant-cards")).toHaveCount(0);
  await expect(page.locator(".assistant-card--refused")).toHaveCount(0);
});


test("AI 学习助手整屏布局、附件上传与模型选择", async ({ page }) => {
  const suffix = Date.now().toString(36);
  const studentLogin = `e2e-attach-${suffix}@example.com`;
  const studentPassword = "E2E attach password 2026";
  createStudentAccount(studentLogin, studentPassword);

  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/login");
  await page.locator("#login").fill(studentLogin);
  await page.locator("#password").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto("/assistant");

  // 整屏工作区：页面本身不出现纵向滚动条，输入区贴近视口底部。
  const layoutFits = await page.evaluate(
    () => document.documentElement.scrollHeight <= window.innerHeight + 1,
  );
  expect(layoutFits, "学习助手在 1366x900 下不应产生整页纵向滚动").toBe(true);
  const composerBox = await page.locator(".assistant-composer").boundingBox();
  expect(composerBox).not.toBeNull();
  expect((composerBox?.y ?? 0) + (composerBox?.height ?? 0)).toBeGreaterThan(
    900 - 70,
  );
  await expect(page.locator(".assistant-new-btn")).toHaveText("新建任务");

  // 模型选择器：未配置自定义模型时仅显示平台默认，并可跳转模型设置。
  await page.locator(".assistant-model-btn").click();
  const modelMenu = page.locator(".assistant-model-menu");
  await expect(modelMenu).toBeVisible();
  await expect(modelMenu.locator(".assistant-model-option")).toHaveCount(1);
  await expect(modelMenu).toContainText("平台默认");
  await expect(modelMenu).toContainText("配置自定义模型");
  await page.keyboard.press("Escape");

  // 上传文本附件：解析后显示文件条，随消息发送并落库展示。
  await page
    .locator('.assistant-composer input[type="file"]')
    .setInputFiles({
      name: "notes.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("for 循环按顺序遍历可迭代对象，range(3) 产生 0、1、2。", "utf8"),
    });
  await expect(page.locator(".assistant-attachment__name")).toHaveText("notes.txt");
  await page.locator("#assistant-input").fill("请参考附件总结这个知识点");
  await page.locator(".assistant-send").click();
  await waitIdle(page);
  await expect(page.locator(".assistant-attachment")).toHaveCount(0);
  await expect(
    page.locator(".assistant-bubble--user .assistant-bubble__file").first(),
  ).toContainText("notes.txt");

  await page.reload();
  await expect(
    page.locator(".assistant-bubble--user .assistant-bubble__file").first(),
  ).toContainText("notes.txt");
  await expect(
    page.locator(".assistant-bubble--user .assistant-bubble__text").first(),
  ).toHaveText("请参考附件总结这个知识点");

  await expectNoHorizontalOverflow(page, "学习助手");
});

test("AI 学习助手复制与重新生成回答", async ({ page }) => {
  const suffix = Date.now().toString(36);
  const studentLogin = `e2e-regen-${suffix}@example.com`;
  const studentPassword = "E2E regen password 2026";
  createStudentAccount(studentLogin, studentPassword);

  await page.goto("/login");
  await page.locator("#login").fill(studentLogin);
  await page.locator("#password").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto("/assistant");

  await page.locator("#assistant-input").fill("你可以帮我做什么");
  await page.locator(".assistant-send").click();
  // 点击发送后输入框立即清空，回复内容只出现在会话气泡中。
  await expect(page.locator("#assistant-input")).toHaveValue("");
  await expect(
    page.locator(".assistant-bubble--assistant .assistant-md h2"),
  ).toHaveText("我可以帮你", { timeout: 15_000 });
  await waitIdle(page);

  // 每条回答下方常显图标操作（不依赖悬停），并标注模型与回复时间。
  const actions = page.locator(".assistant-msg-actions").last();
  await expect(actions).toBeVisible();
  await expect(actions).toHaveCSS("opacity", "1");
  const meta = actions.locator(".assistant-msg-meta");
  await expect(meta.locator(".assistant-msg-meta__model")).toHaveText("deepseek-flash");
  await expect(meta.locator(".assistant-msg-meta__time")).toHaveText(/\d{2}:\d{2}/);
  await expect(meta).not.toContainText("·");
  const copyButton = actions.getByRole("button", { name: "复制回答", exact: true });
  await expect(copyButton.locator("svg")).toBeVisible();
  const regenerateButton = actions.getByRole("button", { name: "重新生成回答", exact: true });
  // 模型与时间紧跟在“重新生成”按钮右侧，并与按钮同一行中轴对齐。
  const regenBox = await regenerateButton.boundingBox();
  const metaBox = await meta.boundingBox();
  expect(regenBox).not.toBeNull();
  expect(metaBox).not.toBeNull();
  expect(metaBox!.x).toBeGreaterThanOrEqual(regenBox!.x + regenBox!.width - 1);
  expect(
    Math.abs(
      metaBox!.y + metaBox!.height / 2 - (regenBox!.y + regenBox!.height / 2),
    ),
  ).toBeLessThanOrEqual(4);
  await page.screenshot({
    path: "../.local/visual-review/assistant-actions-1366.png",
  });

  // 复制回答：异步剪贴板被拒时退回隐藏文本框，图标切换为已复制。
  await copyButton.click();
  await expect(
    actions.getByRole("button", { name: "已复制回答", exact: true }),
  ).toBeVisible();
  await expect(
    actions.locator(".assistant-msg-action--copied svg"),
  ).toBeVisible();

  // 重新生成：替换最后一条助手消息，不新增用户消息。
  await actions.getByRole("button", { name: "重新生成回答", exact: true }).click();
  await waitIdle(page);
  await expect(page.locator(".assistant-bubble--user")).toHaveCount(1);
  await expect(page.locator(".assistant-bubble--assistant")).toHaveCount(1);
  await expect(
    page.locator(".assistant-bubble--assistant .assistant-md h2"),
  ).toHaveText("我可以帮你");
  await page.reload();
  await expect(page.locator(".assistant-bubble--user")).toHaveCount(1);
  await expect(page.locator(".assistant-bubble--assistant")).toHaveCount(1);
  await expect(
    page.locator(".assistant-bubble--assistant .assistant-md h2"),
  ).toHaveText("我可以帮你");
  await expect(
    page.locator(".assistant-msg-note--interrupted, .assistant-msg-note--stopped"),
  ).toHaveCount(0);
});
