import { expect, test } from "@playwright/test";
import type { APIRequestContext, Page } from "@playwright/test";

const admin = {
  login: "e2e.admin@example.com",
  password: "E2E admin password 2026",
};
const student = {
  login: "e2e.student@example.com",
  password: "E2E student password 2026",
};

async function loginStudent(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(student.login);
  await page.getByLabel("密码").fill(student.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
}

async function selectGenerationPoint(page: Page, pointName: string): Promise<void> {
  const input = page
    .locator(".generation-point-option")
    .filter({ hasText: pointName })
    .locator('input[type="checkbox"]');
  if (!(await input.isVisible())) {
    await page
      .locator(".generation-chapter")
      .filter({ hasText: pointName })
      .locator(".generation-chapter__head > button")
      .click();
  }
  await input.check();
}

async function createGenerationScope(request: APIRequestContext): Promise<{
  subjectId: string;
  pointName: string;
}> {
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const pointName = `循环中断-${suffix}`;
  const adminLogin = await request.post("/api/v1/auth/login", {
    data: admin,
  });
  expect(adminLogin.status()).toBe(200);
  const adminHeaders = {
    Authorization: `Bearer ${(await adminLogin.json()).access_token as string}`,
  };
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: {
      code: `e2e-gen-${suffix}`,
      name: `端到端出题-${suffix}`,
      sort_order: 0,
    },
  });
  expect(subject.status()).toBe(201);
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      code: "loops",
      name: "循环结构",
      sort_order: 0,
    },
  });
  expect(chapter.status()).toBe(201);
  const point = await request.post(
    "/api/v1/admin/knowledge/knowledge-points",
    {
      headers: adminHeaders,
      data: {
        subject_id: subjectId,
        chapter_id: (await chapter.json()).id,
        code: `loops.break.${suffix}`,
        name: pointName,
        reference_difficulty: "basic",
        bloom_levels: ["understand", "apply"],
        sort_order: 0,
      },
    },
  );
  expect(point.status()).toBe(201);
  return { subjectId, pointName };
}

test("student creates, watches and reopens a generated exercise", async ({
  page,
  request,
}) => {
  const { subjectId, pointName } = await createGenerationScope(request);

  await loginStudent(page);
  await page.goto("/generate");
  await expect(page.getByRole("heading", { name: "智能出题" })).toBeVisible();
  await page.getByLabel("课程").selectOption(subjectId);
  await selectGenerationPoint(page, pointName);
  await page.locator('input[name="count-single_choice"]').fill("5");
  await expect(page.getByTestId("generation-count-summary")).toContainText("合计 5 题");

  const createResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/generation-tasks") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "确认配置并生成" }).click();
  const created = await createResponse;
  expect(created.status()).toBe(202);
  const taskId = (await created.json()).task_id as string;
  await expect(page).toHaveURL(new RegExp(`task=${taskId}`));
  await expect(
    page.getByRole("heading", { name: "生成完成" }),
  ).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".ready-question")).toHaveCount(5);
  await expect(page.locator(".ready-question__option")).toHaveCount(20);
  const stem = await page.locator(".ready-question h3").first().textContent();
  expect(stem).toBeTruthy();
  expect(await page.locator(".ready-question").first().textContent()).not.toContain(
    "正确答案",
  );

  await page.setViewportSize({ width: 1366, height: 768 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "../.local/visual-review/generation-1366.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 375, height: 812 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "../.local/visual-review/generation-375.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 320, height: 800 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);

  await page.reload();
  await expect(page.getByRole("heading", { name: "生成完成" })).toBeVisible();
  await expect(page.locator(".ready-question h3").first()).toHaveText(stem ?? "");
});

test("student can cancel a pending generation without leaving a partial exercise", async ({
  page,
  request,
}) => {
  await loginStudent(page);
  const { subjectId, pointName } = await createGenerationScope(request);
  const created = {
    task_id: "task-pending-e2e",
    exercise_id: "exercise-pending-e2e",
    status: "pending",
    queued: true,
    queue_position: 1,
  };
  await page.route("**/api/v1/generation-tasks", async (route) => {
    if (route.request().method() === "POST") {
      await route.fulfill({ status: 202, json: created });
    } else {
      await route.fallback();
    }
  });
  await page.route("**/api/v1/generation-tasks/task-pending-e2e/stream", (route) =>
    route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      body:
        "event: stage_changed\n" +
        'data: {"task_id":"task-pending-e2e","stage":"retrieving","target":1,"succeeded":0,"failed":0,"timestamp":"2026-12-15T00:00:00Z"}\n\n',
    }),
  );
  await page.route("**/api/v1/generation-tasks/task-pending-e2e", async (route) => {
    if (route.request().method() === "DELETE") {
      await route.fulfill({
        status: 200,
        json: {
          ...created,
          status: "cancelled",
          stage: "retrieving",
          target: 1,
          succeeded: 0,
          failed: 0,
          finished_at: "2026-12-15T00:00:01Z",
        },
      });
    } else {
      await route.fulfill({
        status: 200,
        json: {
          task_id: created.task_id,
          exercise_id: created.exercise_id,
          task_type: "generate",
          status: "pending",
          stage: "retrieving",
          target: 1,
          succeeded: 0,
          failed: 0,
          result: null,
          error_code: null,
          error_message: null,
          model: "deepseek-flash",
          tokens_in: 0,
          tokens_out: 0,
          cached_tokens_in: 0,
          cost_yuan: 0,
          attempts: 0,
          created_at: "2026-12-15T00:00:00Z",
          started_at: null,
          finished_at: null,
        },
      });
    }
  });
  await page.route("**/api/v1/exercises/exercise-pending-e2e", (route) =>
    route.fulfill({
      status: 200,
      json: {
        id: "exercise-pending-e2e",
        subject: { id: "subject", code: "python", name: "Python 程序设计" },
        source: "generation",
        status: "abandoned",
        total_count: 0,
        started_at: "2026-12-15T00:00:00Z",
        submitted_at: null,
        items: [],
      },
    }),
  );

  await page.goto("/generate");
  await expect(page.locator(".generation-point-option")).not.toHaveCount(0);
  await page.getByLabel("课程").selectOption(subjectId);
  await selectGenerationPoint(page, pointName);
  await page.getByRole("button", { name: "确认配置并生成" }).click();
  await expect(page).toHaveURL(/task=task-pending-e2e/);
  await expect(page.getByRole("heading", { name: "等待 Worker 领取" })).toBeVisible();
  await page.getByTestId("cancel-generation").click();
  await page
    .getByRole("alertdialog", { name: "取消本次生成？" })
    .getByRole("button", { name: "取消任务" })
    .click();

  await expect(page.getByRole("heading", { name: "任务已取消" })).toBeVisible();
  await expect(page.locator(".ready-question")).toHaveCount(0);
  await expect(page.getByText("题目通过校验后会出现在这里")).toBeVisible();
});
