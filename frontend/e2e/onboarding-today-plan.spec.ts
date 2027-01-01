import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";

const frontendRoot = resolve(fileURLToPath(new URL("..", import.meta.url)));
const repositoryRoot = resolve(frontendRoot, "..");
const backendRoot = resolve(repositoryRoot, "backend");
const python = resolve(repositoryRoot, ".venv", "Scripts", "python.exe");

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

test("新生首页展示三步引导与今日任务卡，关闭引导后记住选择", async ({
  page,
  request,
}) => {
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const studentLogin = `e2e-onboarding-${suffix}@example.com`;
  const studentPassword = "E2E onboarding password 2026";
  createStudentAccount(studentLogin, studentPassword);

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { login: studentLogin, password: studentPassword },
  });
  expect(loginResponse.status()).toBe(200);
  const token = (await loginResponse.json()).access_token as string;
  const planResponse = await request.get("/api/v1/me/today-plan", {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(planResponse.status(), await planResponse.text()).toBe(200);
  const plan = (await planResponse.json()) as {
    primary: { action: string; label: string; reason: string; path: string };
    status: string;
    onboarding: { completed: boolean; steps: { key: string; done: boolean }[] };
  };
  expect([
    "continue_exercise",
    "review_wrong",
    "recommendation",
    "generate",
  ]).toContain(plan.primary.action);
  expect(plan.status).toBe("not_started");
  expect(plan.onboarding.completed).toBe(false);
  expect(plan.onboarding.steps.map((step) => step.key)).toEqual([
    "generate",
    "practice",
    "review",
  ]);
  expect(plan.onboarding.steps.every((step) => !step.done)).toBe(true);

  await page.goto("/login");
  await page.locator("#login").fill(studentLogin);
  await page.locator("#password").fill(studentPassword);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);

  // 三步引导：未完成时三步都可点，关闭后写入本地记忆。
  const onboarding = page.locator(".home-onboarding");
  await expect(onboarding).toBeVisible();
  await expect(
    onboarding.getByRole("heading", { name: "新手三步", exact: true }),
  ).toBeVisible();
  await expect(onboarding.locator(".home-onboarding__step")).toHaveCount(3);
  for (const title of [
    "生成第一套练习",
    "练习模式逐题作答并看错题解析",
    "完成一次今日错题复习",
  ]) {
    await expect(onboarding.locator(".home-onboarding__link", { hasText: title })).toBeVisible();
  }
  await expect(onboarding.locator(".home-onboarding__step.is-done")).toHaveCount(0);
  // 紧凑单行：三步同一行、步宽随内容不撑满，状态小标签紧跟标题，整卡高度控制在 96px 左右。
  const onboardingBox = await onboarding.boundingBox();
  expect(onboardingBox).not.toBeNull();
  expect(onboardingBox!.height).toBeLessThanOrEqual(104);
  const stepBoxes = await onboarding.locator(".home-onboarding__step").evaluateAll((nodes) =>
    nodes.map((node) => {
      const rect = node.getBoundingClientRect();
      return { x: rect.x, y: rect.y, width: rect.width };
    }),
  );
  expect(stepBoxes).toHaveLength(3);
  expect(new Set(stepBoxes.map((box) => Math.round(box.y))).size).toBe(1);
  for (const box of stepBoxes) {
    expect(box.width).toBeLessThan(onboardingBox!.width * 0.4);
  }
  const stepsRight = Math.max(...stepBoxes.map((box) => box.x + box.width));
  expect(stepsRight).toBeLessThanOrEqual(onboardingBox!.x + onboardingBox!.width - 20);
  const stepsTotalWidth = stepsRight - Math.min(...stepBoxes.map((box) => box.x));
  expect(stepsTotalWidth).toBeLessThanOrEqual(820);
  await onboarding.getByRole("button", { name: "关闭引导", exact: true }).click();
  await expect(onboarding).toHaveCount(0);
  await page.reload();
  await expect(page.locator(".home-task-card")).toBeVisible();
  await expect(page.locator(".home-onboarding")).toHaveCount(0);

  // 今日任务卡与接口主导行动一致：主按钮文案、理由与跳转路径都来自 today-plan。
  const taskCard = page.locator(".home-task-card");
  await expect(taskCard.locator(".home-task-card__reason")).toHaveText(plan.primary.reason);
  await expect(taskCard.locator(".home-task-card__cta")).toHaveText(plan.primary.label);
  await taskCard.locator(".home-task-card__cta").click();
  await expect(page).toHaveURL(
    (url) => `${url.pathname}${url.search}` === plan.primary.path,
  );
});
