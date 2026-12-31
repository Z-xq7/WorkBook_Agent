import { expect, test } from "@playwright/test";

const admin = {
  login: "e2e.admin@example.com",
  password: "E2E admin password 2026",
};
const student = {
  login: "e2e.student@example.com",
  password: "E2E student password 2026",
};

test("administrator maintains a knowledge graph and imports a CSV course", async ({
  page,
}) => {
  const suffix = Date.now().toString(36);
  const courseCode = `e2e-graph-${suffix}`;
  const courseName = `端到端结构-${suffix}`;
  const chapterCode = "loops";
  const chapterName = "循环结构";
  const firstCode = "loops.for";
  const firstName = "遍历循环";
  const secondCode = "loops.break";
  const secondName = "停止循环";

  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(admin.login);
  await page.getByLabel("密码").fill(admin.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await page.getByRole("link", { name: "进入知识体系管理" }).click();
  await expect(page).toHaveURL(/\/admin\/knowledge$/);
  await expect(page.getByRole("heading", { name: "管理课程知识图谱" })).toBeVisible();
  await page.setViewportSize({ width: 1366, height: 768 });
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
  await page.setViewportSize({ width: 375, height: 812 });
  await expect(page.getByRole("heading", { name: "管理课程知识图谱" })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth),
  ).toBe(true);
  await page.setViewportSize({ width: 1366, height: 768 });

  await page.getByRole("button", { name: "新建课程" }).click();
  await page.getByLabel("编码").fill(courseCode);
  await page.getByLabel("名称").fill(courseName);
  await page.getByRole("button", { name: "保存修改" }).click();
  await expect(page.locator(".knowledge-tree-panel h2")).toHaveText(courseName);

  await page.getByRole("button", { name: "新建章节" }).click();
  await page.getByLabel("编码").fill(chapterCode);
  await page.getByLabel("名称").fill(chapterName);
  await page.getByRole("button", { name: "保存修改" }).click();
  await expect(page.locator(".tree-chapter h3")).toHaveText(chapterName);

  for (const [code, name] of [
    [firstCode, firstName],
    [secondCode, secondName],
  ]) {
    await page.getByRole("button", { name: "添加考点" }).click();
    await page.getByLabel("编码").fill(code);
    await page.getByLabel("名称").fill(name);
    await page.getByLabel("理解").check();
    await page.getByRole("button", { name: "保存修改" }).click();
    await expect(
      page.locator(".point-button").filter({ hasText: name }),
    ).toBeVisible();
  }

  await page.locator(".point-button").filter({ hasText: secondName }).click();
  await page.getByLabel("先学习").selectOption({ label: `${firstName}（${firstCode}）` });
  await page.getByRole("button", { name: "添加前置关系" }).click();
  await expect(page.locator(".relation-row").filter({ hasText: firstCode })).toBeVisible();

  await page.locator(".point-button").filter({ hasText: firstName }).click();
  await page.getByLabel("先学习").selectOption({ label: `${secondName}（${secondCode}）` });
  await page.getByRole("button", { name: "添加前置关系" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "前置关系不能形成环" })).toBeVisible();

  await page.reload();
  await page.getByLabel("当前课程").selectOption({
    label: `${courseName}（${courseCode}）`,
  });
  await expect(page.locator(".knowledge-tree-panel h2")).toHaveText(courseName);
  await page.locator(".point-button").filter({ hasText: secondName }).click();
  await expect(page.getByLabel("记忆")).toBeChecked();
  await expect(page.getByLabel("理解")).toBeChecked();

  const importedCode = `e2e-import-${suffix}`;
  const importedName = `导入课程-${suffix}`;
  const row = (values: Partial<Record<number, string>>) =>
    Array.from({ length: 16 }, (_, index) => values[index] ?? "")
      .map((value) => (value.includes(",") ? `"${value}"` : value))
      .join(",");
  const csv = [
    "record_type,course_code,course_name,course_description,chapter_code,chapter_name,chapter_description,chapter_sort_order,kp_code,kp_name,kp_description,reference_difficulty,bloom_levels,kp_sort_order,prerequisite_kp_code,strength",
    row({ 0: "course", 1: importedCode, 2: importedName, 3: "导入验证课程" }),
    row({
      0: "chapter",
      4: "basics",
      5: "基础语法",
      6: "导入章节",
      7: "1",
    }),
    row({
      0: "knowledge_point",
      4: "basics",
      8: "basics.print",
      9: "输出语句",
      10: "理解输出",
      11: "basic",
      12: "remember;apply",
      13: "1",
    }),
  ].join("\n");

  await page.getByRole("button", { name: "导入课程" }).click();
  const dialog = page.getByRole("dialog", { name: "预览并导入课程" });
  await dialog.locator("input[type=file]").setInputFiles({
    name: "course.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(csv, "utf8"),
  });
  await dialog.getByRole("button", { name: "验证并预览" }).click();
  await expect(dialog.getByText("文件验证通过，可以确认导入。")).toBeVisible();
  await dialog.getByRole("button", { name: "确认导入课程" }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.locator(".knowledge-tree-panel h2")).toHaveText(importedName);

  await page.locator(".sidebar-user__avatar").click();
  await page.locator(".user-menu").getByRole("menuitem", { name: "退出登录" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("学号 / 邮箱").fill(student.login);
  await page.getByLabel("密码").fill(student.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole("link", { name: "进入知识体系管理" })).toHaveCount(0);
  await page.goto("/admin/knowledge");
  await expect(page).toHaveURL(/\/$/);
});
