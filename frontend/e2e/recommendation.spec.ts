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

function seedRecommendationScenario(payload: object): void {
  const script = [
    "import asyncio, json, os, uuid, asyncpg",
    "async def main():",
    "    data = json.loads(os.environ['RECOMMENDATION_SCENARIO'])",
    "    url = os.environ['DATABASE_URL'].replace('postgresql+asyncpg://', 'postgresql://', 1)",
    "    connection = await asyncpg.connect(url)",
    "    try:",
    "        user_id = await connection.fetchval(\"SELECT id FROM users WHERE login=$1\", data['login'])",
    "        for item in data['masteries']:",
    "            await connection.execute(\"INSERT INTO masteries (id,user_id,knowledge_point_id,bloom_level,value,window_rate,version,updated_at) VALUES ($1,$2,$3::uuid,'understand',$4::numeric,0,1,now()) ON CONFLICT (user_id,knowledge_point_id,bloom_level) DO UPDATE SET value=EXCLUDED.value\", uuid.uuid4(), user_id, item['point_id'], str(item['value']))",
    "        for item in data['answers']:",
    "            for question_id in item['question_ids']:",
    "                await connection.execute(\"UPDATE answer_records SET is_correct=false, attribution=NULL, created_at=now() WHERE user_id=$1 AND question_id=$2::uuid\", user_id, question_id)",
    "            if item.get('attribution'):",
    "                await connection.execute(\"UPDATE answer_records SET attribution=$2::jsonb WHERE user_id=$1 AND question_id=$3::uuid\", user_id, json.dumps(item['attribution'], ensure_ascii=False), item['question_ids'][0])",
    "    finally:",
    "        await connection.close()",
    "asyncio.run(main())",
  ].join("\n");
  execFileSync(python, ["-c", script], {
    cwd: backendRoot,
    env: {
      ...process.env,
      DATABASE_URL: testDatabaseUrl(),
      RECOMMENDATION_SCENARIO: JSON.stringify(payload),
    },
    encoding: "utf8",
  });
}

async function createPoint(
  request: APIRequestContext,
  headers: Record<string, string>,
  subjectId: string,
  chapterId: string,
  code: string,
  name: string,
  sortOrder: number,
): Promise<string> {
  const response = await request.post(
    "/api/v1/admin/knowledge/knowledge-points",
    {
      headers,
      data: {
        subject_id: subjectId,
        chapter_id: chapterId,
        code,
        name,
        reference_difficulty: "basic",
        bloom_levels: ["understand"],
        sort_order: sortOrder,
      },
    },
  );
  expect(response.status()).toBe(201);
  return (await response.json()).id as string;
}

async function seedWrongAnswer(
  request: APIRequestContext,
  headers: Record<string, string>,
  subjectId: string,
  pointId: string,
  suffix: string,
  index: number,
): Promise<string[]> {
  const created = await request.post("/api/v1/generation-tasks", {
    headers: {
      ...headers,
      "Idempotency-Key": `e2e-rec-${suffix}-seed-${index}`,
    },
    data: {
      subject_id: subjectId,
      knowledge_point_ids: [pointId],
      question_counts: { single_choice: 5 },
      difficulty: "basic",
      bloom_levels: ["understand"],
    },
  });
  expect(created.status()).toBe(202);
  const taskId = (await created.json()).task_id as string;
  let exerciseId = "";
  for (let attempt = 0; attempt < 120; attempt += 1) {
    const task = await (
      await request.get(`/api/v1/generation-tasks/${taskId}`, { headers })
    ).json();
    if (task.status === "succeeded") {
      exerciseId = task.exercise_id as string;
      break;
    }
    if (task.status === "failed" || task.status === "partially_succeeded") {
      break;
    }
    await new Promise((resolveDelay) => setTimeout(resolveDelay, 250));
  }
  expect(exerciseId).not.toBe("");
  const detail = await (
    await request.get(`/api/v1/exercises/${exerciseId}`, { headers })
  ).json();
  const questionIds = (detail.items as { question_id: string }[]).map(
    (item) => item.question_id,
  );
  expect(questionIds).toHaveLength(5);
  const submitted = await request.post(
    `/api/v1/exercises/${exerciseId}/submit`,
    {
      headers: {
        ...headers,
        "Idempotency-Key": `e2e-rec-${suffix}-submit-${index}`,
      },
      data: { answers: [] },
    },
  );
  expect(submitted.status()).toBe(200);
  return questionIds;
}

