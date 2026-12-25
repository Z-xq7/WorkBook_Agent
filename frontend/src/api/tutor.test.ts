import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiClient } from "./http";
import {
  askQuestionTutor,
  getQuestionTutor,
  parseTutorState,
  requestQuestionHint,
  type TutorState,
} from "./tutor";

vi.mock("./http", async (importOriginal) => {
  const original = await importOriginal<typeof import("./http")>();
  return {
    ...original,
    apiClient: { request: vi.fn() },
  };
});

const statePayload: TutorState = {
  exercise_id: "exercise-1",
  question_id: "question-1",
  mode: "hint",
  mode_label: "渐进提示",
  unlocked_level: 1,
  max_level: 3,
  next_hint_level: 2,
  can_request_hint: true,
  can_request_explain: false,
  hints: [
    {
      level: 1,
      level_name: "方向引导",
      content: "先想想考查哪个知识点",
      evidence: [
        {
          document_title: "循环结构讲义",
          page: 3,
          snippet: "for 循环按顺序遍历可迭代对象",
        },
      ],
      cached: true,
      created_at: "2026-12-25T05:00:00Z",
    },
  ],
  explain: null,
  followups: [
    {
      turn: 1,
      mode: "hint",
      question: "举个例子",
      answer: "比如遍历列表",
      evidence: [],
      created_at: "2026-12-25T05:01:00Z",
    },
  ],
  followup_used: 1,
  followup_limit: 5,
  usage: { used: 2, limit: 10, remaining: 8 },
  can_ask: true,
  ai_notice: "内容由 AI 生成，仅用于学习参考。",
};

const hintPayload = {
  exercise_id: "exercise-1",
  question_id: "question-1",
  mode: "hint",
  kind: "hint",
  level: 2,
  level_name: "关键步骤",
  content: "先圈画条件再逐项判断",
  cached: false,
  evidence: [],
  usage: { used: 3, limit: 10, remaining: 7 },
  followup: { used: 1, limit: 5, remaining: 4 },
  ai_notice: "内容由 AI 生成，仅用于学习参考。",
};

const askPayload = {
  exercise_id: "exercise-1",
  question_id: "question-1",
  mode: "hint",
  turn: 2,
  content: "这里先看循环边界",
  cached: false,
  evidence: [],
  usage: { used: 4, limit: 10, remaining: 6 },
  followup: { used: 2, limit: 5, remaining: 3 },
  ai_notice: "内容由 AI 生成，仅用于学习参考。",
};

describe("题内提示与追问接口", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("查询状态拼接 exerciseId 与 question_id 并解析结构", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(statePayload);

    const result = await getQuestionTutor("exercise-1", "question-1");

    expect(apiClient.request).toHaveBeenCalledWith(
      "/exercises/exercise-1/tutor?question_id=question-1",
    );
    expect(result).toEqual(statePayload);
  });

  it("请求提示按层级传参，未传层级时不发送 level 字段", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(hintPayload);

    const withLevel = await requestQuestionHint(
      "question-1",
      "exercise-1",
      2,
    );
    expect(apiClient.request).toHaveBeenCalledWith("/questions/question-1/hint", {
      method: "POST",
      body: { exercise_id: "exercise-1", level: 2 },
    });
    expect(withLevel.level_name).toBe("关键步骤");

    await requestQuestionHint("question-1", "exercise-1");
    expect(apiClient.request).toHaveBeenLastCalledWith(
      "/questions/question-1/hint",
      { method: "POST", body: { exercise_id: "exercise-1" } },
    );
  });

  it("发送追问提交 exercise_id 与 content 并解析结果", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(askPayload);

    const result = await askQuestionTutor(
      "question-1",
      "exercise-1",
      "这里为什么？",
    );

    expect(apiClient.request).toHaveBeenCalledWith("/questions/question-1/ask", {
      method: "POST",
      body: { exercise_id: "exercise-1", content: "这里为什么？" },
    });
    expect(result.turn).toBe(2);
    expect(result.followup).toEqual({ used: 2, limit: 5, remaining: 3 });
  });

  it("响应结构异常时抛出 ApiError", async () => {
    vi.mocked(apiClient.request).mockResolvedValue({ mode: "hint" });
    await expect(getQuestionTutor("exercise-1", "question-1")).rejects.toMatchObject({
      status: 502,
      code: "TUTOR_RESPONSE_INVALID",
    });

    vi.mocked(apiClient.request).mockResolvedValue({
      ...askPayload,
      usage: { used: 1, limit: 10, remaining: "many" },
    });
    await expect(
      askQuestionTutor("question-1", "exercise-1", "为什么"),
    ).rejects.toBeInstanceOf(ApiError);
    expect(() =>
      parseTutorState({ ...statePayload, hints: "bad" }),
    ).toThrowError("题内提示响应格式异常");
  });
});
