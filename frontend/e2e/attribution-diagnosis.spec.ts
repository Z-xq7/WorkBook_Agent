import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { expect, test } from "@playwright/test";
import type { APIRequestContext } from "@playwright/test";

const frontendRoot = resolve(fileURLToPath(new URL("..", import.meta.url)));
const repositoryRoot = resolve(frontendRoot, "..");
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

function seedDiagnosisScenario(payload: object): void {
  const script = [
    "import asyncio, json, os, uuid, asyncpg",
    "async def main():",
    "    data = json.loads(os.environ['DIAGNOSIS_SCENARIO'])",
    "    url = os.environ['DATABASE_URL'].replace('postgresql+asyncpg://', 'postgresql://', 1)",
    "    connection = await asyncpg.connect(url)",
    "    try:",
    "        user_id = await connection.fetchval(\"SELECT id FROM users WHERE login='e2e.student@example.com'\")",
    "        for item in data['cases']:",
    "            await connection.execute(\"INSERT INTO masteries (id,user_id,knowledge_point_id,bloom_level,value,window_rate,version,updated_at) VALUES ($1,$2,$3::uuid,'understand',$4::numeric,0,1,now()) ON CONFLICT (user_id,knowledge_point_id,bloom_level) DO UPDATE SET value=EXCLUDED.value\", uuid.uuid4(), user_id, item['point_id'], str(item['mastery']))",
    "            await connection.execute(\"UPDATE answer_records SET attribution=NULL WHERE id=(SELECT last_answer_record_id FROM wrong_questions WHERE question_id=$1::uuid)\", item['question_id'])",
    "            if item.get('prerequisite_id'):",
    "                await connection.execute(\"INSERT INTO masteries (id,user_id,knowledge_point_id,bloom_level,value,window_rate,version,updated_at) VALUES ($1,$2,$3::uuid,'understand',$4::numeric,0,1,now()) ON CONFLICT (user_id,knowledge_point_id,bloom_level) DO UPDATE SET value=EXCLUDED.value\", uuid.uuid4(), user_id, item['prerequisite_id'], str(item['prerequisite_mastery']))",
    "                await connection.execute(\"INSERT INTO kp_relations (id,subject_id,prerequisite_id,knowledge_point_id,strength,created_by) VALUES ($1,$2,$3,$4,$5,$6) ON CONFLICT (prerequisite_id,knowledge_point_id) DO UPDATE SET strength=EXCLUDED.strength\", uuid.uuid4(), data['subject_id'], item['prerequisite_id'], item['point_id'], str(item['relation_strength']), user_id)",
    "    finally:",
    "        await connection.close()",
    "asyncio.run(main())",
  ].join("\n");
  execFileSync(python, ["-c", script], {
    env: {
      ...process.env,
      DATABASE_URL: testDatabaseUrl(),
      DIAGNOSIS_SCENARIO: JSON.stringify(payload),
    },
    encoding: "utf8",
  });
}

async function createPoint(
  request: APIRequestContext,
  headers: Record<string, string>,
  subjectId: string,
  chapterId: string,
  code: string,
  name: string,
): Promise<string> {
  const response = await request.post(
    "/api/v1/admin/knowledge/knowledge-points",
    {
      headers,
      data: {
        subject_id: subjectId,
        chapter_id: chapterId,
        code,
        name,
        reference_difficulty: "basic",
        bloom_levels: ["understand"],
        sort_order: 0,
      },
    },
  );
  expect(response.status()).toBe(201);
  return (await response.json()).id as string;
}

