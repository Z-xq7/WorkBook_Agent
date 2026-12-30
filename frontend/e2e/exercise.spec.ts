import { expect, test } from "@playwright/test";

test("student answers, autosaves, refreshes, submits and reviews an exercise", async ({
  page,
  request,
}) => {
  const suffix = Date.now().toString(36);
  const adminLogin = await request.post("/api/v1/auth/login", {
    data: { login: "e2e.admin@example.com", password: "E2E admin password 2026" },
  });
  const adminHeaders = { Authorization: `Bearer ${(await adminLogin.json()).access_token}` };
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: { code: `e2e-answer-${suffix}`, name: `作答课程-${suffix}`, sort_order: 0 },
  });
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: { subject_id: subjectId, code: "loops", name: "循环结构", sort_order: 0 },
  });
  const point = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: (await chapter.json()).id,
      code: `loops.answer.${suffix}`,
      name: `作答循环-${suffix}`,
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 0,
    },
  });
  const studentLogin = await request.post("/api/v1/auth/login", {
    data: { login: "e2e.student@example.com", password: "E2E student password 2026" },
  });
  const headers = { Authorization: `Bearer ${(await studentLogin.json()).access_token}` };
  const created = await request.post("/api/v1/generation-tasks", {
    headers: { ...headers, "Idempotency-Key": `e2e-answer-${suffix}-task` },
    data: {
      subject_id: subjectId,
      knowledge_point_ids: [(await point.json()).id],
      question_counts: { single_choice: 5 },
      difficulty: "basic",
      bloom_levels: ["understand"],
    },
  });
  const taskId = (await created.json()).task_id as string;
  let exerciseId = "";
  for (let i = 0; i < 120; i += 1) {
    const task = await (await request.get(`/api/v1/generation-tasks/${taskId}`, { headers })).json();
    if (task.status === "succeeded") { exerciseId = task.exercise_id; break; }
    await page.waitForTimeout(250);
  }
  expect(exerciseId).not.toBe("");

  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill("e2e.student@example.com");
  await page.getByLabel("密码").fill("E2E student password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto(`/exercises/${exerciseId}`);
  await expect(page.getByRole("heading", { name: "第 1 题", exact: true })).toBeVisible();
  await page.locator(".exercise-option").first().click();
  await page.getByRole("button", { name: "标记疑难" }).click();
  await expect(page.getByText("草稿已保存")).toBeVisible();
  await page.reload();
  await expect(page.locator(".exercise-option").first()).toHaveClass(/selected/);
  await expect(page.getByRole("button", { name: "取消标记" })).toBeVisible();
  await page.getByRole("button", { name: "提交整卷" }).click();
  const confirmDialog = page.getByRole("alertdialog", { name: "仍有题目未作答" });
  await expect(confirmDialog).toContainText(
    "第 2、3、4、5 题尚未作答，提交后未作答题目按答错计分。",
  );
  await confirmDialog.getByRole("button", { name: "仍要提交" }).click();
  await expect(page).toHaveURL(new RegExp(`/exercises/${exerciseId}/result`));
  await expect(page.locator(".result-summary")).toContainText("1 / 5");
  await expect(page.locator(".mastery-changes")).toContainText("本次掌握度变化");
  await page.goto("/mastery");
  await expect(page.getByRole("heading", { name: "学情报告" })).toBeVisible();
  const masteryCard = page.locator(".mastery-card").filter({ hasText: `作答循环-${suffix}` });
  await expect(masteryCard).toBeVisible();
  await masteryCard.getByRole("button", { name: "查看历史" }).click();
  await expect(page.getByRole("dialog", { name: "掌握度历史" })).toContainText("→");
  await page.getByRole("button", { name: "关闭" }).click();
  await page.goto("/history");
  const historyItem = page
    .locator(".history-item")
    .filter({ hasText: `作答课程-${suffix}` });
  await expect(historyItem).toHaveCount(1);
  await expect(historyItem).toContainText("1 / 5");
});

