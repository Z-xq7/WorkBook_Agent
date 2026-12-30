import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  await expect
    .poll(() =>
      page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    )
    .toBe(true);
}

test("administrator views course question statistics and refreshes after feedback resolution", async ({
  page,
  request,
}) => {
  const suffix = Date.now().toString(36);
  const adminLogin = await request.post("/api/v1/auth/login", {
    data: {
      login: "e2e.admin@example.com",
      password: "E2E admin password 2026",
    },
  });
  const adminHeaders = {
    Authorization: `Bearer ${(await adminLogin.json()).access_token}`,
  };
  const subjectName = `统计课程-${suffix}`;
  const subjectResponse = await request.post(
    "/api/v1/admin/knowledge/subjects",
    {
      headers: adminHeaders,
      data: {
        code: `e2e-stats-${suffix}`,
        name: subjectName,
        sort_order: 0,
      },
    },
  );
  expect(
    subjectResponse.status(),
    await subjectResponse.text(),
  ).toBe(201);
  const subjectId = (await subjectResponse.json()).id as string;
  const chapterResponse = await request.post(
    "/api/v1/admin/knowledge/chapters",
    {
      headers: adminHeaders,
      data: {
        subject_id: subjectId,
        code: "basics",
        name: "基础语法",
        sort_order: 0,
      },
    },
  );
  expect(chapterResponse.status(), await chapterResponse.text()).toBe(201);
  const chapterId = (await chapterResponse.json()).id as string;
  const kpOneCode = `basics.one.${suffix}`;
  const kpTwoCode = `basics.two.${suffix}`;
  const kpOneResponse = await request.post(
    "/api/v1/admin/knowledge/knowledge-points",
    {
      headers: adminHeaders,
      data: {
        subject_id: subjectId,
        chapter_id: chapterId,
        code: kpOneCode,
        name: `统计考点一-${suffix}`,
        reference_difficulty: "basic",
        bloom_levels: ["understand", "apply"],
        sort_order: 0,
      },
    },
  );
  expect(kpOneResponse.status(), await kpOneResponse.text()).toBe(201);
  const kpOneId = (await kpOneResponse.json()).id as string;
  const kpTwoResponse = await request.post(
    "/api/v1/admin/knowledge/knowledge-points",
    {
      headers: adminHeaders,
      data: {
        subject_id: subjectId,
        chapter_id: chapterId,
        code: kpTwoCode,
        name: `统计考点二-${suffix}`,
        reference_difficulty: "basic",
        bloom_levels: ["understand"],
        sort_order: 1,
      },
    },
  );
  expect(kpTwoResponse.status(), await kpTwoResponse.text()).toBe(201);

  const studentLogin = await request.post("/api/v1/auth/login", {
    data: {
      login: "e2e.student@example.com",
      password: "E2E student password 2026",
    },
  });
  const studentHeaders = {
    Authorization: `Bearer ${(await studentLogin.json()).access_token}`,
  };
  const createdTask = await request.post("/api/v1/generation-tasks", {
    headers: {
      ...studentHeaders,
      "Idempotency-Key": `e2e-stats-${suffix}-task`,
    },
    data: {
      subject_id: subjectId,
      knowledge_point_ids: [kpOneId],
      question_counts: { single_choice: 5 },
      difficulty: "basic",
      bloom_levels: ["understand"],
    },
  });
  expect(createdTask.status(), await createdTask.text()).toBe(202);
  const taskId = (await createdTask.json()).task_id as string;
  let exerciseId = "";
  for (let i = 0; i < 120; i += 1) {
    const task = await (
      await request.get(`/api/v1/generation-tasks/${taskId}`, {
        headers: studentHeaders,
      })
    ).json();
    if (task.status === "succeeded") {
      exerciseId = task.exercise_id;
      break;
    }
    if (task.status === "failed" || task.status === "cancelled") {
      throw new Error(
        `生成任务未成功：${String(task.error_message ?? task.status)}`,
      );
    }
    await page.waitForTimeout(250);
  }
  expect(exerciseId).not.toBe("");

  const exerciseResponse = await request.get(
    `/api/v1/exercises/${exerciseId}`,
    { headers: studentHeaders },
  );
  expect(exerciseResponse.status(), await exerciseResponse.text()).toBe(200);
  const exercise = await exerciseResponse.json();
  const questionId = exercise.items[0].question_id as string;
  expect(questionId).toBeTruthy();

  const feedbackResponse = await request.post(
    `/api/v1/questions/${questionId}/feedback`,
    {
      headers: studentHeaders,
      data: {
        exercise_id: exerciseId,
        feedback_type: "wrong_answer",
        description: "E2E 统计反馈说明",
      },
    },
  );
  expect(feedbackResponse.status(), await feedbackResponse.text()).toBe(201);
  const feedbackId = (await feedbackResponse.json()).id as string;

  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill("e2e.admin@example.com");
  await page.getByLabel("密码").fill("E2E admin password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await page.getByRole("link", { name: "题库统计", exact: true }).click();
  await expect(page).toHaveURL(/\/admin\/question-stats$/);
  await expect(
    page.getByRole("heading", { name: "题库统计", exact: true }),
  ).toBeVisible();

  const subjectSelect = page.locator('select[aria-label="统计课程"]');
  await subjectSelect.selectOption({ label: subjectName });

  const kpiValues = page.locator(".stats-kpi__value");
  await expect(kpiValues).toHaveCount(4);
  await expect(kpiValues.nth(0)).toHaveText("5");
  await expect(kpiValues.nth(1)).toHaveText("5");
  await expect(kpiValues.nth(2)).toHaveText("1");
  await expect(kpiValues.nth(3)).toHaveText("1");

  const trendPanel = page.locator(".stats-trend");
  await expect(
    trendPanel.getByRole("heading", { name: "近 7 天趋势" }),
  ).toBeVisible();
  await expect(page.locator('[data-testid="stats-trend-summary"]')).toContainText(
    "本窗口新增 5 题",
  );
  await expect(page.locator(".stats-trend-chart")).toHaveCount(2);
  await expect(page.locator(".stats-gate")).toContainText("生成拦截分布");
  await page
    .locator(".stats-window-switch button")
    .filter({ hasText: "近 30 天" })
    .click();
  await expect(
    trendPanel.getByRole("heading", { name: "近 30 天趋势" }),
  ).toBeVisible();
  await page
    .locator(".stats-window-switch button")
    .filter({ hasText: "近 7 天" })
    .click();
  await expect(
    trendPanel.getByRole("heading", { name: "近 7 天趋势" }),
  ).toBeVisible();

  const difficultyPanel = page.locator(
    'section[aria-labelledby="stats-difficulty-title"]',
  );
  await expect(difficultyPanel).toContainText("基础");
  await expect(difficultyPanel).toContainText("5 题 · 100%");
  const sourcePanel = page.locator(
    'section[aria-labelledby="stats-source-title"]',
  );
  await expect(sourcePanel).toContainText("AI 生成");
  await expect(sourcePanel).toContainText("5 题 · 100%");
  const statusPanel = page.locator(
    'section[aria-labelledby="stats-status-title"]',
  );
  await expect(statusPanel).toContainText("全部未删除题目 5 道");
  await expect(statusPanel).toContainText("待公共化");
  await expect(statusPanel).toContainText("5 题 · 100%");

  const kpRows = page.locator(".stats-kp-row");
  await page.locator('input[name="stats-kp-only-with-questions"]').uncheck();
  await expect(kpRows).toHaveCount(2);
  await expect(kpRows.nth(0)).toContainText(kpOneCode);
  await expect(kpRows.nth(0)).toContainText("5 题");
  await expect(kpRows.nth(1)).toContainText(kpTwoCode);
  await expect(kpRows.nth(1)).toContainText("0 题");

  const topItems = page.locator(".stats-top-item");
  await expect(topItems).toHaveCount(1);
  await expect(topItems.first()).toContainText("单选题");
  await expect(topItems.first()).toContainText("待公共化");
  await expect(topItems.first()).toContainText("反馈 1 条");
  await expect(topItems.first()).toContainText("待处理 1 条");
  await expect(topItems.first()).toContainText("主要类型：答案错误");

  const resolved = await request.post(
    `/api/v1/admin/feedbacks/${feedbackId}/resolve`,
    {
      headers: adminHeaders,
      data: { action: "reject", note: "E2E 不采纳" },
    },
  );
  expect(resolved.status(), await resolved.text()).toBe(200);

  await page.getByRole("button", { name: "刷新统计" }).click();
  await expect(kpiValues.nth(0)).toHaveText("5");
  await expect(kpiValues.nth(1)).toHaveText("5");
  await expect(kpiValues.nth(2)).toHaveText("0");
  await expect(kpiValues.nth(3)).toHaveText("0");
  await expect(topItems).toHaveCount(1);
  await expect(topItems.first()).toContainText("待处理 0 条");

  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await expectNoHorizontalOverflow(page);
    await expect(
      page.getByRole("heading", { name: "题库统计", exact: true }),
    ).toBeVisible();
    await expect(kpiValues).toHaveCount(4);
  }
  await page.setViewportSize({ width: 1366, height: 900 });

  await page.locator(".stats-top-item__link").first().click();
  await expect(page).toHaveURL(/\/admin\/review\?question_id=/);
  await expect(page.locator(".review-pinned")).toContainText(
    "正在查看指定题目",
  );
  await expect(
    page.locator(".review-queue-card .workspace-section-heading h2"),
  ).toHaveText("指定题目");
  await page
    .locator(".review-pinned")
    .getByRole("button", { name: "返回队列" })
    .click();
  await expect(page.locator(".review-pinned")).toHaveCount(0);
  await expect(
    page.locator(".review-queue-card .workspace-section-heading h2"),
  ).toHaveText("待公共化题目");
});
