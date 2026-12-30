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

test("管理首页三张待办卡与深链筛选", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill("e2e.admin@example.com");
  await page.getByLabel("密码").fill("E2E admin password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);

  const cards = page.locator(".admin-todo-card");
  await expect(cards).toHaveCount(3);
  await expect(cards.nth(0)).toContainText("待审核题目");
  await expect(cards.nth(0)).toContainText("去审核 →");
  await expect(cards.nth(0)).toHaveAttribute("href", /\/admin\/review$/);
  await expect(cards.nth(1)).toContainText("待处理反馈");
  await expect(cards.nth(1)).toContainText("去处理 →");
  await expect(cards.nth(1)).toHaveAttribute(
    "href",
    /\/admin\/review\?queue=revision$/,
  );
  await expect(cards.nth(2)).toContainText("维护中预置卷");
  await expect(cards.nth(2)).toContainText("去查看 →");
  await expect(cards.nth(2)).toHaveAttribute(
    "href",
    /\/admin\/preset-papers\?status=maintenance$/,
  );
  await expect(page.locator(".admin-stat-card")).toHaveCount(3);

  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await expectNoHorizontalOverflow(page);
    await expect(page.locator(".admin-todo-card")).toHaveCount(3);
  }
  await page.setViewportSize({ width: 1366, height: 900 });

  await cards.nth(1).click();
  await expect(page).toHaveURL(/\/admin\/review\?queue=revision$/);
  await expect(
    page.locator('.review-tabs [role="tab"]').nth(1),
  ).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".review-pinned")).toHaveCount(0);

  await page.goto("/admin");
  await expect(page.locator(".admin-todo-card")).toHaveCount(3);
  await page.locator(".admin-todo-card").nth(2).click();
  await expect(page).toHaveURL(/\/admin\/preset-papers\?status=maintenance$/);
  await expect(
    page.locator(".preset-status-tabs [role='tab'][aria-selected='true']"),
  ).toContainText("待维护");
});
