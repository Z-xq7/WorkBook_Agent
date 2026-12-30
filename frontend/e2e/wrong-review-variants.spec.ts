import { expect, test } from "@playwright/test";
import type { APIRequestContext } from "@playwright/test";

async function createWrongQuestion(
  request: APIRequestContext,
): Promise<{ stem: string; taskHeaders: Record<string, string> }> {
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
      code: `e2e-variant-${suffix}`,
      name: `变式课程-${suffix}`,
      sort_order: 0,
    },
  });
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      code: "variant",
      name: "变式章节",
      sort_order: 0,
    },
  });
  const point = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: (await chapter.json()).id,
      code: `variant.break.${suffix}`,
      name: `变式考点-${suffix}`,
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
      "Idempotency-Key": `e2e-variant-${suffix}-task`,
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
      "Idempotency-Key": `e2e-variant-${suffix}-submit`,
    },
    data: { answers: [] },
  });
  expect(submitted.status()).toBe(200);
  const wrongPage = await request.get("/api/v1/wrong-questions?size=100", {
    headers: studentHeaders,
  });
  const wrong = (await wrongPage.json()).items.find(
    (value: { question_id: string }) => value.question_id === item.question_id,
  ) as { id: string } | undefined;
  expect(wrong).toBeTruthy();
  return {
    stem: item.stem,
    taskHeaders: studentHeaders,
  };
}

test("学生按方法错因生成两道变式并刷新复用同一任务", async ({
  page,
  request,
}) => {
  const { stem, taskHeaders } = await createWrongQuestion(request);

  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill("e2e.student@example.com");
  await page.getByLabel("密码").fill("E2E student password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto("/wrong");
  if (!(await page.getByLabel("搜索错题").isVisible())) {
    await page.getByRole("button", { name: "筛选错题", exact: true }).click();
  }
  await page.getByLabel("搜索错题").fill(stem);
  await page.getByRole("button", { name: "筛选错题" }).click();
  const wrongCard = page.locator(".wrong-card").filter({ hasText: stem }).first();
  await expect(wrongCard).toBeVisible();
  await wrongCard.getByRole("button", { name: "生成变式练习" }).click();

  const dialog = page.getByRole("dialog", { name: "生成变式练习" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button", { name: "生成变式练习" })).toBeDisabled();
  await dialog.getByLabel("变式错因").selectOption("method");
  await expect(dialog.getByLabel("变式数量")).toHaveValue("2");

  await page.setViewportSize({ width: 375, height: 812 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "../.local/visual-review/variant-dialog-375.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 1280, height: 900 });

  const createResponse = page.waitForResponse(
    (response) =>
      response.url().includes("/variants") &&
      response.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "生成变式练习" }).click();
  const created = await createResponse;
  expect(created.status()).toBe(202);
  const taskId = (await created.json()).task_id as string;
  await expect(page).toHaveURL(new RegExp(`/generate\\?task=${taskId}`));
  await expect(page.getByRole("heading", { name: "生成完成" })).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.locator(".ready-question")).toHaveCount(2);
  await expect(page.locator(".ready-question-card")).toContainText("单选题");
  await expect(page.locator(".ready-question-card")).not.toContainText(
    "correct_keys",
  );

  const task = await (
    await request.get(`/api/v1/generation-tasks/${taskId}`, {
      headers: taskHeaders,
    })
  ).json();
  expect(task.task_type).toBe("variant");
  expect(task.target).toBe(2);
  expect(task.succeeded).toBe(2);

  await page.reload();
  await expect(page.getByRole("heading", { name: "生成完成" })).toBeVisible();
  await expect(page.locator(".ready-question")).toHaveCount(2);
  await page.getByRole("link", { name: "开始作答" }).click();
  await expect(page).toHaveURL(/\/exercises\//);
  await expect(
    page.getByRole("heading", { name: "第 1 题", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".exercise-question")).not.toContainText("正确答案");
  await expect(page.locator(".exercise-question")).not.toContainText("答案解析");

  await page.goto("/history");
  await expect(
    page.locator(".history-item").filter({ hasText: "错题变式" }).first(),
  ).toBeVisible();

  await page.setViewportSize({ width: 320, height: 800 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});
