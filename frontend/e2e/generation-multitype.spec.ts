import { expect, test } from "@playwright/test";
import type { APIRequestContext, Page } from "@playwright/test";

const admin = {
  login: "e2e.admin@example.com",
  password: "E2E admin password 2026",
};
const student = {
  login: "e2e.student@example.com",
  password: "E2E student password 2026",
};

async function loginStudent(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(student.login);
  await page.getByLabel("密码").fill(student.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
}

async function selectGenerationPoint(page: Page, pointName: string): Promise<void> {
  const input = page
    .locator(".generation-point-option")
    .filter({ hasText: pointName })
    .locator('input[type="checkbox"]');
  if (!(await input.isVisible())) {
    await page
      .locator(".generation-chapter")
      .filter({ hasText: pointName })
      .locator(".generation-chapter__head > button")
      .click();
  }
  await input.check();
}

async function createGenerationScope(request: APIRequestContext): Promise<{
  subjectId: string;
  pointName: string;
}> {
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const pointName = `混合题型-${suffix}`;
  const adminLogin = await request.post("/api/v1/auth/login", { data: admin });
  expect(adminLogin.status()).toBe(200);
  const adminHeaders = {
    Authorization: `Bearer ${(await adminLogin.json()).access_token as string}`,
  };
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: {
      code: `e2e-mixed-${suffix}`,
      name: `混合题型课程-${suffix}`,
      sort_order: 0,
    },
  });
  expect(subject.status()).toBe(201);
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      code: "loops",
      name: "循环结构",
      sort_order: 0,
    },
  });
  expect(chapter.status()).toBe(201);
  const point = await request.post(
    "/api/v1/admin/knowledge/knowledge-points",
    {
      headers: adminHeaders,
      data: {
        subject_id: subjectId,
        chapter_id: (await chapter.json()).id,
        code: `loops.mixed.${suffix}`,
        name: pointName,
        reference_difficulty: "basic",
        bloom_levels: ["understand", "apply"],
        sort_order: 0,
      },
    },
  );
  expect(point.status()).toBe(201);
  return { subjectId, pointName };
}

test("student selects five objective types and answers the mixed exercise", async ({
  page,
  request,
}) => {
  const { subjectId, pointName } = await createGenerationScope(request);

  await loginStudent(page);
  await page.goto("/generate");
  await expect(
    page.getByRole("heading", { name: "智能出题" }),
  ).toBeVisible();
  await page.getByLabel("课程").selectOption(subjectId);
  await selectGenerationPoint(page, pointName);

  const counts: Array<[string, string]> = [
    ["single_choice", "1"],
    ["multiple_choice", "1"],
    ["judge", "1"],
    ["fill_blank", "1"],
    ["code_fill", "1"],
  ];
  for (const [type, count] of counts) {
    await page.locator(`input[name="count-${type}"]`).fill(count);
  }
  await expect(page.getByTestId("generation-count-summary")).toContainText(
    "合计 5 题",
  );
  for (const width of [1366, 375, 320]) {
    await page.setViewportSize({ width, height: 812 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }
  await page.setViewportSize({ width: 1280, height: 720 });

  const createResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/v1/generation-tasks") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "确认配置并生成" }).click();
  const created = await createResponse;
  expect(created.status()).toBe(202);
  const requestBody = created.request().postDataJSON() as {
    question_counts: Record<string, number>;
  };
  expect(requestBody.question_counts).toEqual({
    single_choice: 1,
    multiple_choice: 1,
    judge: 1,
    fill_blank: 1,
    code_fill: 1,
  });

  await expect(
    page.getByRole("heading", { name: "生成完成" }),
  ).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".ready-question")).toHaveCount(5);
  const readyList = page.locator(".ready-question-list");
  for (const label of ["单选题", "多选题", "判断题", "填空题", "代码填空题"]) {
    await expect(readyList).toContainText(label);
  }

  await page.getByRole("link", { name: "开始作答" }).click();
  await expect(page).toHaveURL(/\/exercises\//);
  await expect(
    page.getByRole("heading", { name: "第 1 题", exact: true }),
  ).toBeVisible();

  // 第 1 题：单选，选 A
  await expect(page.locator(".exercise-question .section-label")).toContainText(
    "单选题",
  );
  await page.locator(".exercise-option").first().click();
  await page.getByRole("button", { name: "下一题" }).click();

  // 第 2 题：多选，选 A、B
  await expect(page.locator(".exercise-question .section-label")).toContainText(
    "多选题",
  );
  await page.locator(".exercise-option").nth(0).click();
  await page.locator(".exercise-option").nth(1).click();
  await page.getByRole("button", { name: "下一题" }).click();

  // 第 3 题：判断，选择“正确”
  await expect(page.locator(".exercise-question .section-label")).toContainText(
    "判断题",
  );
  await page.locator(".exercise-option").first().click();
  await page.getByRole("button", { name: "下一题" }).click();

  // 第 4 题：填空，两个空
  await expect(page.locator(".exercise-question .section-label")).toContainText(
    "填空题",
  );
  await page.getByLabel("第 1 空").fill("1");
  await page.getByLabel("第 2 空").fill("4");
  await page.getByRole("button", { name: "下一题" }).click();

  // 第 5 题：代码填空，使用等宽多行输入
  await expect(page.locator(".exercise-question .section-label")).toContainText(
    "代码填空题",
  );
  await expect(page.locator("textarea.exercise-code-input")).toHaveCount(2);
  await page.getByLabel("第 1 空").fill("break");
  await page.getByLabel("第 2 空").fill("continue");
  for (const width of [375, 320]) {
    await page.setViewportSize({ width, height: 812 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }
  await page.setViewportSize({ width: 1280, height: 720 });

  await page.getByRole("button", { name: "提交整卷" }).click();
  await expect(page).toHaveURL(/\/exercises\/[^/]+\/result/);
  await expect(page.locator(".result-summary")).toContainText("5 / 5");
});
