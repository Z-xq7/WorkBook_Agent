import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiClient } from "./http";
import { getQuestionStats, parseQuestionStats } from "./questionStats";

vi.mock("./http", async (importOriginal) => {
  const original = await importOriginal<typeof import("./http")>();
  return {
    ...original,
    apiClient: { request: vi.fn() },
  };
});

function trendPoints() {
  return Array.from({ length: 7 }, (_, index) => ({
    date: `2026-02-${String(index + 4).padStart(2, "0")}`,
    new_questions: index === 6 ? 3 : 0,
    review_passed: index === 6 ? 2 : 0,
    review_rejected: index === 5 ? 1 : 0,
    new_feedback: index === 6 ? 1 : 0,
    resolved_feedback: 0,
  }));
}

function statsFixture(): Record<string, unknown> {
  return {
    subject: {
      id: "subject-1",
      code: "stats-python",
      name: "统计测试课程",
      is_active: true,
    },
    overview: {
      pool_total: 7,
      pending_public: 3,
      revision_backlog: 3,
      pending_feedback: 2,
    },
    status_distribution: [
      { status: "generating", label: "生成中", count: 1 },
      { status: "auto_passed", label: "待公共化", count: 3 },
      { status: "active", label: "公共可用", count: 3 },
      { status: "suspended", label: "已停用", count: 1 },
      { status: "discarded", label: "已废弃", count: 1 },
    ],
    difficulty_distribution: [
      { difficulty: "basic", label: "基础", count: 4 },
      { difficulty: "intermediate", label: "提高", count: 2 },
      { difficulty: "advanced", label: "进阶", count: 1 },
    ],
    source_distribution: [
      { source: "ai", label: "AI 生成", count: 5 },
      { source: "human", label: "人工录入", count: 1 },
      { source: "import", label: "导入", count: 1 },
    ],
    knowledge_points: [
      {
        id: "kp-1",
        code: "funcs.def",
        name: "函数定义",
        chapter_id: "chapter-1",
        chapter_name: "函数基础",
        is_active: true,
        count: 4,
      },
      {
        id: "kp-2",
        code: "funcs.arg",
        name: "函数参数",
        chapter_id: "chapter-1",
        chapter_name: "函数基础",
        is_active: false,
        count: 0,
      },
    ],
    feedback_top: [
      {
        question_id: "question-1",
        stem_preview: "以下关于循环的说法正确的是……",
        type: "single_choice",
        type_label: "单选题",
        status: "active",
        status_label: "公共可用",
        visibility: "public",
        feedback_count: 3,
        pending_feedback_count: 1,
        top_feedback_type: "wrong_answer",
        top_feedback_type_label: "答案错误",
        latest_feedback_at: "2026-02-10T09:00:00Z",
      },
      {
        question_id: "question-2",
        stem_preview: "没有反馈类型的题",
        type: "judge",
        type_label: "判断题",
        status: "suspended",
        status_label: "已停用",
        visibility: "private",
        feedback_count: 1,
        pending_feedback_count: 0,
        top_feedback_type: null,
        top_feedback_type_label: null,
        latest_feedback_at: "2026-02-09T09:00:00Z",
      },
    ],
    trend: { days: 7, points: trendPoints() },
    generation_gates: [
      { gate: "schema", label: "格式校验", count: 2 },
      { gate: "dedup", label: "查重", count: 0 },
    ],
  };
}

