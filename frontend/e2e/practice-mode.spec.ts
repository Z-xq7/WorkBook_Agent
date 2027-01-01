import { expect, test } from "@playwright/test";

test("练习模式逐题判定解析、刷新恢复、考试模式切换与整卷提交", async ({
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
    data: { code: `e2e-practice-${suffix}`, name: `练习模式课程-${suffix}`, sort_order: 0 },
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
      code: `loops.practice.${suffix}`,
      name: `练习循环-${suffix}`,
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
    headers: { ...headers, "Idempotency-Key": `e2e-practice-${suffix}-task` },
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
    if (task.status === "succeeded") {
      exerciseId = task.exercise_id;
      break;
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
  await expect(page.getByRole("heading", { name: "第 1 题", exact: true })).toBeVisible();

  // 默认练习模式。
  const modeSwitch = page.locator(".exercise-mode-switch");
  await expect(modeSwitch.getByRole("button", { name: "练习模式" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  const checkButton = page.getByTestId("check-current");
  await expect(checkButton).toBeDisabled();

  // 进度轴：练习模式不显示计时与时钟图标，模式切换胶囊收缩为内容宽度，整条单行紧凑。
  const strip = page.locator(".exercise-progress-strip");
  await expect(strip.locator(".exercise-progress-strip__timer")).toHaveCount(0);
  await expect(strip.locator("svg")).toHaveCount(0);
  const stripMetrics = await strip.evaluate((element) => {
    const switchEl = element.querySelector<HTMLElement>(".exercise-mode-switch");
    const buttons = switchEl ? [...switchEl.querySelectorAll("button")] : [];
    const last = buttons[buttons.length - 1];
    return {
      height: Math.round(element.getBoundingClientRect().height),
      switchWidth: switchEl ? Math.round(switchEl.getBoundingClientRect().width) : -1,
      switchRightGap: switchEl && last
        ? Math.round(switchEl.getBoundingClientRect().right - last.getBoundingClientRect().right)
        : -1,
    };
  });
  expect(stripMetrics.height).toBeLessThanOrEqual(56);
  expect(stripMetrics.switchWidth).toBeLessThanOrEqual(180);
  expect(stripMetrics.switchRightGap).toBeLessThanOrEqual(6);
  // 顶栏上下不再留大块空白：标题行到进度轴、进度轴到题目卡各约 10px。
  const stripSpacing = await page.evaluate(() => {
    const title = document.querySelector<HTMLElement>(".workspace-title-row");
    const bar = document.querySelector<HTMLElement>(".exercise-progress-strip");
    const question = document.querySelector<HTMLElement>(".exercise-question");
    if (!title || !bar || !question) return null;
    const t = title.getBoundingClientRect();
    const s = bar.getBoundingClientRect();
    const q = question.getBoundingClientRect();
    return {
      above: Math.round(s.top - t.bottom),
      below: Math.round(q.top - s.bottom),
    };
  });
  expect(stripSpacing).not.toBeNull();
  expect(stripSpacing!.above).toBeGreaterThanOrEqual(6);
  expect(stripSpacing!.above).toBeLessThanOrEqual(12);
  expect(stripSpacing!.below).toBeGreaterThanOrEqual(6);
  expect(stripSpacing!.below).toBeLessThanOrEqual(12);

  // 第 1 题答对：提交本题后展示判定结果与解析入口，控件锁定，放弃禁用。
  await page.locator(".exercise-option").first().click();
  await expect(checkButton).toBeEnabled();
  await checkButton.click();
  const checkResult = page.locator(".exercise-check-result");
  await expect(checkResult).toContainText("回答正确");
  await expect(checkResult).toContainText("你的答案");
  await expect(checkResult).toContainText("正确答案");
  await expect(page.getByTestId("check-current")).toHaveCount(0);
  await expect(page.locator(".exercise-option input").first()).toBeDisabled();
  await expect(page.getByRole("button", { name: "放弃练习" })).toBeDisabled();
  await expect(page.getByText("已有单题判定记录，提交整卷后才能结束本次练习。")).toBeVisible();

  // 375px 下判定结果块无横向溢出。
  await page.setViewportSize({ width: 375, height: 900 });
  await page.waitForTimeout(300);
  const overflow = await page.evaluate(() => ({
    width: window.innerWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }));
  expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.width);
  await page.setViewportSize({ width: 1366, height: 900 });

  // 第 2 题答错：默认展开解析。
  await page.getByRole("button", { name: "下一题" }).click();
  await expect(page.getByRole("heading", { name: "第 2 题", exact: true })).toBeVisible();
  await page.locator(".exercise-option").nth(1).click();
  await page.getByTestId("check-current").click();
  await expect(page.locator(".exercise-check-result")).toContainText("回答错误");
  const analysisOpen = await page
    .locator(".exercise-check-result__analysis")
    .evaluate((element) => (element as HTMLDetailsElement).open);
  expect(analysisOpen).toBe(true);
  await expect(page.locator(".exercise-check-result__analysis")).toContainText("查看解析");

  // 刷新后已判定题恢复判定结果并保持锁定。
  await page.reload();
  await expect(page.getByRole("heading", { name: "第 1 题", exact: true })).toBeVisible();
  await expect(page.locator(".exercise-check-result")).toContainText("回答正确");
  await expect(page.locator(".exercise-option input").first()).toBeDisabled();

  // 切换考试模式：未判定题不再显示提交本题，提交整卷为主按钮。
  await modeSwitch.getByRole("button", { name: "考试模式" }).click();
  await expect(modeSwitch.getByRole("button", { name: "考试模式" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  // 考试模式：计时出现在题目进度与模式切换之间，三者同一行。
  const timer = strip.locator(".exercise-progress-strip__timer");
  await expect(timer).toBeVisible();
  await expect(timer).toContainText("用时");
  await expect(timer.locator("svg")).toHaveCount(1);
  const stripOrder = await strip.evaluate((element) => {
    const pick = (selector: string) => {
      const node = element.querySelector<HTMLElement>(selector);
      if (!node) return null;
      const box = node.getBoundingClientRect();
      return { left: box.left, right: box.right, top: Math.round(box.top) };
    };
    return {
      progress: pick(".exercise-progress-strip__progress"),
      timer: pick(".exercise-progress-strip__timer"),
      modeSwitch: pick(".exercise-mode-switch"),
    };
  });
  expect(stripOrder.progress).not.toBeNull();
  expect(stripOrder.timer).not.toBeNull();
  expect(stripOrder.modeSwitch).not.toBeNull();
  expect(stripOrder.progress!.right).toBeLessThanOrEqual(stripOrder.timer!.left + 1);
  expect(stripOrder.timer!.right).toBeLessThanOrEqual(stripOrder.modeSwitch!.left + 1);
  expect(Math.abs(stripOrder.progress!.top - stripOrder.modeSwitch!.top)).toBeLessThanOrEqual(12);
  await page.screenshot({
    path: "../.local/visual-review/exercise-strip-exam-1366.png",
  });

  await page.locator(".exercise-numbers button").nth(2).click();
  await expect(page.getByRole("heading", { name: "第 3 题", exact: true })).toBeVisible();
  await expect(page.getByTestId("check-current")).toHaveCount(0);
  await expect(page.getByTestId("submit-exercise")).toHaveClass(/primary-action/);
  // 考试进行中页页保持安静，只做专注动作。
  await expect(page.locator(".page-page-pet")).toHaveAttribute("data-action", "focus");

  // 专注模式：紧凑任务栏、图标栏侧边导航、辅助页签与吸底操作区。
  await page.getByRole("button", { name: "进入专注" }).click();
  const focusBar = page.locator(".exercise-focus-bar");
  await expect(focusBar).toContainText("返回练习记录");
  await expect(focusBar).toContainText("练习模式课程-");
  await expect(focusBar).toContainText("第 3 题 / 共 5 题");
  await expect(focusBar.getByRole("button", { name: "考试模式" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.locator(".exercise-progress-strip")).toHaveCount(0);
  await expect(page.locator(".app-shell")).toHaveClass(/app-shell--focus/);
  const railWidth = await page
    .locator(".app-sidebar")
    .evaluate((element) => Math.round(element.getBoundingClientRect().width));
  expect(railWidth).toBeLessThanOrEqual(70);
  await expect(page.locator('.app-sidebar a[title="学习首页"]')).toBeVisible();
  await expect(page.locator("#exercise-aux-panel-card")).toBeVisible();
  await page.getByRole("tab", { name: "提示" }).click();
  await expect(page.locator("#exercise-aux-panel-tutor")).toBeVisible();
  await page.getByRole("tab", { name: "反馈" }).click();
  await expect(page.locator("#exercise-aux-panel-feedback")).toBeVisible();
  await page.getByRole("tab", { name: "答题卡" }).click();
  await expect(page.locator("#exercise-aux-panel-card")).toBeVisible();
  const stickyBox = await page.locator(".exercise-controls--sticky").boundingBox();
  expect((stickyBox?.y ?? 0) + (stickyBox?.height ?? 0)).toBeGreaterThan(900 - 90);
  await page.getByRole("button", { name: "退出专注" }).click();
  await expect(page.locator(".exercise-focus-bar")).toHaveCount(0);
  await expect(page.locator(".exercise-progress-strip")).toBeVisible();

  // 整卷提交：自定义确认弹窗列出未答题号。
  await page.getByTestId("submit-exercise").click();
  const confirmDialog = page.getByRole("alertdialog", { name: "仍有题目未作答" });
  await expect(confirmDialog).toContainText("第 3、4、5 题尚未作答");
  await confirmDialog.getByRole("button", { name: "仍要提交" }).click();
  await expect(page).toHaveURL(new RegExp(`/exercises/${exerciseId}/result`));
  await expect(page.locator(".result-summary")).toContainText("1 / 5");
});