async function createScenario(request: APIRequestContext) {
  const suffix = Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const adminLogin = await request.post("/api/v1/auth/login", {
    data: { login: "e2e.admin@example.com", password: "E2E admin password 2026" },
  });
  const adminHeaders = {
    Authorization: `Bearer ${(await adminLogin.json()).access_token as string}`,
  };
  const subject = await request.post("/api/v1/admin/knowledge/subjects", {
    headers: adminHeaders,
    data: {
      code: `e2e-diag-${suffix}`,
      name: `诊断课程-${suffix}`,
      sort_order: 0,
    },
  });
  const subjectId = (await subject.json()).id as string;
  const chapter = await request.post("/api/v1/admin/knowledge/chapters", {
    headers: adminHeaders,
    data: {
      subject_id: subjectId,
      code: "diagnosis",
      name: "诊断章节",
      sort_order: 0,
    },
  });
  const chapterId = (await chapter.json()).id as string;
  const pointIds = [
    await createPoint(request, adminHeaders, subjectId, chapterId, `diag.current1.${suffix}`, `当前考点一-${suffix}`),
    await createPoint(request, adminHeaders, subjectId, chapterId, `diag.current2.${suffix}`, `当前考点二-${suffix}`),
    await createPoint(request, adminHeaders, subjectId, chapterId, `diag.current3.${suffix}`, `当前考点三-${suffix}`),
    await createPoint(request, adminHeaders, subjectId, chapterId, `diag.pre1.${suffix}`, `薄弱前驱一-${suffix}`),
    await createPoint(request, adminHeaders, subjectId, chapterId, `diag.pre2.${suffix}`, `薄弱前驱二-${suffix}`),
  ];
  const studentLogin = await request.post("/api/v1/auth/login", {
    data: { login: "e2e.student@example.com", password: "E2E student password 2026" },
  });
  const studentHeaders = {
    Authorization: `Bearer ${(await studentLogin.json()).access_token as string}`,
  };
  const cases = [];
  for (let index = 0; index < 3; index += 1) {
    const created = await request.post("/api/v1/generation-tasks", {
      headers: {
        ...studentHeaders,
        "Idempotency-Key": `e2e-diag-${suffix}-task-${index}`,
      },
      data: {
        subject_id: subjectId,
        knowledge_point_ids: [pointIds[index]],
        question_counts: { single_choice: 5 },
        difficulty: "basic",
        bloom_levels: ["understand"],
      },
    });
    expect(created.status()).toBe(202);
    const taskId = (await created.json()).task_id as string;
    let exerciseId = "";
    for (let attempt = 0; attempt < 120; attempt += 1) {
      const task = await (
        await request.get(`/api/v1/generation-tasks/${taskId}`, {
          headers: studentHeaders,
        })
      ).json();
      if (task.status === "succeeded") {
        exerciseId = task.exercise_id;
        break;
      }
      await new Promise((resolveDelay) => setTimeout(resolveDelay, 250));
    }
    expect(exerciseId).not.toBe("");
    const detail = await request.get(`/api/v1/exercises/${exerciseId}`, {
      headers: studentHeaders,
    });
    const item = (await detail.json()).items[0] as { question_id: string; stem: string };
    const submitted = await request.post(`/api/v1/exercises/${exerciseId}/submit`, {
      headers: {
        ...studentHeaders,
        "Idempotency-Key": `e2e-diag-${suffix}-submit-${index}`,
      },
      data: { answers: [] },
    });
    expect(submitted.status()).toBe(200);
    cases.push({
      exerciseId,
      stem: item.stem,
      questionId: item.question_id,
      pointId: pointIds[index],
    });
  }
  return { subjectId, cases, pointIds, studentHeaders };
}

