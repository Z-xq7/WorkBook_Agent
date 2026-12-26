import { describe, expect, it } from "vitest";

import {
  BLOOM_LABELS,
  bloomLabel,
  EXERCISE_SOURCE_LABELS,
  exerciseSourceLabel,
} from "./displayLabels";

describe("展示标签映射", () => {
  it("覆盖四个认知层次并保留未知值", () => {
    expect(bloomLabel("remember")).toBe("记忆");
    expect(bloomLabel("understand")).toBe("理解");
    expect(bloomLabel("apply")).toBe("应用");
    expect(bloomLabel("analyze")).toBe("分析");
    expect(bloomLabel("evaluate")).toBe("evaluate");
    expect(Object.keys(BLOOM_LABELS)).toHaveLength(4);
  });

  it("覆盖全部练习来源并保留未知值", () => {
    expect(exerciseSourceLabel("generation")).toBe("智能生成");
    expect(exerciseSourceLabel("variant")).toBe("错题变式");
    expect(exerciseSourceLabel("wrong_review")).toBe("错题复习");
    expect(exerciseSourceLabel("preset_paper")).toBe("预置练习册");
    expect(exerciseSourceLabel("recommendation")).toBe("薄弱点专项");
    expect(exerciseSourceLabel("workbook")).toBe("自动组卷");
    expect(exerciseSourceLabel("legacy_source")).toBe("legacy_source");
    expect(Object.keys(EXERCISE_SOURCE_LABELS)).toHaveLength(6);
  });
});