async function loginStudent(page: Page, login: string, password: string) {
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(login);
  await page.getByLabel("密码").fill(password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
}

test("student views ranked weak points with three paths and generates a 10-question recommendation exercise", async ({
  page,
  request,
}) => {
  test.setTimeout(120_000);
  const suffix =
    Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const login = `e2e.recommendation.${suffix}@example.com`;
  const password = "E2E recommendation password 2026";
  createStudentAccount(login, password);

  const adminLogin = await request.post("/api/v1/auth/login", {
    data: admin,
  });
  expect(adminLogin.status()).toBe(200);
  const adminHeaders = {
    Authorization: `Bearer ${(await adminLogin.json()).access_token as string}`,
  };
  const subjectName = `推荐课程-${suffix}`;
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: { code: `e2e-rec-${suffix}`, name: subjectName, sort_order: 0 },
  });
  expect(subject.status()).toBe(201);
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      code: "recommendation",
      name: "推荐章节",
      sort_order: 0,
    },
  });
  expect(chapter.status()).toBe(201);
  const chapterId = (await chapter.json()).id as string;

  const targetName = `目标前驱薄弱点-${suffix}`;
  const currentName = `当前薄弱点-${suffix}`;
  const consolidateName = `巩固考点-${suffix}`;
  const stableName = `稳定考点-${suffix}`;
  const prerequisiteName = `前驱基础-${suffix}`;
  const targetId = await createPoint(
    request,
    adminHeaders,
    subjectId,
    chapterId,
    `rec.target.${suffix}`,
    targetName,
    0,
  );
  const currentId = await createPoint(
    request,
    adminHeaders,
    subjectId,
    chapterId,
    `rec.current.${suffix}`,
    currentName,
    1,
  );
  const consolidateId = await createPoint(
    request,
    adminHeaders,
    subjectId,
    chapterId,
    `rec.consolidate.${suffix}`,
    consolidateName,
    2,
  );
  const stableId = await createPoint(
    request,
    adminHeaders,
    subjectId,
    chapterId,
    `rec.stable.${suffix}`,
    stableName,
    3,
  );
  const prerequisiteId = await createPoint(
    request,
    adminHeaders,
    subjectId,
    chapterId,
    `rec.prereq.${suffix}`,
    prerequisiteName,
    4,
  );

  const studentLogin = await request.post("/api/v1/auth/login", {
    data: { login, password },
  });
  expect(studentLogin.status()).toBe(200);
  const studentHeaders = {
    Authorization: `Bearer ${(await studentLogin.json()).access_token as string}`,
  };
  const targetQuestionIds = await seedWrongAnswer(
    request,
    studentHeaders,
    subjectId,
    targetId,
    suffix,
    0,
  );
  const currentQuestionIds = await seedWrongAnswer(
    request,
    studentHeaders,
    subjectId,
    currentId,
    suffix,
    1,
  );
  const consolidateQuestionIds = await seedWrongAnswer(
    request,
    studentHeaders,
    subjectId,
    consolidateId,
    suffix,
    2,
  );
  const savedReason = `当前考点掌握度为 28%，前驱「${prerequisiteName}」仅 25%，建议先补前驱。`;
  seedRecommendationScenario({
    login,
    masteries: [
      { point_id: targetId, value: 0.28 },
      { point_id: currentId, value: 0.42 },
      { point_id: consolidateId, value: 0.6 },
      { point_id: stableId, value: 0.9 },
      { point_id: prerequisiteId, value: 0.75 },
    ],
    answers: [
      {
        question_ids: targetQuestionIds,
        attribution: {
          current_kp_id: targetId,
          bloom_level: "understand",
          conclusion: "prerequisite_weak",
          suspect_kp_id: prerequisiteId,
          reason: savedReason,
        },
      },
      { question_ids: currentQuestionIds, attribution: null },
      { question_ids: consolidateQuestionIds, attribution: null },
    ],
  });

  await loginStudent(page, login, password);
  const mainNav = page.getByRole("navigation", { name: "主导航" });
  await expect(
    mainNav.getByRole("link", { name: "薄弱点推荐" }),
  ).toHaveCount(0);
  await expect(
    mainNav.getByRole("link", { name: "个人设置" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "查看薄弱点推荐" }).click();
  await expect(page).toHaveURL(/\/recommendations$/);
  await expect(
    page.getByRole("heading", { name: "薄弱点推荐" }),
  ).toBeVisible();

  const cards = page.locator(".recommendation-card");
  await expect(cards).toHaveCount(3);
  await expect(cards.nth(0)).toContainText(targetName);
  await expect(cards.nth(1)).toContainText(currentName);
  await expect(cards.nth(2)).toContainText(consolidateName);
  await expect(page.locator(".recommendation-list")).not.toContainText(
    stableName,
  );

  const cardTarget = cards.nth(0);
  await expect(cardTarget.locator(".recommendation-rank")).toHaveText("#1");
  await expect(cardTarget.locator(".recommendation-metrics")).toContainText(
    "理解",
  );
  await expect(cardTarget.locator(".recommendation-metrics")).toContainText(
    "近 14 天正确率 0%（5 次作答）",
  );
  await expect(cardTarget.locator(".recommendation-reason")).toContainText(
    savedReason,
  );
  const targetPrerequisite = cardTarget.locator(
    '.recommendation-path[aria-label="补前驱路径"]',
  );
  await expect(targetPrerequisite).toContainText("推荐路径");
  await expect(targetPrerequisite).toContainText(savedReason);
  await expect(targetPrerequisite).toContainText(
    "含单选 4、多选 2、判断 2、填空 1、代码填空 1",
  );
  await expect(
    targetPrerequisite.getByRole("button", { name: "生成 10 道专项练习" }),
  ).toBeEnabled();
  const targetConsolidate = cardTarget.locator(
    '.recommendation-path[aria-label="巩固路径"]',
  );
  await expect(targetConsolidate).toContainText("不适用");
  await expect(targetConsolidate).toContainText(
    `「${targetName}」理解层掌握度 0.28 低于 0.60，应先补强再巩固。`,
  );
  await expect(
    targetConsolidate.getByRole("button", { name: "生成 10 道专项练习" }),
  ).toBeDisabled();

  const cardCurrent = cards.nth(1);
  await expect(cardCurrent.locator(".recommendation-card__head")).toContainText(
    "推荐 攻当前",
  );
  const currentPrerequisite = cardCurrent.locator(
    '.recommendation-path[aria-label="补前驱路径"]',
  );
  await expect(currentPrerequisite).toContainText("不适用");
  await expect(currentPrerequisite).toContainText(
    "暂未发现同层前驱归因证据，不需要先补前驱。",
  );
  await expect(currentPrerequisite.getByRole("button")).toBeDisabled();
  const currentPath = cardCurrent.locator(
    '.recommendation-path[aria-label="攻当前路径"]',
  );
  await expect(currentPath).toContainText("推荐路径");
  await expect(currentPath).toContainText(
    `「${currentName}」理解层掌握度 0.42，低于 0.60 干预阈值，建议集中攻当前考点。`,
  );
  await expect(currentPath.getByRole("button")).toBeEnabled();

  const cardConsolidate = cards.nth(2);
  await expect(
    cardConsolidate.locator(".recommendation-card__head"),
  ).toContainText("推荐 巩固");
  const consolidatePath = cardConsolidate.locator(
    '.recommendation-path[aria-label="巩固路径"]',
  );
  await expect(consolidatePath).toContainText("推荐路径");
  await expect(consolidatePath).toContainText(
    `「${consolidateName}」理解层掌握度 0.60 已不低于 0.60，但近 14 天正确率仅 0%（5 次作答），建议巩固。`,
  );
  await expect(consolidatePath.getByRole("button")).toBeEnabled();
  const consolidateCurrent = cardConsolidate.locator(
    '.recommendation-path[aria-label="攻当前路径"]',
  );
  await expect(consolidateCurrent).toContainText(
    `「${consolidateName}」理解层掌握度 0.60，不低于 0.60 干预阈值，无需集中攻当前考点。`,
  );
  await expect(consolidateCurrent.getByRole("button")).toBeDisabled();

  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 812 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }
  await page.setViewportSize({ width: 1280, height: 720 });

  const startResponsePromise = page.waitForResponse(
    (response) =>
      response
        .url()
        .endsWith(`/api/v1/recommendations/${targetId}/start`) &&
      response.request().method() === "POST",
  );
  await targetPrerequisite
    .getByRole("button", { name: "生成 10 道专项练习" })
    .click();
  const startResponse = await startResponsePromise;
  expect(startResponse.status()).toBe(202);
  expect(startResponse.request().postDataJSON()).toEqual({
    path: "prerequisite",
  });
  expect(startResponse.request().headers()["idempotency-key"]).toMatch(
    /^[A-Za-z0-9_-]{16,64}$/,
  );
  const started = (await startResponse.json()) as { task_id: string };
  await expect(page).toHaveURL(
    new RegExp(`/generate\\?task=${started.task_id}$`),
  );

  // 确定性假模型对同题型会生成高度相似的题面，语义查重可能按竞争时序拒绝少量重复题；
  // 下面通过任务接口核对目标题量恒为 10 且成功与拒绝数之和恰好为 10，并验证五种题型均出现。
  await expect(
    page.getByRole("heading", { name: /生成完成|部分题目已就绪/ }),
  ).toBeVisible({ timeout: 30_000 });
  const countText = (
    await page.locator(".generation-progress-count strong").innerText()
  ).trim();
  const countMatch = /^(\d+)\s*\/\s*10$/.exec(countText);
  expect(countMatch).not.toBeNull();
  const succeeded = Number(countMatch![1]);
  const taskResponse = await request.get(
    `/api/v1/generation-tasks/${started.task_id}`,
    { headers: studentHeaders },
  );
  expect(taskResponse.status()).toBe(200);
  const task = (await taskResponse.json()) as {
    status: string;
    target: number;
    succeeded: number;
    failed: number;
  };
  expect(task.target).toBe(10);
  expect(task.succeeded).toBe(succeeded);
  expect(task.failed).toBe(10 - succeeded);
  expect(task.succeeded + task.failed).toBe(10);
  expect(task.status).toBe(
    succeeded === 10 ? "succeeded" : "partially_succeeded",
  );
  expect(succeeded).toBeGreaterThanOrEqual(5);
  await expect(page.locator(".ready-question")).toHaveCount(succeeded);
  const readyList = page.locator(".ready-question-list");
  for (const label of ["单选题", "多选题", "判断题", "填空题", "代码填空题"]) {
    await expect(readyList).toContainText(label);
  }

  await page.goto("/history");
  const recommendationItem = page
    .locator(".history-item")
    .filter({ hasText: "薄弱点推荐" })
    .first();
  await expect(recommendationItem).toContainText(subjectName);
});