test("浏览器展示双阈值诊断、证据和历史错题立即诊断", async ({
  page,
  request,
}) => {
  const scenario = await createScenario(request);
  seedDiagnosisScenario({
    subject_id: scenario.subjectId,
    cases: [
      {
        question_id: scenario.cases[0]!.questionId,
        point_id: scenario.cases[0]!.pointId,
        mastery: 0.55,
        prerequisite_id: scenario.pointIds[3],
        prerequisite_mastery: 0.10,
        relation_strength: 0.9,
      },
      {
        question_id: scenario.cases[1]!.questionId,
        point_id: scenario.cases[1]!.pointId,
        mastery: 0.38,
        prerequisite_id: scenario.pointIds[4],
        prerequisite_mastery: 0.35,
        relation_strength: 0.8,
      },
      {
        question_id: scenario.cases[2]!.questionId,
        point_id: scenario.cases[2]!.pointId,
        mastery: 0.60,
      },
    ],
  });

  await page.goto("/login");
  await page.getByLabel("学号 / 邮箱").fill("e2e.student@example.com");
  await page.getByLabel("密码").fill("E2E student password 2026");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto("/wrong");

  const expected = [
    ["当前考点薄弱", "当前掌握度需要干预"],
    ["疑似前驱薄弱", "建议先补前驱"],
    ["无需触发归因", "不低于干预阈值"],
  ] as const;
  for (let index = 0; index < scenario.cases.length; index += 1) {
    const current = scenario.cases[index]!;
    if (!(await page.getByLabel("搜索错题").isVisible())) {
      await page.getByRole("button", { name: "筛选错题", exact: true }).click();
    }
    await page.getByLabel("搜索错题").fill(current.stem);
    await page.getByRole("button", { name: "筛选错题" }).click();
    const card = page.locator(".wrong-card").filter({ hasText: current.stem }).first();
    await expect(card).toBeVisible();
    await card.locator(".wrong-card__reason > summary").click();
    await expect(card.getByText("尚未诊断")).toBeVisible();
    await card.getByRole("button", { name: "立即诊断" }).click();
    await card.locator(".wrong-card__reason").evaluate((element) => {
      (element as HTMLDetailsElement).open = true;
    });
    await expect(card.locator(".attribution-panel")).toContainText(expected[index]![0]);
    await expect(card.locator(".attribution-panel")).toContainText(expected[index]![1]);
    await expect(card.locator(".attribution-panel")).toContainText("干预阈值 60%");
    await expect(card.locator(".attribution-panel")).toContainText("归因阈值 40%");
    if (index === 1) {
      await card.locator(".attribution-evidence summary").click();
      await expect(card.locator(".attribution-evidence")).toContainText("当前考点");
      await expect(card.locator(".attribution-evidence")).toContainText("前驱考点");
      await expect(card.locator(".attribution-evidence")).toContainText("掌握度 35%");
      await expect(card.locator(".attribution-evidence")).toContainText("关系强度 80%");
    }
  }

  await page.reload();
  if (!(await page.getByLabel("搜索错题").isVisible())) {
    await page.getByRole("button", { name: "筛选错题", exact: true }).click();
  }
  await page.getByLabel("搜索错题").fill(scenario.cases[1]!.stem);
  await page.getByRole("button", { name: "筛选错题" }).click();
  await expect(
    page.locator(".wrong-card").filter({ hasText: scenario.cases[1]!.stem }),
  ).toBeVisible();
  const reloadedCard = page.locator(".wrong-card").filter({
    hasText: scenario.cases[1]!.stem,
  });
  await reloadedCard.locator(".wrong-card__reason").evaluate((element) => {
    (element as HTMLDetailsElement).open = true;
  });
  await expect(reloadedCard).toContainText("疑似前驱薄弱");

  await page.goto(`/exercises/${scenario.cases[0]!.exerciseId}/result`);
  await page.locator(".result-item .result-item__toggle").first().click();
  const resultPanel = page.locator(".attribution-panel").first();
  await expect(resultPanel).toContainText("错因诊断");
  await expect(resultPanel).toContainText("干预阈值 60%");
  await expect(resultPanel).toContainText("归因阈值 40%");

  await page.goto("/wrong");
  if (!(await page.getByLabel("搜索错题").isVisible())) {
    await page.getByRole("button", { name: "筛选错题", exact: true }).click();
  }
  await page.getByLabel("搜索错题").fill(scenario.cases[1]!.stem);
  await page.getByRole("button", { name: "筛选错题" }).click();
  const evidenceCard = page.locator(".wrong-card").filter({ hasText: scenario.cases[1]!.stem });
  await evidenceCard.locator(".wrong-card__reason").evaluate((element) => {
    (element as HTMLDetailsElement).open = true;
  });
  await evidenceCard.locator(".attribution-evidence summary").click();
  await page.setViewportSize({ width: 375, height: 812 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await page.screenshot({
    path: "../.local/visual-review/attribution-375.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 320, height: 800 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});
