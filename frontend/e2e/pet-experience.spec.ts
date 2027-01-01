import { expect, test, type Page } from "@playwright/test";

async function loginStudent(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill("e2e.student@example.com");
  await page.getByLabel("密码").fill("E2E student password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
}

async function dismissPetBubble(page: Page): Promise<void> {
  const close = page.locator(".page-page-pet__close");
  if (await close.count()) await close.click();
}

test("页页桌宠：侧栏吸附、轻量入口、专注控制、书签册与学习伙伴设置", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 900 });
  await loginStudent(page);
  await page.goto("/");
  await page.waitForLoadState("networkidle");

  const pet = page.locator(".page-page-pet");
  await expect(pet).toBeVisible();
  await expect(pet).toHaveClass(/page-page-pet--docked/);
  const box = await pet.boundingBox();
  expect(box).not.toBeNull();
  expect(box!.x + box!.width).toBeLessThanOrEqual(232);

  // 吸附时气泡也留在侧栏内，不伸进右侧正文（正文起点约 264）。
  const bubble = page.locator(".page-page-pet__bubble");
  if (!(await bubble.isVisible())) await pet.locator(".page-page-pet__mover").click();
  await expect(bubble).toBeVisible();
  const bubbleBox = await bubble.boundingBox();
  expect(bubbleBox!.x + bubbleBox!.width).toBeLessThanOrEqual(264);

  // “⋯”按钮悬停出现；键盘打开、Esc 关闭并归还焦点。
  await pet.hover();
  const more = page.locator(".page-page-pet__more");
  await expect(more).toBeVisible();
  await more.click();
  const menu = page.locator(".page-page-pet__menu");
  await expect(menu).toBeVisible();
  await expect(menu.locator("button")).toHaveText([/今日任务/, /开始专注/, /问页页/, /更多/]);
  await expect(menu.getByRole("button", { name: "问页页", exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);
  await expect
    .poll(() =>
      page.evaluate(() => document.activeElement?.classList.contains("page-page-pet__more") ?? false),
    )
    .toBe(true);

  // 专注计时：预设 → 计时胶囊 → 暂停/继续 → 关闭形象仍计时 → 恢复 → 结束。
  await page.locator(".page-page-pet__mover").click({ button: "right" });
  await menu.getByRole("button", { name: "开始专注", exact: true }).click();
  const panel = page.locator(".page-page-pet__timer-panel");
  await expect(panel).toBeVisible();
  await expect(panel.locator(".page-page-pet__timer-preset")).toHaveText([
    "15 分钟",
    "25 分钟",
    "45 分钟",
  ]);
  await panel.getByRole("button", { name: "15 分钟" }).click();
  await expect(pet).toHaveAttribute("data-action", "read");
  const timer = page.locator(".page-page-pet__timer");
  await expect(timer).toContainText("专注 1");
  await dismissPetBubble(page);
  await timer.click();
  await expect(panel).toBeVisible();
  await panel.getByRole("button", { name: "暂停", exact: true }).click();
  await expect(timer).toHaveClass(/page-page-pet__timer--paused/);
  await panel.getByRole("button", { name: "继续", exact: true }).click();
  await expect(timer).not.toHaveClass(/page-page-pet__timer--paused/);
  await page.keyboard.press("Escape");

  await pet.hover();
  await more.click();
  await menu.getByRole("button", { name: /更多/ }).click();
  await menu.getByRole("button", { name: "关闭桌宠" }).click();
  await expect(pet).toHaveCount(0);
  const restore = page.locator(".page-page-pet__restore");
  await expect(restore).toContainText("专注 1");
  await restore.click();
  await expect(pet).toBeVisible();
  await expect(page.locator(".page-page-pet__timer")).toContainText("专注 1");
  await dismissPetBubble(page);
  await page.locator(".page-page-pet__timer").click();
  await panel.getByRole("button", { name: "结束专注" }).click();
  await expect(page.locator(".page-page-pet__timer")).toHaveCount(0);

  // 书签收集册：九枚不同造型书签、本机说明，Tab 焦点留在弹层内。
  await pet.hover();
  await more.click();
  await menu.getByRole("button", { name: /更多/ }).click();
  await menu.getByRole("button", { name: /书签收集册/ }).click();
  const book = page.locator(".page-page-pet__book");
  await expect(book).toBeVisible();
  await expect(book.locator(".pet-sticker")).toHaveCount(9);
  await expect(book.locator(".pet-bookmark")).toHaveCount(9);
  await expect(book).toContainText("收藏保存在本机，只对当前账号生效");
  for (let index = 0; index < 4; index += 1) {
    await page.keyboard.press("Tab");
    const inside = await page.evaluate(() =>
      Boolean(document.querySelector(".page-page-pet__book")?.contains(document.activeElement)),
    );
    expect(inside).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(book).toHaveCount(0);

  // 学习伙伴设置：仅首页显示、总开关与主动程度。
  await page.goto("/settings?section=companion");
  await page.waitForLoadState("networkidle");
  const card = page.locator("#settings-companion");
  await expect(card).toBeVisible();
  await expect(card.getByRole("button", { name: "安静" })).toBeVisible();
  await card.getByRole("button", { name: "仅首页显示" }).click();
  await page.goto("/history");
  await page.waitForLoadState("networkidle");
  await expect(page.locator(".page-page-pet")).toHaveCount(0);
  await page.goto("/");
  await expect(page.locator(".page-page-pet")).toBeVisible();
  await page.goto("/settings?section=companion");
  await page.waitForLoadState("networkidle");
  await card.getByRole("button", { name: "全站跟随" }).click();
  await card.locator("#settings-pet-enabled").uncheck();
  await expect(page.locator(".page-page-pet")).toHaveCount(0);
  await expect(page.locator(".page-page-pet__restore")).toBeVisible();
  await page.locator(".page-page-pet__restore").click();
  await expect(page.locator(".page-page-pet")).toBeVisible();
  await card.getByRole("button", { name: "标准" }).click();

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
});
