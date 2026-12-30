import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";
import type { APIRequestContext } from "@playwright/test";

const frontendRoot = resolve(fileURLToPath(new URL("..", import.meta.url)));
const repositoryRoot = resolve(frontendRoot, "..");
const python = resolve(repositoryRoot, ".venv", "Scripts", "python.exe");

function testDatabaseUrl(): string {
  const content = readFileSync(
    resolve(repositoryRoot, ".local", "env.local"),
    "utf8",
  );
  const match = /^TEST_DATABASE_URL=(.*)$/m.exec(content);
  if (!match?.[1]) throw new Error("TEST_DATABASE_URL 未配置");
  return match[1].trim();
}

function makePendingPlanDueToday(wrongId: string): void {
  const script = [
    "import asyncio, os, asyncpg",
    "async def main():",
    "    url = os.environ['DATABASE_URL'].replace('postgresql+asyncpg://', 'postgresql://', 1)",
    "    connection = await asyncpg.connect(url)",
    "    try:",
    "        await connection.execute(\"UPDATE review_plans SET due_date=(CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Shanghai')::date WHERE wrong_question_id=$1::uuid AND status='pending'\", os.environ['WRONG_ID'])",
    "    finally:",
    "        await connection.close()",
    "asyncio.run(main())",
  ].join("\n");
  execFileSync(python, ["-c", script], {
    env: {
      ...process.env,
      DATABASE_URL: testDatabaseUrl(),
      WRONG_ID: wrongId,
    },
    encoding: "utf8",
  });
}

