import { describe, expect, it } from "vitest";

import { parseQuestionStem } from "./questionStem";

describe("questionStem", () => {
  it("keeps a plain single-line stem as one text segment", () => {
    expect(parseQuestionStem("break 语句的作用是什么？")).toEqual([
      { kind: "text", content: "break 语句的作用是什么？" },
    ]);
  });

  it("splits un-fenced code lines from surrounding prose", () => {
    const stem = [
      "阅读下面的程序，写出输出结果：",
      "total = 0",
      "for i in range(1, 6):",
      "    if i % 2 == 0:",
      "        total += i",
      "print(total)",
      "该程序的输出结果是？",
    ].join("\n");
    expect(parseQuestionStem(stem)).toEqual([
      {
        kind: "text",
        content: "阅读下面的程序，写出输出结果：",
      },
      {
        kind: "code",
        content:
          "total = 0\nfor i in range(1, 6):\n    if i % 2 == 0:\n        total += i\nprint(total)",
      },
      { kind: "text", content: "该程序的输出结果是？" },
    ]);
  });

  it("supports fenced code blocks even without code-looking lines", () => {
    const stem = "补全程序：\n```python\nx = 1\n```\n请写出 x 的值。";
    expect(parseQuestionStem(stem)).toEqual([
      { kind: "text", content: "补全程序：" },
      { kind: "code", content: "x = 1", language: "python" },
      { kind: "text", content: "请写出 x 的值。" },
    ]);
  });

  it("keeps blank lines inside a code block and ignores outer blank space", () => {
    const stem = "看代码：\n\na = 1\n\nb = 2\n\n问 a + b 的值。";
    expect(parseQuestionStem(stem)).toEqual([
      { kind: "text", content: "看代码：" },
      { kind: "code", content: "a = 1\n\nb = 2" },
      { kind: "text", content: "问 a + b 的值。" },
    ]);
  });

  it("does not treat English prose sentences as code", () => {
    const stem = "What does the following loop print?\nChoose the correct option.";
    expect(parseQuestionStem(stem)).toEqual([
      {
        kind: "text",
        content: "What does the following loop print?\nChoose the correct option.",
      },
    ]);
  });

  it("returns an empty list for blank stems", () => {
    expect(parseQuestionStem("   \n  ")).toEqual([]);
  });
});
