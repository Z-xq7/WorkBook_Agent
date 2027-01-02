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

async function loginApi(
  request: APIRequestContext,
  login: string,
  password: string,
): Promise<Record<string, string>> {
  const response = await request.post("/api/v1/auth/login", {
    data: { login, password },
  });
  expect(response.status()).toBe(200);
  return {
    Authorization: `Bearer ${(await response.json()).access_token as string}`,
  };
}

async function prepareRecommendationScope(
  request: APIRequestContext,
  adminHeaders: Record<string, string>,
  studentHeaders: Record<string, string>,
  suffix: string,
): Promise<{ subjectName: string; wrongCount: number }> {
  const subjectName = `首页改造课程-${suffix}`;
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: { code: `e2e-home-${suffix}`, name: subjectName, sort_order: 0 },
  });
  expect(subject.status(), await subject.text()).toBe(201);
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: { subject_id: subjectId, code: "home-ia", name: "首页改造章节", sort_order: 0 },
  });
  expect(chapter.status(), await chapter.text()).toBe(201);
  const point = await request.post("/api/v1/admin/knowledge/knowledge-points", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      chapter_id: (await chapter.json()).id as string,
      code: `home.ia.${suffix}`,
      name: `首页改造考点-${suffix}`,
      reference_difficulty: "basic",
      bloom_levels: ["understand"],
      sort_order: 0,
    },
  });
  expect(point.status(), await point.text()).toBe(201);
  const created = await request.post("/api/v1/generation-tasks", {
    headers: { ...studentHeaders, "Idempotency-Key": `e2e-home-${suffix}-gen` },
    data: {
      subject_id: subjectId,
      knowledge_point_ids: [(await point.json()).id as string],
      question_counts: { single_choice: 5 },
      difficulty: "basic",
      bloom_levels: ["understand"],
    },
  });
  expect(created.status(), await created.text()).toBe(202);
  const taskId = (await created.json()).task_id as string;
  let exerciseId = "";
  for (let attempt = 0; attempt < 120; attempt += 1) {
    const task = await (
      await request.get(`/api/v1/generation-tasks/${taskId}`, {
        headers: studentHeaders,
      })
    ).json();
    if (task.status === "succeeded") {
      exerciseId = task.exercise_id as string;
      break;
    }
    await new Promise((resolveDelay) => setTimeout(resolveDelay, 250));
  }
  expect(exerciseId).not.toBe("");
  const submitted = await request.post(`/api/v1/exercises/${exerciseId}/submit`, {
    headers: { ...studentHeaders, "Idempotency-Key": `e2e-home-${suffix}-submit` },
    data: { answers: [] },
  });
  expect(submitted.status(), await submitted.text()).toBe(200);
  const wrongPage = await request.get(
    "/api/v1/wrong-questions?size=100&status=active",
    { headers: studentHeaders },
  );
  expect(wrongPage.status()).toBe(200);
  const wrongs = (await wrongPage.json()).items as unknown[];
  return { subjectName, wrongCount: wrongs.length };
}

async function expectNoHorizontalOverflow(page: Page, label: string): Promise<void> {
  const fits = await page.evaluate(
    () => document.documentElement.scrollWidth <= window.innerWidth,
  );
  expect(fits, `${label} 出现横向溢出`).toBe(true);
}

