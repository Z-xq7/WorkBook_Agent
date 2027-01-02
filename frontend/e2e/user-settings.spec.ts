import { readFile } from "node:fs/promises";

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
const DEFAULT_PROFILE = {
  nickname: null,
  gender: "unspecified",
  age: null,
  email: null,
  student_no: null,
};
const DEFAULT_PREFERENCES = {
  daily_goal: 15,
  default_question_count: 15,
  default_difficulty: "auto",
  reference_mastery_enabled: true,
  default_question_type_counts: null,
  feedback_notice_enabled: true,
  review_due_notice_enabled: true,
  daily_reminder_enabled: false,
  daily_reminder_time: null,
};

async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  await expect
    .poll(() =>
      page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    )
    .toBe(true);
}

async function signIn(
  page: Page,
  login: string,
  password: string,
): Promise<void> {
  await page.goto("/login");
  await page.locator("#login").fill(login);
  await page.locator("#password").fill(password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
}

async function restoreStudentAccount(
  request: APIRequestContext,
  state: { suffix: string; passwordChanged: boolean; newPassword: string },
): Promise<void> {
  let login = await request.post("/api/v1/auth/login", {
    data: {
      login: student.login,
      password: state.passwordChanged ? state.newPassword : student.password,
    },
  });
  let passwordChanged = state.passwordChanged;
  if (!login.ok() && passwordChanged) {
    login = await request.post("/api/v1/auth/login", {
      data: { login: student.login, password: student.password },
    });
    passwordChanged = false;
  }
  if (!login.ok()) return;
  const headers = {
    Authorization: `Bearer ${(await login.json()).access_token as string}`,
  };
  await request.post("/api/v1/me/deletion/cancel", { headers });
  await request.put("/api/v1/me/profile", {
    headers,
    data: DEFAULT_PROFILE,
  });
  const prefs = await request.put("/api/v1/me/preferences", {
    headers,
    data: DEFAULT_PREFERENCES,
  });
  expect(prefs.ok(), await prefs.text()).toBe(true);
  if (passwordChanged) {
    const restored = await request.post("/api/v1/me/password", {
      headers,
      data: {
        current_password: state.newPassword,
        new_password: student.password,
      },
    });
    expect(restored.status(), await restored.text()).toBe(204);
  }
  const original = await request.post("/api/v1/auth/login", {
    data: { login: student.login, password: student.password },
  });
  expect(original.ok()).toBe(true);
}

test("student manages menu, profile, preferences, export, password and deletion", async ({
  page,
  request,
}) => {
  const suffix = Date.now().toString(36);
  const nickname = `曾同学${suffix.slice(-4)}`;
  const email = `e2e-settings-${suffix}@example.com`;
  const newPassword = "E2E student password 2026 new";
  const state = { suffix, passwordChanged: false, newPassword };
  const adminLogin = await request.post("/api/v1/auth/login", {
    data: { login: admin.login, password: admin.password },
  });
  expect(adminLogin.ok()).toBe(true);
  const adminHeaders = {
    Authorization: `Bearer ${(await adminLogin.json()).access_token as string}`,
  };
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: {
      code: `e2e-settings-${suffix}`,
      name: `设置测试课程-${suffix}`,
      sort_order: 0,
    },
  });
  expect(subject.status(), await subject.text()).toBe(201);

  try {
    await page.setViewportSize({ width: 1366, height: 900 });
    await signIn(page, student.login, student.password);
    await expect(page.locator(".shell-topbar")).toHaveCount(0);
    await expect(page.locator(".sidebar-user__avatar")).toBeVisible();
    await expect(page.locator(".sidebar-user__notice")).toHaveAttribute(
      "aria-label",
      "消息提示",
    );

    await page.locator(".sidebar-user__avatar").click();
    const menu = page.locator(".user-menu");
    await expect(menu).toBeVisible();
    const menuBox = await menu.boundingBox();
    const avatarBox = await page.locator(".sidebar-user__avatar").boundingBox();
    expect(menuBox).not.toBeNull();
    expect(avatarBox).not.toBeNull();
    // 账号菜单改为贴左下角头像上方弹出。
    expect(menuBox!.x).toBeLessThan(120);
    expect(menuBox!.y + menuBox!.height).toBeLessThanOrEqual(avatarBox!.y + 1);
    await expect(menu).toContainText("我的组卷");
    await expect(menu).toContainText("错题本");
    await expect(menu).toContainText("学情报告");
    await expect(menu).toContainText("个人设置");
    await expect(menu).not.toContainText("管理端");
    await expect(menu).not.toContainText("深色模式");
    await menu.getByRole("menuitem", { name: "个人设置" }).click();
    await expect(page).toHaveURL(/\/settings$/);
    await expect(page.getByRole("heading", { name: "个人设置", exact: true })).toBeVisible();
    await expect(page.locator(".settings-card")).toHaveCount(6);
    await expectNoHorizontalOverflow(page);

    // 个人资料：保存后立即同步到顶栏与侧栏。
    await page.locator("#settings-nickname").fill(nickname);
    await page
      .locator("#settings-profile")
      .getByRole("button", { name: "女", exact: true })
      .click();
    await page.locator("#settings-age").fill("20");
    await page.locator("#settings-student-no").fill("2023013419");
    await page.getByRole("button", { name: "保存资料" }).click();
    await expect(page.locator("#settings-profile [role='status']")).toHaveText("资料已保存");
    await expect(page.locator(".sidebar-user__avatar")).toHaveAttribute("title", nickname);
    await expect(page.locator(".sidebar-user .account__identity span").first()).toHaveText(
      nickname,
    );

    // 绑定联系邮箱。
    await page.getByRole("tab", { name: "账号与安全" }).click();
    await page.locator("#settings-email").fill(email);
    await page.getByRole("button", { name: "保存邮箱" }).click();
    await expect(page.locator("#settings-security [role='status']")).toHaveText("邮箱已保存");

    // 学习偏好生效到智能出题默认值。
    await page.getByRole("tab", { name: "学习偏好" }).click();
    await page.locator("#settings-daily-goal").fill("25");
    await page.locator("#settings-default-count").fill("8");
    await page
      .locator("#settings-preferences")
      .getByRole("button", { name: "基础", exact: true })
      .click();
    await page.locator("#settings-type-counts-enabled").check();
    await expect(page.locator("#settings-type-count-single_choice")).toHaveValue("8");
    await page.locator("#settings-type-count-short_answer").fill("2");
    await page.locator("#settings-type-count-coding").fill("1");
    await page.locator("#settings-reference-mastery").uncheck();
    await expect(page.locator('[data-testid="settings-type-counts-total"]')).toContainText(
      "合计 11 题",
    );
    await page.getByRole("button", { name: "保存学习偏好" }).click();
    await expect(page.locator("#settings-preferences [role='status']")).toHaveText(
      "学习偏好已保存",
    );
    await page.goto("/generate");
    await expect(page.locator("#generation-difficulty")).toHaveValue("basic");
    await expect(page.locator('input[name="count-single_choice"]')).toHaveValue("8");
    await expect(page.locator('input[name="count-short_answer"]')).toHaveValue("2");
    await expect(page.locator('input[name="count-coding"]')).toHaveValue("1");

    // 通知提醒与首页每日目标、提醒条。
    await page.goto("/settings");
    await page.getByRole("tab", { name: "学习偏好" }).click();
    await expect(page.locator("#settings-reference-mastery")).not.toBeChecked();
    await page.getByRole("tab", { name: "通知提醒" }).click();
    await expect(page.locator("#settings-review-due-notice")).toBeChecked();
    await page.locator("#settings-review-due-notice").uncheck();
    await page.locator("#settings-reminder-enabled").check();
    await page.locator("#settings-reminder-time").fill("00:00");
    await page.getByRole("button", { name: "保存通知设置" }).click();
    await expect(page.locator("#settings-notifications [role='status']")).toHaveText(
      "通知设置已保存",
    );
    await page.reload();
    await page.getByRole("tab", { name: "学习偏好" }).click();
    await expect(page.locator("#settings-review-due-notice")).not.toBeChecked();
    await expect(page.locator("#settings-type-counts-enabled")).toBeChecked();
    await expect(page.locator("#settings-type-count-short_answer")).toHaveValue("2");
    await page.goto("/");
    await expect(page.locator(".home-task-stat--goal")).toContainText("/ 25 题");
    // 首页只显示一条优先级最高的横幅：共享学生可能残留未读反馈，先标为已读再看提醒。
    await expect(page.locator(".home-notice")).toHaveCount(1);
    const feedbackNotice = page.locator(".home-feedback-notice");
    if ((await feedbackNotice.count()) > 0) {
      await feedbackNotice.getByRole("button", { name: "全部标为已读" }).click();
      await expect(feedbackNotice).toHaveCount(0);
    }
    await expect(page.locator(".home-reminder")).toBeVisible();
    await expect(page.locator(".home-reminder")).toContainText("00:00");

    // 导出 JSON 附件并核对关键内容与脱敏。
    await page.goto("/settings");
    await page.getByRole("tab", { name: "数据与隐私" }).click();
    // 「当前密码」输入框与「申请注销账号」按钮留出间距，不再贴边或重叠。
    const deletionPasswordBox = await page
      .locator("#settings-deletion-password")
      .boundingBox();
    const deleteAccountBox = await page
      .getByRole("button", { name: "申请注销账号", exact: true })
      .boundingBox();
    expect(deletionPasswordBox).not.toBeNull();
    expect(deleteAccountBox).not.toBeNull();
    expect(deleteAccountBox!.y - (deletionPasswordBox!.y + deletionPasswordBox!.height)).toBeGreaterThanOrEqual(10);
    const downloadPromise = page.waitForEvent("download");
    await page.getByRole("button", { name: "导出我的数据（JSON）" }).click();
    const download = await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/^workbook-data-\d{8}\.json$/);
    const downloadPath = await download.path();
    expect(downloadPath).toBeTruthy();
    const raw = await readFile(downloadPath!, "utf8");
    const exported = JSON.parse(raw) as {
      profile: { nickname: string | null };
      preferences: {
        daily_goal: number;
        reference_mastery_enabled: boolean;
        default_question_type_counts: Record<string, number> | null;
        review_due_notice_enabled: boolean;
      };
    };
    expect(exported.profile.nickname).toBe(nickname);
    expect(exported.preferences.daily_goal).toBe(25);
    expect(exported.preferences.reference_mastery_enabled).toBe(false);
    expect(exported.preferences.default_question_type_counts).toEqual({
      single_choice: 8,
      multiple_choice: 0,
      judge: 0,
      fill_blank: 0,
      code_fill: 0,
      short_answer: 2,
      coding: 1,
    });
    expect(exported.preferences.review_due_notice_enabled).toBe(false);
    expect(raw).not.toContain("password_hash");
    expect(raw).not.toContain("api_key");
    expect(raw).not.toContain("cipher");
    await expect(page.locator("#settings-privacy [role='status']")).toHaveText(
      "已开始下载学习数据",
    );

    // 修改密码后以新密码重新登录。
    await page.getByRole("tab", { name: "账号与安全" }).click();
    await page.locator("#settings-current-password").fill(student.password);
    await page.locator("#settings-new-password").fill(newPassword);
    await page.locator("#settings-confirm-password").fill(newPassword);
    await page.getByRole("button", { name: "修改密码" }).click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.locator("#login")).toBeVisible();
    await expect(page.locator(".form-notice")).toContainText("密码已修改");
    state.passwordChanged = true;
    await signIn(page, student.login, newPassword);

    // 申请注销后立即退出，冷静期内重新登录可撤销。
    await page.goto("/settings");
    await page.getByRole("tab", { name: "数据与隐私" }).click();
    await page.locator("#settings-deletion-password").fill(newPassword);
    await page.getByRole("button", { name: "申请注销账号" }).click();
    await expect(page.locator(".settings-confirm-box")).toContainText("30 天内重新登录可撤销");
    await page.getByRole("button", { name: "确认注销", exact: true }).click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.locator(".form-notice")).toContainText("注销申请已提交");
    await signIn(page, student.login, newPassword);
    const banner = page.locator(".account-pending-banner");
    await expect(banner).toBeVisible();
    await expect(banner).toContainText("30 天内重新登录可撤销");
    await banner.getByRole("button", { name: "撤销注销", exact: true }).click();
    await expect(banner).toHaveCount(0);
    await page.reload();
    await expect(page.locator(".account-pending-banner")).toHaveCount(0);

    // 375 与 320 视图：顶栏隐藏、侧栏头像打开同一菜单，设置页无横向溢出。
    for (const viewport of [
      { width: 375, height: 812 },
      { width: 320, height: 720 },
    ]) {
      await page.setViewportSize(viewport);
      await page.goto("/settings");
      await expect(page.locator(".settings-card")).toHaveCount(6);
      await expectNoHorizontalOverflow(page);
      await page.locator(".sidebar-user__avatar").click();
      const mobileMenu = page.locator(".user-menu");
      await expect(mobileMenu).toBeVisible();
      const box = await mobileMenu.boundingBox();
      expect(box).not.toBeNull();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(viewport.width);
      await page.keyboard.press("Escape");
      await expect(mobileMenu).toHaveCount(0);
    }
  } finally {
    await restoreStudentAccount(request, state);
  }
});