describe("questionStats api", () => {
  beforeEach(() => {
    vi.mocked(apiClient.request).mockReset();
  });

  it("解析完整的题库统计响应", () => {
    const parsed = parseQuestionStats(statsFixture());
    expect(parsed.subject.name).toBe("统计测试课程");
    expect(parsed.overview.pool_total).toBe(7);
    expect(parsed.status_distribution).toHaveLength(5);
    expect(parsed.difficulty_distribution[1]).toEqual({
      difficulty: "intermediate",
      label: "提高",
      count: 2,
    });
    expect(parsed.source_distribution[0].label).toBe("AI 生成");
    expect(parsed.knowledge_points[1].is_active).toBe(false);
    expect(parsed.feedback_top[0].pending_feedback_count).toBe(1);
    expect(parsed.feedback_top[1].top_feedback_type).toBeNull();
    expect(parsed.feedback_top[1].top_feedback_type_label).toBeNull();
    expect(parsed.trend.days).toBe(7);
    expect(parsed.trend.points).toHaveLength(7);
    expect(parsed.trend.points[6]?.new_questions).toBe(3);
    expect(parsed.generation_gates[0]).toEqual({
      gate: "schema",
      label: "格式校验",
      count: 2,
    });
  });

  it("按课程 ID 请求统计接口并解析响应", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(statsFixture());
    const result = await getQuestionStats("subject-1");
    expect(apiClient.request).toHaveBeenCalledWith(
      "/admin/question-stats?subject_id=subject-1&days=7",
    );
    expect(result.overview.revision_backlog).toBe(3);
  });

  it("按指定窗口请求 30 天趋势", async () => {
    vi.mocked(apiClient.request).mockResolvedValue({
      ...statsFixture(),
      trend: {
        days: 30,
        points: Array.from({ length: 30 }, (_, index) => ({
          date: `2026-01-${String(index + 1).padStart(2, "0")}`,
          new_questions: 0,
          review_passed: 0,
          review_rejected: 0,
          new_feedback: 0,
          resolved_feedback: 0,
        })),
      },
    });
    const result = await getQuestionStats("subject-1", 30);
    expect(apiClient.request).toHaveBeenCalledWith(
      "/admin/question-stats?subject_id=subject-1&days=30",
    );
    expect(result.trend.days).toBe(30);
  });

  it("对课程 ID 做 URL 编码", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(statsFixture());
    await getQuestionStats("subject 1/特殊");
    expect(apiClient.request).toHaveBeenCalledWith(
      "/admin/question-stats?subject_id=subject%201%2F%E7%89%B9%E6%AE%8A&days=7",
    );
  });

  it.each([
    ["非对象响应", null],
    ["缺少概览", { ...statsFixture(), overview: undefined }],
    [
      "负数计数",
      {
        ...statsFixture(),
        overview: { ...(statsFixture().overview as object), pool_total: -1 },
      },
    ],
    [
      "小数计数",
      {
        ...statsFixture(),
        overview: { ...(statsFixture().overview as object), pool_total: 1.5 },
      },
    ],
    [
      "状态分布不是数组",
      { ...statsFixture(), status_distribution: {} },
    ],
    [
      "非法状态枚举",
      {
        ...statsFixture(),
        status_distribution: [
          { status: "unknown_status", label: "未知", count: 0 },
        ],
      },
    ],
    [
      "非法难度枚举",
      {
        ...statsFixture(),
        difficulty_distribution: [
          { difficulty: "expert", label: "专家", count: 1 },
        ],
      },
    ],
    [
      "非法来源枚举",
      {
        ...statsFixture(),
        source_distribution: [
          { source: "manual", label: "手工", count: 1 },
        ],
      },
    ],
    [
      "非法可见性枚举",
      {
        ...statsFixture(),
        feedback_top: [
          {
            ...(statsFixture().feedback_top as Record<string, unknown>[])[0],
            visibility: "hidden",
          },
        ],
      },
    ],
    [
      "反馈 Top 状态枚举非法",
      {
        ...statsFixture(),
        feedback_top: [
          {
            ...(statsFixture().feedback_top as Record<string, unknown>[])[0],
            status: "removed",
          },
        ],
      },
    ],
    [
      "考点启用标志不是布尔",
      {
        ...statsFixture(),
        knowledge_points: [
          {
            ...(statsFixture().knowledge_points as Record<string, unknown>[])[0],
            is_active: "yes",
          },
        ],
      },
    ],
    [
      "反馈 Top 类型字段非法",
      {
        ...statsFixture(),
        feedback_top: [
          {
            ...(statsFixture().feedback_top as Record<string, unknown>[])[0],
            top_feedback_type: 3,
          },
        ],
      },
    ],
    [
      "反馈时间缺失",
      {
        ...statsFixture(),
        feedback_top: [
          {
            ...(statsFixture().feedback_top as Record<string, unknown>[])[0],
            latest_feedback_at: null,
          },
        ],
      },
    ],
    ["缺少趋势", { ...statsFixture(), trend: undefined }],
    [
      "趋势天数非法",
      {
        ...statsFixture(),
        trend: { days: 14, points: trendPoints() },
      },
    ],
    [
      "趋势点数与天数不一致",
      {
        ...statsFixture(),
        trend: { days: 7, points: trendPoints().slice(0, 6) },
      },
    ],
    [
      "趋势日期格式非法",
      {
        ...statsFixture(),
        trend: {
          days: 7,
          points: [
            { ...trendPoints()[0], date: "2026/02/04" },
            ...trendPoints().slice(1),
          ],
        },
      },
    ],
    [
      "趋势计数为负",
      {
        ...statsFixture(),
        trend: {
          days: 7,
          points: [
            { ...trendPoints()[0], review_passed: -1 },
            ...trendPoints().slice(1),
          ],
        },
      },
    ],
    [
      "生成拦截计数非法",
      {
        ...statsFixture(),
        generation_gates: [{ gate: "schema", label: "格式校验", count: 1.5 }],
      },
    ],
    [
      "生成拦截缺少标签",
      {
        ...statsFixture(),
        generation_gates: [{ gate: "schema", count: 1 }],
      },
    ],
  ])("非法响应（%s）抛出 STATS_RESPONSE_INVALID", (_label, payload) => {
    expect(() => parseQuestionStats(payload)).toThrowError(ApiError);
    try {
      parseQuestionStats(payload);
    } catch (error) {
      expect((error as ApiError).status).toBe(502);
      expect((error as ApiError).code).toBe("STATS_RESPONSE_INVALID");
      expect((error as ApiError).message).toBe(
        "题库统计响应格式异常，请稍后重试",
      );
    }
  });
});