test("student home shows task card, three sidebar groups, model settings entry and wrong deep link", async ({
  page,
  request,
}) => {
  test.setTimeout(240_000);
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const studentLogin = `e2e.home.${suffix}@example.com`;
  const studentPassword = "E2E home password 2026";
  createStudentAccount(studentLogin, studentPassword);
  const adminHeaders = await loginApi(request, admin.login, admin.password);
  const studentHeaders = await loginApi(request, studentLogin, studentPassword);
  const { wrongCount } = await prepareRecommendationScope(
    request,
    adminHeaders,
    studentHeaders,
    suffix,
  );
  expect(wrongCount).toBe(5);

  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(studentLogin);
  await page.getByLabel("密码").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);

  const mainNav = page.getByRole("navigation", { name: "主导航" });
  await expect(mainNav.locator(".sidebar-group__label")).toHaveText([
    "学习",
    "记录",
    "工具",
  ]);
  const groups = mainNav.locator(".sidebar-group");
  const learningLinks = groups.nth(0).getByRole("link");
  await expect(learningLinks).toHaveCount(5);
  for (const name of ["学习首页", "智能出题", "自动组卷", "预置练习册", "学习助手"]) {
    await expect(
      groups.nth(0).getByRole("link", { name, exact: true }),
    ).toBeVisible();
  }
  const recordLinks = groups.nth(1).getByRole("link");
  await expect(recordLinks).toHaveCount(3);
  for (const name of ["练习记录", "错题复习", "学情报告"]) {
    await expect(
      groups.nth(1).getByRole("link", { name, exact: true }),
    ).toBeVisible();
  }
  const toolLinks = groups.nth(2).getByRole("link");
  await expect(toolLinks).toHaveCount(3);
  for (const name of ["导出记录", "我的反馈", "个人设置"]) {
    await expect(
      groups.nth(2).getByRole("link", { name, exact: true }),
    ).toBeVisible();
  }
  await expect(page.locator(".sidebar-utilities")).toHaveCount(0);
  await expect(mainNav.getByRole("link", { name: "薄弱点推荐" })).toHaveCount(0);
  await expect(mainNav.getByRole("link", { name: "模型设置" })).toHaveCount(0);
  // 侧栏标签间距明显小于模块间距，且与 Logo 留出空隙。
  const sidebarSpacing = await page.evaluate(() => {
    const links = [...document.querySelectorAll<HTMLElement>(".sidebar-nav a")];
    const groups = [...document.querySelectorAll<HTMLElement>(".sidebar-group")];
    const logo = document.querySelector<HTMLElement>(".wordmark")!;
    return {
      linkPitch: links[1]!.getBoundingClientRect().top - links[0]!.getBoundingClientRect().top,
      groupGap:
        groups[1]!.getBoundingClientRect().top - groups[0]!.getBoundingClientRect().bottom,
      logoGap: groups[0]!.getBoundingClientRect().top - logo.getBoundingClientRect().bottom,
    };
  });
  expect(sidebarSpacing.linkPitch).toBeGreaterThanOrEqual(36);
  expect(sidebarSpacing.groupGap).toBeGreaterThanOrEqual(10);
  expect(sidebarSpacing.logoGap).toBeGreaterThanOrEqual(14);
  // 全局桌面宠物页页：吸附侧栏空白、精灵表加载、拖动、气泡独立关闭与“更多”菜单。
  const pet = page.locator(".page-page-pet");
  await expect(pet).toBeVisible();
  await expect(pet).toHaveClass(/page-page-pet--docked/);
  const dockedBox = await pet.boundingBox();
  expect(dockedBox).not.toBeNull();
  expect(dockedBox!.x).toBeGreaterThanOrEqual(24);
  expect(dockedBox!.x + dockedBox!.width).toBeLessThanOrEqual(232);
  const petBubble = page.locator(".page-page-pet__bubble");
  if (!(await petBubble.isVisible())) {
    await pet.locator(".page-page-pet__mover").click();
  }
  await expect(petBubble).toBeVisible({ timeout: 4_000 });
  await expect(page.locator(".page-page-pet__text")).not.toBeEmpty();
  await expect(page.locator(".page-page-pet__kind")).not.toBeEmpty();
  await expect(page.getByRole("button", { name: "换一句" })).toHaveCount(0);
  const petSprite = page.locator(".page-page-pet__sprite");
  await expect(petSprite).toBeVisible();
  const petSpriteBg = await petSprite.evaluate((el) => getComputedStyle(el).backgroundImage);
  expect(petSpriteBg).toContain("/assistant/pet/");
  const petSpriteUrl = petSpriteBg.match(/url\("?(.*?)"?\)/)?.[1] ?? "";
  const petSpriteStatus = await page.evaluate(async (url) => (await fetch(url)).status, petSpriteUrl);
  expect(petSpriteStatus).toBe(200);

  // 气泡上的 × 只关闭当前提示，不关闭整个桌宠（关闭桌宠只在“更多”菜单里）。
  await page.locator(".page-page-pet__close").click();
  await expect(petBubble).toHaveCount(0);
  await expect(pet).toBeVisible();

  // 按住拖动（从侧栏向右拖离）后记住自定义位置并回应。
  const petBefore = await pet.boundingBox();
  expect(petBefore).not.toBeNull();
  await page.mouse.move(petBefore!.x + petBefore!.width / 2, petBefore!.y + petBefore!.height / 2);
  await page.mouse.down();
  await page.mouse.move(
    petBefore!.x + petBefore!.width / 2 + 160,
    petBefore!.y + petBefore!.height / 2 - 40,
    { steps: 10 },
  );
  await page.mouse.up();
  await expect.poll(async () => (await pet.boundingBox())?.x ?? 0).toBeGreaterThan(petBefore!.x + 100);
  await expect(petBubble).toBeVisible();
  await expect(petBubble).toContainText(/书签尾巴|自己走|陪你/);

  // “⋯”入口悬停可见，点击打开三个高频操作与“更多”；右键也打开同一面板。
  await pet.hover();
  await page.locator(".page-page-pet__more").click();
  const petMenu = page.locator(".page-page-pet__menu");
  await expect(petMenu).toBeVisible();
  await expect(petMenu.locator("button").first()).toHaveText("今日任务");
  await expect(petMenu.getByRole("button", { name: "开始专注", exact: true })).toBeVisible();
  await expect(petMenu.getByRole("button", { name: "问页页", exact: true })).toBeVisible();
  await petMenu.getByRole("button", { name: /更多/ }).click();
  await expect(petMenu.getByRole("button", { name: /书签收集册/ })).toBeVisible();
  await expect(petMenu.getByRole("button", { name: "暂停搭话" })).toBeVisible();
  await expect(petMenu.getByRole("button", { name: "季节挂件：开" })).toBeVisible();
  await expect(petMenu.getByRole("button", { name: "回到默认位置" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(petMenu).toHaveCount(0);

  // 今日挂牌只保留一条核心信息，点击进入今日任务（学习首页）。
  await expect(page.locator(".page-page-pet__sign")).toBeVisible();
  await expect(page.locator(".page-page-pet__sign")).toHaveAttribute("aria-label", /点击打开今日任务/);
  await expect(page.locator(".page-page-pet__sign")).toHaveText(/^(待复习 \d+|今日 \d+(\/\d+)?( 题)?)$/);
  const signBox = await page.locator(".page-page-pet__sign").boundingBox();
  expect(signBox!.x + signBox!.width).toBeLessThanOrEqual(240);

  // 开始专注：选择 15 分钟预设后进入阅读待机与计时胶囊；点胶囊可结束专注。
  await pet.locator(".page-page-pet__mover").click({ button: "right" });
  await petMenu.getByRole("button", { name: "开始专注", exact: true }).click();
  const timerPanel = page.locator(".page-page-pet__timer-panel");
  await expect(timerPanel).toBeVisible();
  await expect(timerPanel.locator(".page-page-pet__timer-preset")).toHaveText([
    "15 分钟",
    "25 分钟",
    "45 分钟",
  ]);
  await timerPanel.getByRole("button", { name: "15 分钟" }).click();
  await expect(pet).toHaveAttribute("data-action", "read");
  const petTimer = page.locator(".page-page-pet__timer");
  await expect(petTimer).toContainText("专注 1");
  // 气泡显示时会盖住计时胶囊，先关闭当前提示再点胶囊打开控制面板。
  if (await page.locator(".page-page-pet__close").count()) {
    await page.locator(".page-page-pet__close").click();
  }
  await petTimer.click();
  await expect(timerPanel).toBeVisible();
  await expect(timerPanel.getByRole("button", { name: "暂停", exact: true })).toBeVisible();
  await timerPanel.getByRole("button", { name: "结束专注" }).click();
  await expect(petTimer).toHaveCount(0);

  // 书签收集册展示九枚不同造型书签与本机说明，Esc 关闭。
  await pet.hover();
  await page.locator(".page-page-pet__more").click();
  await petMenu.getByRole("button", { name: /更多/ }).click();
  await petMenu.getByRole("button", { name: /书签收集册/ }).click();
  const petBook = page.locator(".page-page-pet__book");
  await expect(petBook).toBeVisible();
  await expect(petBook.locator(".pet-sticker")).toHaveCount(9);
  await expect(petBook.locator(".pet-bookmark")).toHaveCount(9);
  await expect(petBook).toContainText("收藏保存在本机，只对当前账号生效");
  await page.keyboard.press("Escape");
  await expect(petBook).toHaveCount(0);

  // 季节挂件可关闭并记住选择。
  await pet.hover();
  await page.locator(".page-page-pet__more").click();
  await petMenu.getByRole("button", { name: /更多/ }).click();
  await petMenu.getByRole("button", { name: "季节挂件：开" }).click();
  await expect(page.locator(".page-page-pet__prop--seasonal")).toHaveCount(0);
  await pet.hover();
  await page.locator(".page-page-pet__more").click();
  await petMenu.getByRole("button", { name: /更多/ }).click();
  await expect(petMenu.getByRole("button", { name: "季节挂件：关" })).toBeVisible();
  await page.keyboard.press("Escape");

  // 关闭桌宠只在“更多”里：关闭后显示唤回胶囊，点击可重新唤回。
  await pet.hover();
  await page.locator(".page-page-pet__more").click();
  await petMenu.getByRole("button", { name: /更多/ }).click();
  await petMenu.getByRole("button", { name: "关闭桌宠" }).click();
  await expect(page.locator(".page-page-pet")).toHaveCount(0);
  const petRestore = page.locator(".page-page-pet__restore");
  await expect(petRestore).toBeVisible();
  await expect(petRestore).toHaveAttribute("aria-label", "唤回页页桌宠");
  await expect(petRestore.locator(".page-page-pet__restore-avatar")).toBeVisible();
  await petRestore.click();
  await expect(page.locator(".page-page-pet")).toBeVisible();
  await expect(page.locator(".page-page-pet__bubble")).toBeVisible({ timeout: 4_000 });
  await expect(page.locator(".page-page-pet__text")).not.toBeEmpty();

  // 学生侧栏 11 项在常见笔记本可视高度（1366×650）内完整展示，不出现滚动条。
  await page.setViewportSize({ width: 1366, height: 650 });
  await expect
    .poll(() =>
      page.evaluate(() => {
        const nav = document.querySelector<HTMLElement>(".sidebar-nav");
        return nav ? nav.scrollHeight - nav.clientHeight : -1;
      }),
    )
    .toBeLessThanOrEqual(1);
  await page.setViewportSize({ width: 1366, height: 900 });

  // 首页首屏：单横幅为空、今日任务卡与学习热力卡。
  await expect(page.locator(".home-task-card")).toBeVisible();
  await expect(page.locator(".home-notice")).toHaveCount(0);
  await expect(page.locator(".home-task-card__reason")).toContainText(
    "先补强薄弱考点「",
  );
  const cta = page.locator(".home-task-card__cta");
  await expect(cta).toBeEnabled();
  await expect(cta).toHaveText("生成薄弱点练习");
  await expect(page.locator(".home-task-stat--review")).toContainText("0");
  // 刚提交的 5 道作答（全部答错）计入今日已练与连续打卡。
  await expect(page.locator(".home-task-stat--goal")).toContainText("5 / 15 题");
  await expect(page.locator(".home-task-stat--streak")).toContainText("1 天");
  // 学习热力卡三段并排：近 16 周热力（固定约 300px）→ 近 7 天作答与正确率 → 本周打卡，填满卡片。
  await expect(page.locator(".home-week__block")).toHaveCount(3);
  const heatBlockBox = await page.locator(".home-week__block--heat").boundingBox();
  const trendBlockBox = await page.locator(".home-week__block--trend").boundingBox();
  const checkinBlockBox = await page.locator(".home-week__block--checkin").boundingBox();
  const weekCardBox = await page.locator(".home-week-card").boundingBox();
  expect(heatBlockBox).not.toBeNull();
  expect(trendBlockBox).not.toBeNull();
  expect(checkinBlockBox).not.toBeNull();
  expect(weekCardBox).not.toBeNull();
  expect(trendBlockBox!.x).toBeGreaterThanOrEqual(heatBlockBox!.x + heatBlockBox!.width);
  expect(checkinBlockBox!.x).toBeGreaterThanOrEqual(trendBlockBox!.x + trendBlockBox!.width);
  expect(heatBlockBox!.width).toBeGreaterThanOrEqual(280);
  expect(heatBlockBox!.width).toBeLessThanOrEqual(310);
  expect(trendBlockBox!.width).toBeGreaterThan(380);
  expect(
    weekCardBox!.x + weekCardBox!.width - (checkinBlockBox!.x + checkinBlockBox!.width),
  ).toBeLessThanOrEqual(48);

  const heatmap = page.locator(".home-week-heatmap .activity-heatmap");
  await expect(heatmap).toBeVisible();
  await expect(heatmap).toHaveAttribute("aria-label", /^近 16 周每日作答热力图：/);
  const heatmapBox = await page.locator(".home-week-heatmap").boundingBox();
  expect(heatmapBox).not.toBeNull();
  expect(heatmapBox!.width).toBeGreaterThanOrEqual(270);
  expect(heatmapBox!.width).toBeLessThanOrEqual(305);
  const heatCells = heatmap.locator(".activity-heatmap__cell[data-date]");
  await expect(heatCells.last()).toBeVisible();
  // 固定 16 周（按整周列裁剪）：最多 112 个日期格，不再按容器宽度铺回全年。
  const heatCount = await heatCells.count();
  expect(heatCount).toBeGreaterThan(98);
  expect(heatCount).toBeLessThanOrEqual(112);
  await expect
    .poll(async () =>
      Number(await heatCells.last().getAttribute("data-answered")),
    )
    .toBeGreaterThan(0);
  await expect(heatmap.locator(".activity-heatmap__legend")).toBeVisible();
  await heatCells.last().hover();
  await expect(page.locator(".activity-heatmap__tooltip")).toBeVisible();
  await expect(page.locator(".activity-heatmap__tooltip")).toContainText(/作答 \d+ 题 · 正确率 \d+%/);

  // 近 7 天作答柱 + 正确率折线：7 根命中区对应 7 天，悬停显示「周X · N 题 · X%」。
  await expect(page.locator(".home-week__block--trend .home-week__block-meta")).toContainText(
    "近 7 天作答 5 题",
  );
  const trendChart = page.locator(".home-week-trend");
  await expect(trendChart.locator(".home-week-trend__svg")).toBeVisible();
  await expect(trendChart.locator(".home-week-trend__hit")).toHaveCount(7);
  expect(await trendChart.locator(".home-week-trend__bar-mark").count()).toBeGreaterThanOrEqual(1);
  expect(await trendChart.locator(".home-week-trend__rate-dot").count()).toBeGreaterThanOrEqual(1);
  await trendChart.locator(".home-week-trend__hit").last().hover();
  const trendTip = trendChart.locator(".home-week-trend__hit").last().locator(".home-week-trend__tip");
  await expect(trendTip).toBeVisible();
  await expect(trendTip).toHaveText(/^周[日一二三四五六] · 5 题 · 0%$/);

  // 本周打卡：7 个圆点、今日已打卡、连续打卡与今日目标环。
  await expect(page.locator(".home-week-dots .home-week-dot")).toHaveCount(7);
  await expect(page.locator(".home-week-dot.is-today.is-done")).toHaveCount(1);
  await expect(page.locator(".home-week-streak")).toContainText(/连续打卡\s*1\s*天/);
  await expect(page.locator(".home-week-goal__ring b")).toHaveText("5/15");
  await expect(page.locator(".home-week-goal")).toBeVisible();
  await expect(
    page.locator(".home-today, .home-quick, .home-assistant, .home-kpi-card"),
  ).toHaveCount(0);
  await expect(page.getByRole("link", { name: "开始生成练习" })).toHaveCount(0);
  await expect(page.locator(".home-secondary-links a")).toHaveCount(0);
  await expectNoHorizontalOverflow(page, "首页 1366px");

  // 首页精简版知识地图：位于学习热力卡之后、薄弱点推荐 / 最近练习双栏之前，整宽一行。
  const homeMap = page.locator(".knowledge-map--compact");
  await expect(homeMap).toBeVisible();
  await expect(homeMap.locator(".knowledge-map__title")).toHaveText("知识地图");
  await expect(homeMap.locator(".knowledge-map__subject")).toContainText("首页改造课程-");
  await expect(homeMap.locator(".knowledge-map__legend li")).toHaveText([
    "已掌握",
    "待加强",
    "未学习",
  ]);
  await expect(homeMap.locator(".knowledge-map__node").first()).toBeVisible();
  await expect(homeMap.locator(".knowledge-map__route-step").first()).toBeVisible();
  await expect(homeMap.locator(".knowledge-map__more")).toHaveAttribute(
    "href",
    "/mastery#knowledge-map",
  );
  const homeMapBox = await homeMap.boundingBox();
  const homeWeekBox = await page.locator(".home-week-card").boundingBox();
  const homeBoardBox = await page.locator(".home-board").boundingBox();
  expect(homeMapBox).not.toBeNull();
  expect(homeWeekBox).not.toBeNull();
  expect(homeBoardBox).not.toBeNull();
  expect(homeMapBox!.y).toBeGreaterThanOrEqual(homeWeekBox!.y + homeWeekBox!.height);
  expect(homeMapBox!.y + homeMapBox!.height).toBeLessThanOrEqual(homeBoardBox!.y + 1);
  // 精简版不占满一屏：卡片高度明显小于双栏任一栏宽度，保持紧凑一行。
  expect(homeMapBox!.height).toBeLessThan(360);
  await expectNoHorizontalOverflow(page, "首页知识地图 1366px");

  await cta.click();
  await expect(page).toHaveURL(/\/recommendations$/);
  await expect(
    page.getByRole("heading", { name: "薄弱点推荐" }),
  ).toBeVisible();

  // 个人设置内的模型设置入口与返回链接；页页桌宠在业务页面全局存在。
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "个人设置" })).toBeVisible();
  await expect(page.locator(".page-page-pet")).toBeVisible();
  const modelNavLink = page.locator(".settings-nav__link");
  await expect(modelNavLink).toContainText("模型设置");
  await expect(
    page.locator("#settings-preferences").getByRole("link", { name: "前往模型设置" }),
  ).toHaveCount(0);
  await expect(
    page.locator("#settings-reminder-enabled").locator(".."),
  ).toContainText("打开首页时在页面顶部显示站内提醒");
  await modelNavLink.click();
  await expect(page).toHaveURL(/\/settings\/model$/);
  await expect(page.getByRole("heading", { name: "模型设置" })).toBeVisible();
  const backLink = page.getByRole("link", { name: "← 返回个人设置" });
  await expect(backLink).toBeVisible();
  await backLink.click();
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.getByRole("heading", { name: "个人设置" })).toBeVisible();

  // 学习助手桌面双栏为页页预留侧栏底部停靠区；单栏宽度下不渲染桌宠。
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/assistant");
  await expect(page.getByRole("heading", { name: "学习助手" })).toBeVisible();
  await expect(page.locator(".page-page-pet")).toBeVisible();
  const reservedSidebarBottom = await page.evaluate(() =>
    Number.parseFloat(
      getComputedStyle(
        document.querySelector<HTMLElement>(".assistant-sidebar")!,
      ).paddingBottom,
    ),
  );
  expect(reservedSidebarBottom).toBeGreaterThanOrEqual(200);
  await page.setViewportSize({ width: 900, height: 800 });
  await expect(page.locator(".page-page-pet")).toHaveCount(0);
  await expect(page.locator(".page-page-pet__restore")).toHaveCount(0);
  await page.setViewportSize({ width: 1366, height: 900 });
  await expect(page.locator(".page-page-pet")).toBeVisible();

  // 今日复习深链默认选中今日复习标签，并同步真实错题本数量。
  await page.goto("/wrong?tab=today");
  await expect(page.locator("#today-review-tab")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.locator("#wrong-tab")).toHaveAttribute(
    "aria-selected",
    "false",
  );
  const wrongStat = page.locator(".wrong-review-hero__stats > div").nth(1);
  await expect(wrongStat).toContainText("错题本记录");
  await expect(wrongStat).toContainText("5");
  await expect(wrongStat).not.toContainText("—");
  await expect(page.locator("#wrong-tab")).toContainText("5");
  await expect(page.locator("#wrong-tab")).not.toContainText("—");

  // 三档视口首页无横向溢出；窄屏隐藏桌面宠物。
  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await expect(page.locator(".home-task-card")).toBeVisible();
    await expect(page.locator(".home-week__block")).toHaveCount(3);
    await expect(page.locator(".home-week__block--heat")).toBeVisible();
    await expect(page.locator(".knowledge-map--compact")).toBeVisible();
    if (width <= 760) {
      await expect(page.locator(".page-page-pet")).toBeHidden();
      await expect(page.locator(".page-page-pet__restore")).toHaveCount(0);
    } else {
      await expect(page.locator(".page-page-pet")).toBeVisible();
    }
    await expectNoHorizontalOverflow(page, `首页 ${width}px`);
  }
  await page.setViewportSize({ width: 1366, height: 900 });
  // 「查看完整地图」跳到学情页并滚动到知识地图锚点。
  await page.goto("/");
  await page.locator(".knowledge-map__more").click();
  await expect(page).toHaveURL(/\/mastery#knowledge-map$/);
  await expect(page.getByRole("heading", { name: "知识点掌握度" })).toBeVisible();
  await expect(page.locator("#knowledge-map")).toBeInViewport();
});
