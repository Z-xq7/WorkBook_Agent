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

test("管理员查看只读的用量与运行参数页", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill("e2e.admin@example.com");
  await page.getByLabel("密码").fill("E2E admin password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);

  const adminNav = page.getByRole("navigation", { name: "主导航" });
  await adminNav.getByRole("link", { name: "用量与参数", exact: true }).click();
  await expect(page).toHaveURL(/\/admin\/usage$/);

  await expect(
    page.getByRole("heading", { name: "用量与运行参数", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".usage-summary .usage-stat")).toHaveCount(4);
  await expect(
    page.getByRole("heading", { name: "按功能用量", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "按模型用量", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "运行参数（只读）", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "难度标定观测", exact: true }),
  ).toBeVisible();

  // 阈值只读展示：不提供任何可编辑控件。
  const config = page.locator(".usage-config__list");
  await expect(config).toContainText("助手月度成本保护阈值");
  await expect(config).toContainText("反馈自动停用阈值");
  await expect(
    page.locator(".usage-config input, .usage-config select, .usage-config textarea"),
  ).toHaveCount(0);

  await page.getByRole("button", { name: "近 90 天", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "近 90 天", exact: true }),
  ).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".usage-summary")).toContainText("共 90 天");

  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await expectNoHorizontalOverflow(page);
  }
});
