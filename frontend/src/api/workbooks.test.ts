import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "./http";
import {
  createWorkbookExercise,
  createWorkbookSupplement,
  listWorkbookCandidates,
  previewWorkbook,
  type PaperPreview,
} from "./workbooks";

vi.mock("./http", async (importOriginal) => {
  const original = await importOriginal<typeof import("./http")>();
  return {
    ...original,
    apiClient: { request: vi.fn() },
  };
});

const previewResponse: PaperPreview = {
  subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
  strategy: "mastery_driven",
  total_count: 15,
  scope: {
    chapter_ids: [],
    knowledge_point_ids: [],
    knowledge_point_count: 3,
  },
  items: [
    {
      question_id: "question-1",
      seq: 1,
      type: "single_choice",
      stem: "下列哪个是列表？",
      options: [
        { key: "A", text: "[]" },
        { key: "B", text: "()" },
      ],
      difficulty: "basic",
      bloom_level: "understand",
      knowledge_point_id: "kp-1",
      knowledge_point_code: "list.basic",
      knowledge_point_name: "列表基础",
      source: "shared",
    },
  ],
  report: {
    strategy: "mastery_driven",
    target_count: 15,
    actual_count: 1,
    shortfall: 14,
    offline_mode: true,
    kp_allocations: [
      {
        knowledge_point_id: "kp-1",
        kp_code: "list.basic",
        kp_name: "列表基础",
        in_scope: true,
        quota: 15,
        actual: 1,
        gap: 14,
        weight: 0.6125,
        prerequisite_boosted: false,
      },
    ],
    uncovered_kps: [],
    difficulty: {
      enforced: true,
      target: { basic: 9, intermediate: 4, advanced: 2 },
      actual: { basic: 1, intermediate: 0, advanced: 0 },
      satisfied: false,
    },
    bloom_substitutions: [],
    dedup_skipped: 0,
    pool: { available: 1, shared: 1, personal: 0, excluded_recent: 0 },
    warnings: ["题量缺口：目标 15 题，当前题库只能组出 1 题。"],
  },
};

describe("自动组卷接口", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(apiClient.request).mockResolvedValue({});
  });

  it("预览组卷向 /exercises/preview 提交组卷条件", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(previewResponse);

    const payload = {
      subject_id: "subject-1",
      strategy: "mastery_driven" as const,
      total_count: 15,
      chapter_ids: ["chapter-1"],
      knowledge_point_ids: [],
    };
    const result = await previewWorkbook(payload);

    expect(apiClient.request).toHaveBeenCalledWith("/exercises/preview", {
      method: "POST",
      body: payload,
    });
    expect(result.items).toHaveLength(1);
    expect(result.report.offline_mode).toBe(true);
  });

  it("确认组卷携带幂等键与按题序的题目列表", async () => {
    const payload = {
      subject_id: "subject-1",
      strategy: "random" as const,
      total_count: 5,
      chapter_ids: [],
      knowledge_point_ids: ["kp-1"],
      question_ids: ["question-2", "question-1"],
    };

    await createWorkbookExercise(payload, "workbook-key-0001");

    expect(apiClient.request).toHaveBeenCalledWith("/exercises", {
      method: "POST",
      headers: { "Idempotency-Key": "workbook-key-0001" },
      body: payload,
    });
  });

  it("按所选题目顺序请求手动选择预览", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(previewResponse);
    const payload = {
      subject_id: "subject-1",
      strategy: "mastery_driven" as const,
      total_count: 15,
      chapter_ids: [],
      knowledge_point_ids: ["kp-1"],
      question_ids: ["question-2", "question-1"],
    };

    await previewWorkbook(payload);

    expect(apiClient.request).toHaveBeenCalledWith("/exercises/preview", {
      method: "POST",
      body: payload,
    });
  });

  it("查询候选题目向 /exercises/candidates 提交筛选与分页", async () => {
    const payload = {
      subject_id: "subject-1",
      strategy: "mastery_driven" as const,
      total_count: 15,
      chapter_ids: [],
      knowledge_point_ids: [],
      question_ids: ["question-1"],
      knowledge_point_id: "kp-1",
      difficulty: "basic" as const,
      type: "single_choice" as const,
      keyword: "循环",
      page: 2,
      size: 20,
    };
    vi.mocked(apiClient.request).mockResolvedValue({
      total: 0,
      page: 2,
      size: 20,
      items: [],
    });

    const result = await listWorkbookCandidates(payload);

    expect(apiClient.request).toHaveBeenCalledWith("/exercises/candidates", {
      method: "POST",
      body: payload,
    });
    expect(result.page).toBe(2);
  });

  it("创建补题任务携带幂等键且无请求体", async () => {
    vi.mocked(apiClient.request).mockResolvedValue({});

    await createWorkbookSupplement("exercise-1", "supplement-key-0001");

    expect(apiClient.request).toHaveBeenCalledWith(
      "/exercises/exercise-1/supplement",
      {
        method: "POST",
        headers: { "Idempotency-Key": "supplement-key-0001" },
      },
    );
  });
});
