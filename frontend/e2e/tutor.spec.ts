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

test("student uses progressive hints before submit and full explanation with follow-up after submit", async ({
  page,
  request,
}) => {
  const suffix = Date.now().toString(36);
  const adminLogin = await request.post("/api/v1/auth/login", {
    data: { login: "e2e.admin@example.com", password: "E2E admin password 2026" },
  });
  const adminHeaders = {
    Authorization: `Bearer ${(await adminLogin.json()).access_token}`,
  };
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: {
      code: `e2e-tutor-${suffix}`,
      name: `题内提示课程-${suffix}`,
      sort_order: 0,
    },
  });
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
  const point = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: (await chapter.json()).id,
      code: `loops.tutor.${suffix}`,
      name: `提示循环-${suffix}`,
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 0,
    },
  });
  const studentLogin = await request.post("/api/v1/auth/login", {
    data: {
      login: "e2e.student@example.com",
      password: "E2E student password 2026",
    },
  });
  const headers = {
    Authorization: `Bearer ${(await studentLogin.json()).access_token}`,
  };
  const created = await request.post("/api/v1/generation-tasks", {
    headers: { ...headers, "Idempotency-Key": `e2e-tutor-${suffix}-task` },
    data: {
      subject_id: subjectId,
      knowledge_point_ids: [(await point.json()).id],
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
      await request.get(`/api/v1/generation-tasks/${taskId}`, { headers })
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

  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill("e2e.student@example.com");
  await page.getByLabel("密码").fill("E2E student password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto(`/exercises/${exerciseId}`);
  await expect(
    page.getByRole("heading", { name: "第 1 题", exact: true }),
  ).toBeVisible();

  await page.getByRole("tab", { name: "提示" }).click();
  const panel = page.locator(".question-tutor__panel");
  await expect(panel).toContainText("渐进提示（未提交）");
  await expect(panel).toContainText(
    "未提交练习仅提供渐进提示，不展示答案与解析。",
  );

  await page.getByRole("button", { name: "获取 L1 提示" }).click();
  await expect(panel).toContainText("L1 方向引导");
  await expect(panel).toContainText("方向引导（L1）");
  await expect(panel).not.toContainText("【参考答案】");
  await expect(panel).not.toContainText("【解析】");

  await page.getByRole("button", { name: "继续获取 L2 提示" }).click();
  await expect(panel).toContainText("L2 关键步骤");
  await expect(panel).toContainText("关键步骤（L2）");
  await expect(panel).not.toContainText("【参考答案】");

  await page.getByRole("button", { name: "继续获取 L3 提示" }).click();
  await expect(panel).toContainText("L3 具体线索");
  await expect(panel).toContainText("具体线索（L3）");
  await expect(panel).toContainText("该题三级提示已全部解锁。");
  await expect(panel).toContainText(/剩余\s*7\/10\s*次/);
  await expect(panel).not.toContainText("【参考答案】");
  await expect(panel).not.toContainText("【解析】");

  await panel.getByLabel("追问内容").fill("这一步为什么");
  await panel.getByRole("button", { name: "发送追问" }).click();
  await expect(panel).toContainText("问：这一步为什么");
  await expect(panel).toContainText(/答：\s*追问提示：/);
  await expect(panel).toContainText("本题追问 1/5 轮");
  await expect(panel).toContainText(/剩余\s*6\/10\s*次/);
  await expect(panel).not.toContainText("【参考答案】");
  await expect(panel).not.toContainText("【解析】");

  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await expectNoHorizontalOverflow(page);
    await expect(panel).toBeVisible();
  }
  await page.setViewportSize({ width: 1366, height: 900 });

  await page.getByRole("button", { name: "提交整卷" }).click();
  const unfinishedDialog = page.getByRole("alertdialog", { name: "仍有题目未作答" });
  if (await unfinishedDialog.isVisible()) {
    await unfinishedDialog.getByRole("button", { name: "仍要提交" }).click();
  }
  await expect(page).toHaveURL(new RegExp(`/exercises/${exerciseId}/result`));
  const firstResult = page.locator(".result-item").first();
  await expect(firstResult).toBeVisible();
  // 结果页逐题列表默认收起，先展开第一题再操作题内讲解。
  await firstResult.locator(".result-item__toggle").click();

  const resultToggle = firstResult.locator(".question-tutor__toggle");
  const resultPanel = firstResult.locator(".question-tutor__panel");
  await resultToggle.click();
  await expect(resultPanel).toContainText("完整讲解（已提交）");
  await resultPanel.getByRole("button", { name: "查看完整讲解" }).click();
  await expect(resultPanel).toContainText("完整讲解：");
  await expect(resultPanel).toContainText("解析：");
  await expect(resultPanel).not.toContainText("查看完整讲解");
  await expect(resultPanel).toContainText(/剩余\s*5\/10\s*次/);

  await resultPanel.getByLabel("追问内容").fill("再讲一遍这一步");
  await resultPanel.getByRole("button", { name: "发送追问" }).click();
  await expect(resultPanel).toContainText("问：再讲一遍这一步");
  await expect(resultPanel).toContainText(/答：\s*追问讲解：/);
  await expect(resultPanel).toContainText("本题追问 2/5 轮");
  await expect(resultPanel).toContainText(/剩余\s*4\/10\s*次/);

  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await expectNoHorizontalOverflow(page);
    await expect(resultPanel).toBeVisible();
  }
  await page.setViewportSize({ width: 1366, height: 900 });
});
