import { expect, test } from "@playwright/test";
import type { APIRequestContext, Page } from "@playwright/test";

const student = {
  login: "e2e.student@example.com",
  password: "E2E student password 2026",
};
const admin = {
  login: "e2e.admin@example.com",
  password: "E2E admin password 2026",
};

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    .toBe(true);
}

async function signIn(request: APIRequestContext, account: typeof student): Promise<Record<string, string>> {
  const response = await request.post("/api/v1/auth/login", { data: account });
  expect(response.ok()).toBe(true);
  return { Authorization: `Bearer ${(await response.json()).access_token as string}` };
}

test("student sees learning report metrics, trend and entries after answering", async ({
  page,
  request,
}) => {
  const suffix = Date.now().toString(36);
  const courseName = `学情课程-${suffix}`;
  const adminHeaders = await signIn(request, admin);
  const studentHeaders = await signIn(request, student);

  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: { code: `e2e-learning-${suffix}`, name: courseName, sort_order: 0 },
  });
  expect(subject.ok()).toBe(true);
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: { subject_id: subjectId, code: "loops", name: "循环结构", sort_order: 0 },
  });
  expect(chapter.ok()).toBe(true);
  const chapterId = (await chapter.json()).id as string;
  const point = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: chapterId,
      code: `loops.learning.${suffix}`,
      name: `学情循环-${suffix}`,
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 0,
    },
  });
  expect(point.ok()).toBe(true);
  const pointId = (await point.json()).id as string;
  const point2 = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: chapterId,
      code: `loops.branch.${suffix}`,
      name: `学情分支-${suffix}`,
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 1,
    },
  });
  expect(point2.ok()).toBe(true);
  const point2Id = (await point2.json()).id as string;
  const point3 = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: chapterId,
      code: `loops.consolidate.${suffix}`,
      name: `学情巩固-${suffix}`,
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 2,
    },
  });
  expect(point3.ok()).toBe(true);
  const point3Id = (await point3.json()).id as string;
  for (const [prerequisiteId, knowledgePointId] of [
    [pointId, point2Id],
    [point2Id, point3Id],
  ] as const) {
    const relation = await request.post("/api/v1/admin/knowledge/relations", {
      headers: adminHeaders,
      data: {
        subject_id: subjectId,
        prerequisite_id: prerequisiteId,
        knowledge_point_id: knowledgePointId,
        strength: 1,
      },
    });
    expect(relation.ok(), await relation.text()).toBe(true);
  }

  const beforeResponse = await request.get("/api/v1/mastery/report?days=30", {
    headers: studentHeaders,
  });
  expect(beforeResponse.ok()).toBe(true);
  const before = (await beforeResponse.json()) as {
    summary: { total_answered: number; window_answered: number };
  };

  const created = await request.post("/api/v1/generation-tasks", {
    headers: { ...studentHeaders, "Idempotency-Key": `e2e-learning-${suffix}-task` },
    data: {
      subject_id: subjectId,
      knowledge_point_ids: [pointId],
      question_counts: { single_choice: 5 },
      difficulty: "basic",
      bloom_levels: ["understand"],
    },
  });
  expect(created.ok(), await created.text()).toBe(true);
  const taskId = (await created.json()).task_id as string;
  let exerciseId = "";
  for (let attempt = 0; attempt < 120; attempt += 1) {
    const task = await (
      await request.get(`/api/v1/generation-tasks/${taskId}`, { headers: studentHeaders })
    ).json();
    if (task.status === "succeeded") {
      exerciseId = task.exercise_id as string;
      break;
    }
    await page.waitForTimeout(250);
  }
  expect(exerciseId).not.toBe("");

  await page.goto("/login");
  await page.locator("#login").fill(student.login);
  await page.locator("#password").fill(student.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);

  await page.goto(`/exercises/${exerciseId}`);
  await expect(page.getByRole("heading", { name: "第 1 题", exact: true })).toBeVisible();
  await page.locator(".exercise-option").first().click();
  await page.getByRole("button", { name: "提交整卷" }).click();
  const unfinishedDialog = page.getByRole("alertdialog", { name: "仍有题目未作答" });
  if (await unfinishedDialog.isVisible()) {
    await unfinishedDialog.getByRole("button", { name: "仍要提交" }).click();
  }
  await expect(page).toHaveURL(new RegExp(`/exercises/${exerciseId}/result`));

  await page.goto("/mastery");
  await expect(page.getByRole("heading", { name: "学情报告" })).toBeVisible();
  const board = page.locator(".learning-board");
  await expect(board.locator(".learning-metrics")).toBeVisible();
  await expect(board.locator(".learning-metric")).toHaveCount(4);
  // 热力卡标签改为「过去一年作答 N 题」；看板头部恢复「学习总览」，且热力卡位于头部（近 7 天/近 30 天）上方。
  await expect(board.locator(".learning-activity .learning-board__total")).toHaveText(
    /^过去一年作答 \d+ 题$/,
  );
  await expect(board.locator(".learning-board__head h2")).toHaveText("学习总览");

  const totalAfter = before.summary.total_answered + 5;
  const windowAfter = before.summary.window_answered + 5;
  await expect(board.locator(".learning-metric").nth(1)).toContainText(`${totalAfter} 题`);
  await expect(board.locator(".learning-metric").nth(2)).toContainText("近 30 天正确率");
  // 指标卡不再堆叠描述性小字。
  await expect(board.locator(".learning-metric .helper-copy")).toHaveCount(0);
  // 难度标定偏差只在管理端观测；学生端周报展示本期与上期对比。
  await expect(board.locator(".learning-calibration")).toHaveCount(0);
  await expect(board.locator(".learning-weekly__metric")).toHaveCount(4);
  await expect(board.locator("#learning-weekly-title")).toHaveText("近 30 天与前 30 天对比");
  await expect(board.locator(".learning-weekly__metric").nth(0)).toContainText("上期");
  await expect(
    board.locator(".learning-weekly__metric").nth(0).locator(".learning-weekly__bar-row"),
  ).toHaveCount(2);
  await expect(board.locator(".learning-weekly__metric").nth(3)).toContainText("掌握度净变化");
  await expect(board.locator(".learning-weekly__metric").nth(3).locator(".learning-weekly__diverging")).toBeVisible();
  await expect(board.locator(".learning-weekly__moves")).toContainText("新迁入薄弱点");
  await expect(board.locator(".learning-weekly__moves")).toContainText("已脱离薄弱点");

  // 热力卡位于「学习总览」标题与近 7 天/近 30 天选项上方，也在学习总览指标上方；过去一年 365 天格子，今天有作答。
  const activity = board.locator(".learning-activity");
  await expect(activity).toBeVisible();
  await expect(activity).not.toContainText("每日作答");
  await expect(activity).toContainText(/过去一年作答 \d+ 题/);
  await expect(activity).toContainText(/作答 \d+ 天 · 连续打卡 \d+ 天/);
  const activityBox = await activity.boundingBox();
  const headBox = await board.locator(".learning-board__head").boundingBox();
  const rangeBox = await board.locator(".learning-range").boundingBox();
  const metricsBox = await board.locator(".learning-metrics").boundingBox();
  expect(activityBox).not.toBeNull();
  expect(headBox).not.toBeNull();
  expect(rangeBox).not.toBeNull();
  expect(metricsBox).not.toBeNull();
  expect(activityBox!.y + activityBox!.height).toBeLessThanOrEqual(headBox!.y + 1);
  expect(activityBox!.y + activityBox!.height).toBeLessThan(rangeBox!.y);
  expect(activityBox!.y).toBeLessThan(metricsBox!.y);
  await expect(activity.locator(".activity-heatmap__cell[data-date]")).toHaveCount(365);
  // 格子随容器放大，热力图主体占卡片宽度八成以上（不再留 400px 空白）。
  expect(
    await activity.evaluate((element) => {
      const body = element.querySelector(".activity-heatmap__body");
      return body ? body.getBoundingClientRect().width / element.getBoundingClientRect().width : 0;
    }),
  ).toBeGreaterThan(0.8);
  const todayCell = activity.locator(
    `.activity-heatmap__cell[data-date="${(await page.evaluate(() => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Shanghai" })))}"]`,
  );
  await expect(todayCell).toHaveAttribute("data-answered", /^[1-9]/);

  // 默认近 30 天趋势：无论有效天数多少都统一绘制折线图，数据点数量与接口返回一致。
  const afterResponse = await request.get("/api/v1/mastery/report?days=30", {
    headers: studentHeaders,
  });
  expect(afterResponse.ok()).toBe(true);
  const after = (await afterResponse.json()) as {
    trend: { points: { answered: number }[] };
    summary: { window_answered: number };
  };
  const answeredDays = after.trend.points.filter((point) => point.answered > 0).length;
  expect(after.summary.window_answered).toBe(windowAfter);
  await expect(board.locator(".learning-trend__sparse")).toHaveCount(0);
  await expect(board.locator(".learning-trend__svg")).toBeVisible();
  await expect(board.locator(".learning-trend__points circle")).toHaveCount(answeredDays);
  await expect(board.locator(".learning-trend__axis text")).toHaveCount(5);
  await expect(board.locator(".learning-trend__svg")).toHaveAttribute(
    "aria-label",
    /近 30 天正确率趋势：作答 \d+ 题，正确率/,
  );

  // 错题本与薄弱点推荐位于正确率趋势右侧；趋势卡收窄到折线图宽度（约 700px）。
  const trendBox = await board.locator(".learning-trend").boundingBox();
  const sideBox = await board.locator(".learning-side").boundingBox();
  const chartBox = await board.locator(".learning-trend__svg").boundingBox();
  expect(trendBox).not.toBeNull();
  expect(sideBox).not.toBeNull();
  expect(chartBox).not.toBeNull();
  expect(trendBox!.width).toBeLessThanOrEqual(701);
  expect(chartBox!.width).toBeGreaterThan(trendBox!.width * 0.85);
  expect(sideBox!.x).toBeGreaterThanOrEqual(trendBox!.x + trendBox!.width - 1);
  expect(Math.abs(sideBox!.y - trendBox!.y)).toBeLessThanOrEqual(2);

  // 课程下拉跟随看板：切到本用例新建课程后只统计该课程的 5 次作答。
  const courseSelect = board.locator('.learning-board__head select[aria-label="选择课程"]');
  await expect
    .poll(async () => courseSelect.locator("option").allTextContents())
    .toContain(courseName);
  await courseSelect.selectOption({ label: courseName });
  await expect(board.locator(".learning-metric").nth(1)).toContainText("5 题");
  await expect(board.locator(".learning-trend")).toContainText("近 30 天作答 5 题");
  await expect(activity.locator(".activity-heatmap__cell[data-date]")).toHaveCount(365);

  // 切换到近 7 天只重算窗口与趋势，累计作答不变。
  await board.getByRole("button", { name: "近 7 天", exact: true }).click();
  await expect(
    board.getByRole("button", { name: "近 7 天", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await expect(board.locator(".learning-metric").nth(2)).toContainText("近 7 天正确率");
  await expect(board.locator("#learning-weekly-title")).toHaveText("本周与上周对比");
  await expect(board.locator(".learning-trend")).toContainText("近 7 天作答 5 题");
  await expect(board.locator(".learning-trend__svg")).toBeVisible();
  await expect(board.locator(".learning-trend__axis text")).toHaveCount(7);
  await expect(board.locator(".learning-trend__points circle").first()).toBeVisible();

  // 学习入口可跳转到错题本与薄弱点推荐。
  await board.locator(".learning-links a").first().click();
  await expect(page).toHaveURL(/\/wrong$/);
  await page.goto("/mastery");
  await expect(board.locator(".learning-links a").nth(1)).toBeVisible();
  await board.locator(".learning-links a").nth(1).click();
  await expect(page).toHaveURL(/\/recommendations$/);

  // 三档视口无横向溢出。
  for (const viewport of [
    { width: 1366, height: 900 },
    { width: 375, height: 812 },
    { width: 320, height: 720 },
  ]) {
    await page.setViewportSize(viewport);
    await page.goto("/mastery");
    await expect(page.locator(".learning-board .learning-metrics")).toBeVisible();
    await expectNoHorizontalOverflow(page);
  }

  // 热力图交互：悬停显示「月 日 · 作答 N 题 · 正确率 X%」，方向键按周移动，点击下钻练习记录日期筛选。
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/mastery");
  await expect(page.locator(".learning-board .learning-activity")).toBeVisible();
  const boardAgain = page.locator(".learning-board");
  const today = await page.evaluate(() =>
    new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Shanghai" }),
  );
  const todayCellAgain = boardAgain.locator(
    `.learning-activity .activity-heatmap__cell[data-date="${today}"]`,
  );
  await todayCellAgain.hover();
  const tooltip = boardAgain.locator(".activity-heatmap__tooltip");
  await expect(tooltip).toBeVisible();
  await expect(tooltip).toContainText(/月\s?\d+ 日 · 作答 \d+ 题 · 正确率 \d+%/);
  await todayCellAgain.focus();
  await page.keyboard.press("ArrowLeft");
  const expectedWeekBack = await page.evaluate((todayDate) => {
    const day = new Date(`${todayDate}T00:00:00Z`);
    day.setUTCDate(day.getUTCDate() - 7);
    return day.toISOString().slice(0, 10);
  }, today);
  expect(
    await page.evaluate(() => document.activeElement?.getAttribute("data-date")),
  ).toBe(expectedWeekBack);
  await page.keyboard.press("ArrowRight");
  expect(
    await page.evaluate(() => document.activeElement?.getAttribute("data-date")),
  ).toBe(today);
  await todayCellAgain.click();
  await expect(page).toHaveURL(new RegExp(`/history\\?date=${today}`));
  await expect(page.locator(".history-date-filter")).toContainText(today);
  await expect(page.locator(".history-item").first()).toBeVisible();
  await page.locator(".history-date-filter button").click();
  await expect(page).toHaveURL(/\/history$/);
  await expect(page.locator(".history-date-filter")).toHaveCount(0);

  // 知识地图：学情页「正确率趋势」之后、「平均掌握度」之前，带同级标题「知识点掌握度」。
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/mastery#knowledge-map");
  await expect(page.getByRole("heading", { name: "知识点掌握度" })).toBeVisible();
  const mapSection = page.locator("#knowledge-map");
  await expect(mapSection).toBeInViewport();
  const trendCard = page.locator(".learning-trend");
  const dashboard = page.locator(".mastery-dashboard");
  await expect(trendCard).toBeVisible();
  const trendLayout = await trendCard.boundingBox();
  const mapLayout = await mapSection.boundingBox();
  const dashboardLayout = await dashboard.boundingBox();
  expect(mapLayout!.y).toBeGreaterThanOrEqual(trendLayout!.y + trendLayout!.height);
  expect(dashboardLayout!.y).toBeGreaterThanOrEqual(mapLayout!.y + mapLayout!.height - 1);

  const masterySelect = page
    .locator('.learning-board__head select[aria-label="选择课程"]')
    .first();
  await masterySelect.selectOption({ label: courseName });
  const knowledgeMap = mapSection.locator(".knowledge-map");
  await expect(knowledgeMap.locator(".knowledge-map__subject")).toHaveText(courseName);
  await expect(knowledgeMap.locator(".knowledge-map__count")).toHaveText("共 3 个考点");
  await expect(knowledgeMap.locator(".knowledge-map__legend li")).toHaveText([
    "已掌握",
    "待加强",
    "未学习",
  ]);
  await expect(knowledgeMap.locator(".knowledge-map__node")).toHaveCount(3);
  await expect(knowledgeMap.locator(".knowledge-map__edge")).toHaveCount(2);
  await expect(knowledgeMap.locator(".knowledge-map__route-step").first()).toBeVisible();
  await expect(knowledgeMap.locator(".knowledge-map__node.is-route").first()).toBeVisible();
  // 点击节点打开详情抽屉，再点击「练这个考点」跳到出题页并预填该考点。
  await knowledgeMap.locator(".knowledge-map__node").nth(1).click();
  const mapDrawer = page.getByRole("dialog", { name: /考点详情/ });
  await expect(mapDrawer).toBeVisible();
  await expect(mapDrawer).toContainText(`学情分支-${suffix}`);
  await expect(mapDrawer).toContainText("前置考点");
  await expect(mapDrawer).toContainText(`学情循环-${suffix}`);
  await expect(mapDrawer).toContainText("后继考点");
  await expect(mapDrawer).toContainText(`学情巩固-${suffix}`);
  await mapDrawer.getByRole("button", { name: "练这个考点" }).click();
  await expect(page).toHaveURL(
    new RegExp(`/generate\\?subject=${subjectId}&kp=${point2Id}$`),
  );
  await expect(page.locator(".generation-selected-points")).toContainText(
    `学情分支-${suffix}`,
  );
  await expect(page.locator(".generation-form-card")).toBeVisible();
});
