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

async function login(
  page: Page,
  account: { login: string; password: string },
): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill(account.login);
  await page.getByLabel("密码").fill(account.password);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/(?:admin)?$/);
  await page.waitForLoadState("networkidle");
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
  subjectName: string;
  pointName: string;
  pointCode: string;
}> {
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const subjectName = `参考评分课程-${suffix}`;
  const pointName = `参考评分考点-${suffix}`;
  const pointCode = `loops.reference.${suffix}`;
  const adminLogin = await request.post("/api/v1/auth/login", { data: admin });
  expect(adminLogin.status()).toBe(200);
  const adminHeaders = {
    Authorization: `Bearer ${(await adminLogin.json()).access_token as string}`,
  };
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: {
      code: `e2e-reference-${suffix}`,
      name: subjectName,
      sort_order: 0,
    },
  });
  expect(subject.status()).toBe(201);
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      code: "functions",
      name: "函数与循环",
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
        code: pointCode,
        name: pointName,
        reference_difficulty: "basic",
        bloom_levels: ["understand", "apply"],
        sort_order: 0,
      },
    },
  );
  expect(point.status()).toBe(201);
  return { subjectId, subjectName, pointName, pointCode };
}

async function expectNoHorizontalOverflow(
  page: Page,
  widths: number[] = [1366, 375, 320],
): Promise<void> {
  for (const width of widths) {
    await page.setViewportSize({ width, height: 812 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= window.innerWidth,
      ),
    ).toBe(true);
  }
}

