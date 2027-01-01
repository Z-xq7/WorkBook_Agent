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

test("student submits feedback, admin resolves it and student reads the result", async ({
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
  const subjectName = `反馈课程-${suffix}`;
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: { code: `e2e-feedback-${suffix}`, name: subjectName, sort_order: 0 },
  });
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: { subject_id: subjectId, code: "loops", name: "循环结构", sort_order: 0 },
  });
  const chapterId = (await chapter.json()).id as string;
  const kpOneCode = `loops.fb.one.${suffix}`;
  const kpTwoCode = `loops.fb.two.${suffix}`;
  const kpOne = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: chapterId,
      code: kpOneCode,
      name: `反馈循环一-${suffix}`,
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 0,
    },
  });
  const kpTwo = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: chapterId,
      code: kpTwoCode,
      name: `反馈循环二-${suffix}`,
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 1,
    },
  });
  const kpOneId = (await kpOne.json()).id as string;
  const kpTwoId = (await kpTwo.json()).id as string;

  const studentLogin = await request.post("/api/v1/auth/login", {
    data: {
      login: "e2e.student@example.com",
      password: "E2E student password 2026",
    },
  });
  const studentHeaders = {
    Authorization: `Bearer ${(await studentLogin.json()).access_token}`,
  };
  const cleared = await request.post("/api/v1/me/feedbacks/read-all", {
    headers: studentHeaders,
  });
  expect(cleared.status(), await cleared.text()).toBe(200);
  const created = await request.post("/api/v1/generation-tasks", {
    headers: { ...studentHeaders, "Idempotency-Key": `e2e-feedback-${suffix}-task` },
    data: {
      subject_id: subjectId,
      knowledge_point_ids: [kpOneId],
      question_counts: { single_choice: 5 },
      difficulty: "basic",
      bloom_levels: ["understand"],
    },
  });
  expect(created.status(), await created.text()).toBe(202);
  const taskId = (await created.json()).task_id as string;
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
      throw new Error(`生成任务未成功：${String(task.error_message ?? task.status)}`);
    }
    await page.waitForTimeout(250);
  }
  expect(exerciseId).not.toBe("");

  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill("e2e.student@example.com");
  await page.getByLabel("密码").fill("E2E student password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);

  // 作答页当前题卡提交第一条反馈
  await page.goto(`/exercises/${exerciseId}`);
  await expect(
    page.getByRole("heading", { name: "第 1 题", exact: true }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "反馈" }).click();
  const exerciseFeedback = page.locator(".exercise-question .question-feedback");
  await expect(exerciseFeedback).toContainText("发现题目有问题？");
  await exerciseFeedback
    .locator("label.question-feedback__type")
    .filter({ hasText: "答案错误" })
    .click();
  await exerciseFeedback
    .locator("textarea")
    .fill("答案疑似有误，请核对");
  await exerciseFeedback.getByRole("button", { name: "提交反馈" }).click();
  await expect(exerciseFeedback).toContainText("反馈已提交，等待管理员处理");
  await expect(exerciseFeedback).toContainText("本题已提交的反馈");
  await expect(
    exerciseFeedback.locator(".question-feedback__item").filter({ hasText: "答案错误" }),
  ).toContainText("待处理");

  // 提交整卷，在结果页第一题提交第二条反馈
  await page.getByRole("button", { name: "提交整卷" }).click();
  const unfinishedDialog = page.getByRole("alertdialog", { name: "仍有题目未作答" });
  if (await unfinishedDialog.isVisible()) {
    await unfinishedDialog.getByRole("button", { name: "仍要提交" }).click();
  }
  await expect(page).toHaveURL(new RegExp(`/exercises/${exerciseId}/result`));
  const firstResult = page.locator(".result-item").first();
  await expect(firstResult).toBeVisible();
  await firstResult.locator(".result-item__toggle").click();
  const resultFeedback = firstResult.locator(".question-feedback");
  await resultFeedback.locator(".question-feedback__toggle").click();
  await expect(resultFeedback).toContainText("答案错误");
  await resultFeedback
    .locator("label.question-feedback__type")
    .filter({ hasText: "知识点标记有误" })
    .click();
  await resultFeedback
    .locator("textarea")
    .fill("主考点应为第二个考点");
  await resultFeedback.getByRole("button", { name: "提交反馈" }).click();
  await expect(resultFeedback).toContainText("反馈已提交，等待管理员处理");
  await expect(resultFeedback.locator(".question-feedback__item")).toHaveCount(2);

  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await expectNoHorizontalOverflow(page);
    await expect(resultFeedback).toBeVisible();
  }
  await page.setViewportSize({ width: 1366, height: 900 });

  // 切换管理员账号，进入复核池处理反馈
  await page.locator(".sidebar-user__avatar").click();
  await page.locator(".user-menu").getByRole("menuitem", { name: "退出登录" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.getByLabel("学号 / 邮箱").fill("e2e.admin@example.com");
  await page.getByLabel("密码").fill("E2E admin password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await page.goto("/admin/review");
  await page.getByRole("tab", { name: /复核池/ }).click();
  await page.locator(".review-filters select").first().selectOption({
    label: subjectName,
  });
  await page.getByRole("button", { name: "筛选题目" }).click();

  const row = page
    .locator(".review-table tbody tr")
    .filter({ hasText: kpOneCode })
    .first();
  await expect(row).toBeVisible();
  await expect(row).toContainText("待处理反馈 2");
  await row.click();

  const drawer = page.locator(".review-detail");
  await expect(drawer).toContainText("待处理 2 · 已采纳 0 · 不采纳 0");
  const knowledgeItem = drawer
    .locator(".review-feedback__item")
    .filter({ hasText: "知识点标记有误" });
  await expect(knowledgeItem).toContainText("主考点应为第二个考点");
  await knowledgeItem
    .locator('input[aria-label="反馈处理说明 知识点标记有误"]')
    .fill("已调整主考点");
  await knowledgeItem.getByRole("button", { name: "采纳并改知识体系" }).click();

  const knowledgeDialog = page.locator(".knowledge-edit-dialog");
  await expect(knowledgeDialog).toContainText("调整题目考点");
  await knowledgeDialog
    .locator('select[name="primary-knowledge-point"]')
    .selectOption(kpTwoId);
  await knowledgeDialog
    .locator("label.preset-check")
    .filter({ hasText: kpTwoCode })
    .locator("input")
    .check();
  await knowledgeDialog.getByRole("button", { name: "保存考点并采纳" }).click();
  await expect(knowledgeDialog).toBeHidden();
  await expect(knowledgeItem).toContainText("已调整考点");
  await expect(knowledgeItem).toContainText("已调整主考点");
  await expect(drawer).toContainText("待处理 1 · 已采纳 1 · 不采纳 0");

  const answerItem = drawer
    .locator(".review-feedback__item")
    .filter({ hasText: "答案错误" });
  await answerItem
    .locator('input[aria-label="反馈处理说明 答案错误"]')
    .fill("题干已明确无需修改");
  await answerItem.getByRole("button", { name: "不采纳" }).click();
  const rejectDialog = page.getByRole("alertdialog", {
    name: "确定不采纳这条反馈吗？",
  });
  await expect(rejectDialog).toContainText("不采纳后该反馈标记为未采纳");
  await rejectDialog.getByRole("button", { name: "不采纳" }).click();
  await expect(rejectDialog).toHaveCount(0);
  await expect(page.locator(".review-layout--detail")).toHaveCount(0);

  // 学生首页通知 + 我的反馈页
  await page.locator(".sidebar-user__avatar").click();
  await page.locator(".user-menu").getByRole("menuitem", { name: "退出登录" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.getByLabel("学号 / 邮箱").fill("e2e.student@example.com");
  await page.getByLabel("密码").fill("E2E student password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  const notice = page.locator(".home-feedback-notice");
  await expect(notice).toBeVisible();
  await expect(notice).toContainText("2 条未读");
  await expect(notice).toContainText("已调整考点");
  await expect(notice).toContainText("不采纳");
  await notice.getByRole("button", { name: "全部标为已读" }).click();
  await expect(notice).toBeHidden();

  await page.goto("/feedback");
  await expect(page.getByRole("heading", { name: "我的反馈" })).toBeVisible();
  const feedbackItems = page.locator(".feedback-item");
  await expect(feedbackItems.first()).toBeVisible();
  await expect(page.locator(".feedback-list")).toContainText("已调整考点");
  await expect(page.locator(".feedback-list")).toContainText("已调整主考点");
  await expect(page.locator(".feedback-list")).toContainText("不采纳");
  await expect(page.locator(".feedback-list")).toContainText("题干已明确无需修改");
  await expect(page.locator(".feedback-item--unread")).toHaveCount(0);

  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await expectNoHorizontalOverflow(page);
    await expect(feedbackItems.first()).toBeVisible();
  }
  await page.setViewportSize({ width: 1366, height: 900 });
});
