import { describe, expect, it } from "vitest";

import {
  BLOOM_LABELS,
  bloomLabel,
  EXERCISE_SOURCE_LABELS,
  exerciseSourceLabel,
  formatBeijingDate,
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

describe("北京时间日期格式化", () => {
  it("按北京时间（UTC+8）输出日期并在非法输入时原样返回", () => {
    expect(formatBeijingDate("2026-12-26T04:00:00+00:00")).toBe("2026-12-26");
    expect(formatBeijingDate("2026-12-26T16:30:00+00:00")).toBe("2026-12-27");
    expect(formatBeijingDate("2027-01-25T04:00:00+00:00")).toBe("2027-01-25");
    expect(formatBeijingDate("not-a-date")).toBe("not-a-date");
  });
});