test("student answers reference questions and sees AI grading and wrong book", async ({
  page,
  request,
}) => {
  const { subjectId, subjectName, pointName, pointCode } =
    await createGenerationScope(request);

  await login(page, student);
  await page.goto("/generate");
  await expect(
    page.getByRole("heading", { name: "智能出题" }),
  ).toBeVisible();
  await page.getByLabel("课程").selectOption(subjectId);
  await selectGenerationPoint(page, pointName);

  await page.locator('input[name="count-single_choice"]').fill("3");
  await page.getByRole("button", { name: /更多题型/ }).click();
  await page.locator('input[name="count-short_answer"]').fill("1");
  await page.locator('input[name="count-coding"]').fill("1");
  await expect(page.getByTestId("generation-count-summary")).toContainText(
    "合计 5 题",
  );
  await expectNoHorizontalOverflow(page);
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
    single_choice: 3,
    short_answer: 1,
    coding: 1,
  });

  await expect(
    page.getByRole("heading", { name: "生成完成" }),
  ).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".ready-question")).toHaveCount(5);
  const readyList = page.locator(".ready-question-list");
  for (const label of ["单选题", "简答题", "代码编写题"]) {
    await expect(readyList).toContainText(label);
  }
  await expect(readyList.locator(".tag.amber").first()).toContainText("AI 参考评分");
  await expectNoHorizontalOverflow(page);
  await page.setViewportSize({ width: 1280, height: 720 });

  await page.getByRole("link", { name: "开始作答" }).click();
  await expect(page).toHaveURL(/\/exercises\//);
  await expect(
    page.getByRole("heading", { name: "第 1 题", exact: true }),
  ).toBeVisible();

  for (let index = 0; index < 3; index += 1) {
    await expect(
      page.locator(".exercise-question .section-label"),
    ).toContainText("单选题");
    await page.locator(".exercise-option").first().click();
    await page.getByRole("button", { name: "下一题" }).click();
  }

  await expect(page.locator(".exercise-question .section-label")).toContainText(
    "简答题",
  );
  await expect(page.getByLabel("简答题作答")).toBeVisible();
  await expect(page.locator(".exercise-subjective")).toContainText(
    "提交后由 AI 参考评分（0—5 分，≥3 分达标），非教师评分；评分按折算权重计入掌握度，可在个人设置关闭。",
  );
  await expectNoHorizontalOverflow(page, [375, 320]);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page
    .getByLabel("简答题作答")
    .fill("break 会结束整个循环，continue 会跳过本次循环剩余语句。");
  await page.getByRole("button", { name: "下一题" }).click();

  await expect(page.locator(".exercise-question .section-label")).toContainText(
    "代码编写题",
  );
  await expect(page.getByLabel("代码编写题作答")).toBeVisible();
  await expect(page.locator(".exercise-subjective")).toContainText(
    "代码编写题不执行代码；提交后由 AI 参考评分（0—5 分，≥3 分达标）",
  );
  await expectNoHorizontalOverflow(page, [375, 320]);
  await page.setViewportSize({ width: 1280, height: 720 });
  // 代码编辑器：行号、Python 高亮、加高输入区、占位提示与 Tab 缩进
  const codingEditor = page.getByLabel("代码编写题作答");
  await expect(page.locator(".code-editor--editor .code-editor__lineno").first()).toHaveText("1");
  await expect(page.locator(".code-editor__placeholder")).toContainText(
    "在这里编写 Python 代码",
  );
  const editorBox = await page.locator(".code-editor--editor").boundingBox();
  expect(editorBox).not.toBeNull();
  expect(editorBox!.height).toBeGreaterThanOrEqual(320);
  await codingEditor.fill("if True:\n    return 1");
  await expect(page.locator(".code-editor--editor .code-editor__lineno")).toHaveCount(2);
  await expect(
    page.locator(".code-editor--editor .code-editor__token--keyword"),
  ).toHaveText(["if", "return"]);
  await expect(
    page.locator(".code-editor--editor .code-editor__token--constant"),
  ).toHaveText(["True"]);
  await expect(page.locator(".code-editor--editor .code-editor__token--number")).toHaveText(
    ["1"],
  );
  await expect(page.locator(".code-editor__placeholder")).toHaveCount(0);
  await codingEditor.fill("if True:");
  await codingEditor.focus();
  await codingEditor.press("End");
  await codingEditor.press("Tab");
  await expect(codingEditor).toHaveValue("if True:    ");
  await codingEditor.fill("不知道");

  await page.getByRole("button", { name: "提交整卷" }).click();
  await expect(page).toHaveURL(/\/exercises\/[^/]+\/result/);
  // 结果页逐题列表默认收起，展开全部后再核对完整题干、代码与参考评分明细。
  await page.locator(".result-toggle-all").click();

  await expect(page.getByText("AI 参考评分 4 / 5").first()).toBeVisible({
    timeout: 25_000,
  });
  await expect(page.getByText("AI 参考评分 2 / 5").first()).toBeVisible();
  await expect(page.locator(".reference-progress-card")).toHaveCount(0);
  await expect(page.locator(".reference-grade-detail")).toHaveCount(2);
  await expect(page.locator(".reference-grade-detail").first()).toContainText(
    "AI 参考评分，非教师评分；代码编写题不执行代码。",
  );
  await expect(page.locator(".result-summary")).toContainText("4 / 5");
  await expect(page.getByText("参考达标（≥3 分）").first()).toBeVisible();
  await expect(page.getByText("参考待加强（<3 分）").first()).toBeVisible();
  await expect(page.locator(".result-summary")).toContainText(/答错\s*1/);
  await expect(page.locator(".result-next-card")).toContainText(
    "本次有 1 道错题",
  );
  await expect(page.locator("pre.result-code-block").first()).toBeVisible();
  await expect(page.locator(".reference-point-list").first()).toBeVisible();
  await expect(page.getByText("评分理由：").first()).toBeVisible();
  await expectNoHorizontalOverflow(page, [375, 320]);
  await page.setViewportSize({ width: 1280, height: 720 });

  await page.goto("/wrong");
  const wrongListItem = page
    .locator(".wrong-list-item")
    .filter({ hasText: "代码编写题" })
    .first();
  await expect(wrongListItem).toBeVisible();
  await wrongListItem.click();
  const wrongCard = page.locator(".wrong-card").filter({ hasText: "代码编写题" });
  await expect(wrongCard).toHaveCount(1);
  await expect(wrongCard).toContainText("代码编写题");
  await wrongCard
    .locator("summary")
    .filter({ hasText: "最近作答、解析与题内提示" })
    .click();
  await expect(wrongCard.locator(".reference-point-list")).toBeVisible();
  await expect(wrongCard.locator("pre.result-code-block")).toContainText(
    "def solve(nums):",
  );
  await expect(wrongCard).toContainText("参考答案");
  await expectNoHorizontalOverflow(page, [375, 320]);
  await page.setViewportSize({ width: 1280, height: 720 });

  // 管理员审核队列可以筛选并打开参考评分题详情。
  const adminContext = await page.context().browser()!.newContext();
  const adminPage = await adminContext.newPage();
  try {
    await login(adminPage, admin);
    await adminPage.goto("/admin/review");
    await adminPage.waitForLoadState("networkidle");
    await expect(
      adminPage.getByRole("heading", { name: "题目审核" }),
    ).toBeVisible({ timeout: 20_000 });
    const filters = adminPage.locator(".review-filters");
    const subjectSelect = filters
      .locator("label")
      .filter({ has: adminPage.locator("span:text-is('课程')") })
      .locator("select");
    const typeSelect = filters
      .locator("label")
      .filter({ has: adminPage.locator("span:text-is('题型')") })
      .locator("select");
    await expect(
      subjectSelect.locator("option", { hasText: subjectName }),
    ).toHaveCount(1);
    await subjectSelect.selectOption({ label: subjectName });
    await typeSelect.selectOption("short_answer");
    await filters.getByRole("button", { name: "筛选题目" }).click();
    const shortRow = adminPage
      .locator(".review-table tbody tr")
      .filter({ hasText: pointCode })
      .first();
    await expect(shortRow).toBeVisible();
    await expect(shortRow).toContainText("简答");
    await shortRow.click();
    await expect(adminPage.locator(".review-detail")).toContainText("参考要点");
    await expect(adminPage.locator(".review-detail")).toContainText("参考答案");
    await expect(
      adminPage.locator(".review-detail .reference-point-list").first(),
    ).toBeVisible();

    await typeSelect.selectOption("coding");
    await filters.getByRole("button", { name: "筛选题目" }).click();
    const codingRow = adminPage
      .locator(".review-table tbody tr")
      .filter({ hasText: pointCode })
      .first();
    await expect(codingRow).toBeVisible();
    await expect(codingRow).toContainText("代码编写");
    await codingRow.click();
    await expect(adminPage.locator(".review-detail")).toContainText("参考代码");
    await expect(
      adminPage.locator(".review-detail pre.result-code-block").first(),
    ).toBeVisible();
  } finally {
    await adminContext.close();
  }
});
