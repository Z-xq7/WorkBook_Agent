import { describe, expect, it } from "vitest";

import {
  PET_ASK_EXERCISE_LABEL,
  PET_ASK_MAX_LENGTH,
  PET_ASK_PLAIN_LABEL,
  PET_ASK_RESULT_LABEL,
  PET_ASK_WRONG_LABEL,
  buildExerciseAskPrompt,
  buildResultAskPrompt,
  buildWrongAskPrompt,
  clipAskText,
} from "./petAsk";

describe("petAsk", () => {
  it("标签区分作答页、错题页、结果页与普通页面", () => {
    expect(PET_ASK_PLAIN_LABEL).toBe("问页页");
    expect(PET_ASK_EXERCISE_LABEL).toBe("让页页提示这道题");
    expect(PET_ASK_WRONG_LABEL).toBe("分析这道题为什么错");
    expect(PET_ASK_RESULT_LABEL).toBe("根据这次结果推荐下一步");
  });

  it("作答页提示携带题型、题干、选项与我的作答，并要求引导而非直接给答案", () => {
    const prompt = buildExerciseAskPrompt({
      typeLabel: "单选题",
      stem: "  以下哪个\n是 break 的作用？ ",
      options: [
        { key: "A", text: "结束当前循环" },
        { key: "B", text: "跳过本次循环" },
      ],
      myAnswer: "B",
      verdict: "wrong",
    });
    expect(prompt).toContain("不要直接给答案");
    expect(prompt).toContain("题型：单选题");
    expect(prompt).toContain("题目：以下哪个 是 break 的作用？");
    expect(prompt).toContain("选项：A. 结束当前循环；B. 跳过本次循环");
    expect(prompt).toContain("我的作答：B");
    expect(prompt).toContain("已经判定答错了");
    expect(prompt.length).toBeLessThanOrEqual(PET_ASK_MAX_LENGTH);
  });

  it("错题页分析携带正确答案、解析与错因标签", () => {
    const prompt = buildWrongAskPrompt({
      typeLabel: "判断题",
      stem: "break 可以跳出多层循环。",
      myAnswer: "正确",
      correctAnswer: "错误",
      analysis: "break 只结束最近一层循环。",
      errorCauseLabel: "概念不清",
    });
    expect(prompt).toContain("分析这道错题为什么错");
    expect(prompt).toContain("我上次的作答：正确");
    expect(prompt).toContain("正确答案：错误");
    expect(prompt).toContain("题目解析：break 只结束最近一层循环。");
    expect(prompt).toContain("我标注的错因：概念不清");
  });

  it("结果页推荐携带对错数量、错题摘要与掌握度变化", () => {
    const prompt = buildResultAskPrompt({
      correct: 3,
      total: 5,
      wrongStems: ["第一道错题题干", "第二道错题题干"],
      masteryUps: [{ name: "循环语句", before: 0.52, after: 0.64 }],
    });
    expect(prompt).toContain("答对 3 / 5 题");
    expect(prompt).toContain("出错题目：1. 第一道错题题干；2. 第二道错题题干");
    expect(prompt).toContain("掌握度变化：循环语句 52%→64%");
    expect(prompt).toContain("推荐我下一步先做什么");
  });

  it("长文本会被截断并保证不超过学习助手的长度上限", () => {
    const longStem = "很长的题目".repeat(200);
    const prompt = buildExerciseAskPrompt({
      typeLabel: "简答题",
      stem: longStem,
      myAnswer: "答案".repeat(300),
      verdict: "correct",
    });
    expect(prompt.length).toBeLessThanOrEqual(PET_ASK_MAX_LENGTH);
    expect(prompt).toContain("…");
    expect(prompt).not.toContain(longStem);
    expect(clipAskText("  a   b  ", 10)).toBe("a b");
    expect(clipAskText("abcdef", 4)).toBe("abc…");
    expect(prompt).not.toContain("已经判定答错");
  });

  it("缺少可选字段时不输出空行", () => {
    const prompt = buildWrongAskPrompt({
      typeLabel: "代码填空题",
      stem: "补全代码",
      options: [],
    });
    expect(prompt).toContain("题型：代码填空题");
    expect(prompt).not.toContain("我上次的作答");
    expect(prompt).not.toContain("选项：");
    expect(prompt).not.toContain("正确答案");
  });
});
