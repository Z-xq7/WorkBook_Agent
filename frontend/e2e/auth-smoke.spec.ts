import { expect, test } from "@playwright/test";

const student = {
  login: "e2e.student@example.com",
  password: "E2E student password 2026",
};
const admin = {
  login: "e2e.admin@example.com",
  password: "E2E admin password 2026",
};

test("student and administrator complete the local authentication journey", async ({
  page,
  context,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "个性化练习册" })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);

  await page.setViewportSize({ width: 375, height: 812 });
  await expect(page.locator("#login")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);

  await page.locator("#login").fill(student.login);
  await page.locator("#password").fill(student.password);
  const loginResponsePromise = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/auth/login") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "登录", exact: true }).click();
  const loginResponse = await loginResponsePromise;
  expect(loginResponse.status()).toBe(200);
  const accessToken = (await loginResponse.json()).access_token as string;
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("heading", { name: /欢迎回来/ })).toBeVisible();

  await page.reload();
  await expect(page.getByRole("heading", { name: /欢迎回来/ })).toBeVisible();
  expect(page.url()).not.toContain(accessToken);

  const storage = await page.evaluate(() => ({
    local: Object.values(localStorage),
    session: Object.values(sessionStorage),
    readableCookie: document.cookie,
  }));
  expect(JSON.stringify(storage)).not.toContain(accessToken);
  expect(storage.readableCookie).not.toContain("refresh_token");
  const refreshCookie = (await context.cookies()).find(
    (cookie) => cookie.name === "refresh_token",
  );
  expect(refreshCookie?.httpOnly).toBe(true);
  expect((await context.cookies()).some((cookie) => cookie.name === "access_token")).toBe(false);

  await page.goto("/admin");
  await expect(page).toHaveURL(/\/$/);
  await page.locator(".sidebar-user__avatar").click();
  await page.locator(".user-menu").getByRole("menuitem", { name: "退出登录" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "个性化练习册" })).toBeVisible();
  await page.reload();
  await expect(page).toHaveURL(/\/login$/);

  await page.goto("/admin");
  await expect(page).toHaveURL(/\/login$/);
  await page.locator("#login").fill(admin.login);
  await page.locator("#password").fill(admin.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole("heading", { name: "管理首页", exact: true })).toBeVisible();
});