async function createWrongQuestion(
  request: APIRequestContext,
): Promise<{ stem: string; wrongId: string; correctKey: string }> {
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const adminLogin = await request.post("/api/v1/auth/login", {
    data: { login: "e2e.admin@example.com", password: "E2E admin password 2026" },
  });
  const adminHeaders = {
    Authorization: `Bearer ${(await adminLogin.json()).access_token as string}`,
  };
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: {
      code: `e2e-wrong-${suffix}`,
      name: `错题复习课程-${suffix}`,
      sort_order: 0,
    },
  });
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      code: "wrong-review",
      name: "错题复习章节",
      sort_order: 0,
    },
  });
  const point = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: (await chapter.json()).id,
      code: `wrong.review.${suffix}`,
      name: `错题复习考点-${suffix}`,
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 0,
    },
  });
  const studentLogin = await request.post("/api/v1/auth/login", {
    data: { login: "e2e.student@example.com", password: "E2E student password 2026" },
  });
  const studentHeaders = {
    Authorization: `Bearer ${(await studentLogin.json()).access_token as string}`,
  };
  const created = await request.post("/api/v1/generation-tasks", {
    headers: {
      ...studentHeaders,
      "Idempotency-Key": `e2e-wrong-${suffix}-task`,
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
  let exerciseId = "";
  for (let attempt = 0; attempt < 120; attempt += 1) {
    const task = await (
      await request.get(`/api/v1/generation-tasks/${taskId}`, {
        headers: studentHeaders,
      })
    ).json();
    if (task.status === "succeeded") {
      exerciseId = task.exercise_id;
      break;
    }
    await new Promise((resolveDelay) => setTimeout(resolveDelay, 250));
  }
  expect(exerciseId).not.toBe("");
  const detail = await request.get(`/api/v1/exercises/${exerciseId}`, {
    headers: studentHeaders,
  });
  const item = (await detail.json()).items[0] as {
    question_id: string;
    stem: string;
  };
  const submitted = await request.post(`/api/v1/exercises/${exerciseId}/submit`, {
    headers: {
      ...studentHeaders,
      "Idempotency-Key": `e2e-wrong-${suffix}-submit`,
    },
    data: { answers: [] },
  });
  expect(submitted.status()).toBe(200);
  const wrongPage = await request.get("/api/v1/wrong-questions?size=100", {
    headers: studentHeaders,
  });
  const wrong = (await wrongPage.json()).items.find(
    (value: { question_id: string }) => value.question_id === item.question_id,
  ) as {
    id: string;
    correct_answer: { correct_keys: string[] };
  };
  expect(wrong).toBeTruthy();
  return {
    stem: item.stem,
    wrongId: wrong.id,
    correctKey: wrong.correct_answer.correct_keys[0]!,
  };
}

test("学生筛选错题、修改错因、收藏并在两轮复习后掌握和移除", async ({
  page,
  request,
}) => {
  const { stem, wrongId, correctKey } = await createWrongQuestion(request);
  makePendingPlanDueToday(wrongId);

  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill("e2e.student@example.com");
  await page.getByLabel("密码").fill("E2E student password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto("/wrong");
  await expect(page.getByRole("heading", { name: "错题复习" })).toBeVisible();

  const search = page.getByLabel("搜索错题");
  if (!(await search.isVisible())) {
    await page.getByRole("button", { name: "筛选错题", exact: true }).click();
  }
  await search.fill(stem);
  await page.getByRole("button", { name: "筛选错题" }).click();
  const wrongCard = page.locator(".wrong-card").filter({ hasText: stem }).first();
  await expect(wrongCard).toBeVisible();
  await wrongCard
    .getByLabel("修改错因")
    .selectOption("method");
  await expect(page.getByText("错因标签已更新")).toBeVisible();
  await wrongCard.getByRole("button", { name: "收藏", exact: true }).click();
  await expect(page.getByText("已收藏该错题")).toBeVisible();

  await page.reload();
  if (!(await search.isVisible())) {
    await page.getByRole("button", { name: "筛选错题", exact: true }).click();
  }
  await search.fill(stem);
  await page.getByRole("button", { name: "筛选错题" }).click();
  const persistedCard = page.locator(".wrong-card").filter({ hasText: stem }).first();
  await expect(persistedCard.getByLabel("修改错因")).toHaveValue("method");
  await expect(persistedCard.getByRole("button", { name: "取消收藏" })).toBeVisible();

  await page.locator("#today-review-tab").click();
  let reviewCard = page.locator(".wrong-card").filter({ hasText: stem }).first();
  await expect(reviewCard).toBeVisible();
  await reviewCard
    .locator(".exercise-option")
    .filter({ hasText: new RegExp(`^${correctKey}`) })
    .locator("input")
    .check();
  await reviewCard.getByRole("button", { name: "提交复习" }).click();
  await expect(reviewCard.locator(".review-result")).toContainText("回答正确");
  await expect(reviewCard.locator(".review-result")).toContainText(correctKey);
  await expect(reviewCard.locator(".review-result")).toContainText("掌握度变化");
  await expect(reviewCard.locator(".review-result")).toContainText("下一轮复习");

  makePendingPlanDueToday(wrongId);
  await page.reload();
  await page.locator("#today-review-tab").click();
  reviewCard = page.locator(".wrong-card").filter({ hasText: stem }).first();
  await expect(reviewCard).toBeVisible();
  await reviewCard
    .locator(".exercise-option")
    .filter({ hasText: new RegExp(`^${correctKey}`) })
    .locator("input")
    .check();
  await reviewCard.getByRole("button", { name: "提交复习" }).click();
  await expect(reviewCard.locator(".review-result")).toContainText(
    "已掌握，已移出错题本",
  );

  await page.locator("#wrong-tab").click();
  if (!(await page.getByLabel("搜索错题").isVisible())) {
    await page.getByRole("button", { name: "筛选错题", exact: true }).click();
  }
  await page.getByLabel("错题状态").selectOption("mastered");
  await page.getByLabel("搜索错题").fill(stem);
  await page.getByRole("button", { name: "筛选错题" }).click();
  const masteredCard = page.locator(".wrong-card").filter({ hasText: stem }).first();
  await expect(masteredCard).toContainText("已掌握");
  await masteredCard.getByRole("button", { name: "移出错题本" }).click();
  await page
    .getByRole("alertdialog", { name: "移出错题本？" })
    .getByRole("button", { name: "移出错题本" })
    .click();
  await expect(page.getByText("已从错题本移除")).toBeVisible();

  await page.reload();
  if (!(await page.getByLabel("搜索错题").isVisible())) {
    await page.getByRole("button", { name: "筛选错题", exact: true }).click();
  }
  await page.getByLabel("错题状态").selectOption("removed");
  await page.getByLabel("搜索错题").fill(stem);
  await page.getByRole("button", { name: "筛选错题" }).click();
  await expect(page.locator(".wrong-card").filter({ hasText: stem })).toContainText("已移除");

  await page.setViewportSize({ width: 375, height: 812 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "../.local/visual-review/wrong-review-375.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 320, height: 800 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});
