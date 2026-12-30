import { describe, expect, it } from "vitest";

import { formatCorrect, formatSubmitted, isAnswerFilled } from "./answerFormat";

const empty = { keys: [], judge_value: null, blanks: [], text: null };

describe("answerFormat", () => {
  it("formats submitted answers for every question type", () => {
    expect(formatSubmitted({ ...empty, keys: ["A", "C"] })).toBe("A、C");
    expect(formatSubmitted({ ...empty, blanks: ["break", "continue"] })).toBe(
      "break、continue",
    );
    expect(formatSubmitted({ ...empty, judge_value: true })).toBe("正确");
    expect(formatSubmitted({ ...empty, judge_value: false })).toBe("错误");
    expect(formatSubmitted({ ...empty, text: "  break 结束循环  " })).toBe(
      "  break 结束循环  ",
    );
    expect(formatSubmitted(empty)).toBe("未作答");
  });

  it("formats correct answers for every question type", () => {
    expect(formatCorrect({ correct_keys: ["A", "B"] })).toBe("A、B");
    expect(formatCorrect({ judge_value: false })).toBe("错误");
    expect(formatCorrect({ blank_answers: [["1"], ["4", "4.0"]] })).toBe("1；4 / 4.0");
    expect(formatCorrect({ reference_answer: "略" })).toBe("—");
  });

  it("detects filled answers and ignores blank-only content", () => {
    expect(isAnswerFilled(empty)).toBe(false);
    expect(isAnswerFilled({ ...empty, text: "   " })).toBe(false);
    expect(isAnswerFilled({ ...empty, blanks: ["", "  "] })).toBe(false);
    expect(isAnswerFilled({ ...empty, keys: ["A"] })).toBe(true);
    expect(isAnswerFilled({ ...empty, judge_value: false })).toBe(true);
    expect(isAnswerFilled({ ...empty, text: "作答" })).toBe(true);
    expect(isAnswerFilled(null)).toBe(false);
  });
});