test("administrator sees admin shortcuts in the menu and cannot self-delete", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 900 });
  await page.goto("/login");
  await page.locator("#login").fill(admin.login);
  await page.locator("#password").fill(admin.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);

  await page.locator(".sidebar-user__avatar").click();
  const menu = page.locator(".user-menu");
  await expect(menu).toBeVisible();
  await expect(menu).not.toContainText("管理端");
  for (const [name, href] of [
    ["题目审核", "/admin/review"],
    ["题库统计", "/admin/question-stats"],
    ["预置卷管理", "/admin/preset-papers"],
  ] as const) {
    await expect(menu.getByRole("menuitem", { name })).toHaveAttribute("href", href);
  }
  await menu.getByRole("menuitem", { name: "个人设置" }).click();
  await expect(page).toHaveURL(/\/settings$/);
  await expect(page.locator("#settings-privacy")).toContainText("管理员账号不支持自助注销");
  await expect(page.getByRole("button", { name: "申请注销账号" })).toHaveCount(0);
  await expect(page.locator("#settings-deletion-password")).toHaveCount(0);

  await page.locator(".sidebar-user__avatar").click();
  await page.locator(".user-menu").getByRole("menuitem", { name: "题目审核" }).click();
  await expect(page).toHaveURL(/\/admin\/review$/);
  await expectNoHorizontalOverflow(page);

  await page.setViewportSize({ width: 320, height: 720 });
  await page.goto("/settings");
  await expect(page.locator(".settings-card")).toHaveCount(6);
  await expectNoHorizontalOverflow(page);
  await page.locator(".sidebar-user__avatar").click();
  await page.locator(".user-menu").getByRole("menuitem", { name: "退出登录" }).click();
  await expect(page).toHaveURL(/\/login$/);
});
