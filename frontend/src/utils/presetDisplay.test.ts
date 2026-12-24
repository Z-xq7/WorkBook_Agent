import { describe, expect, it } from "vitest";

import type { PresetPaperSummary } from "@/api/presetPapers";
import {
  formatPresetRate,
  presetAvailabilityReasonLabel,
  presetDuplicateReasonLabel,
  presetProgressText,
  presetRatioText,
} from "./presetDisplay";

function makePaper(
  overrides: Partial<PresetPaperSummary> = {},
): PresetPaperSummary {
  return {
    id: "paper-1",
    subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
    title: "循环结构专项",
    kind: "kp_drill",
    intro: null,
    target_count: 5,
    est_minutes: 10,
    difficulty_ratio: { basic: 100, intermediate: 0, advanced: 0 },
    dominant_difficulty: "basic",
    sort_no: 0,
    attempt_count: 0,
    completed: false,
    latest_attempt: null,
    latest_score: null,
    active_exercise_id: null,
    ...overrides,
  };
}

describe("预置卷展示工具", () => {
  it("百分比与配比格式化", () => {
    expect(formatPresetRate(0)).toBe("0%");
    expect(formatPresetRate(0.6)).toBe("60%");
    expect(formatPresetRate(0.625)).toBe("62.5%");
    expect(formatPresetRate(1)).toBe("100%");
    expect(
      presetRatioText({ basic: 50, intermediate: 35, advanced: 15 }),
    ).toBe("基础 50% / 提高 35% / 综合 15%");
  });

  it("重复与不可用原因展示为中文标签", () => {
    expect(presetDuplicateReasonLabel("same_question")).toBe("同一题");
    expect(presetDuplicateReasonLabel("same_stem")).toBe("题干相同");
    expect(presetDuplicateReasonLabel("high_similarity")).toBe("高度相似");
    expect(presetDuplicateReasonLabel("unknown")).toBe("其他原因");
    expect(presetAvailabilityReasonLabel("missing")).toBe("题目不存在");
    expect(presetAvailabilityReasonLabel("deleted")).toBe("题目已删除");
    expect(presetAvailabilityReasonLabel("not_shared")).toBe(
      "题目未处于共享可用状态",
    );
    expect(presetAvailabilityReasonLabel("version_changed")).toBe(
      "题目已修订",
    );
    expect(presetAvailabilityReasonLabel("subject_mismatch")).toBe(
      "题目不属于当前课程",
    );
    expect(presetAvailabilityReasonLabel("type_unsupported")).toBe(
      "题型不支持",
    );
    expect(presetAvailabilityReasonLabel("primary_kp_missing")).toBe(
      "题目缺少主考点",
    );
    expect(presetAvailabilityReasonLabel("unknown")).toBe("其他原因");
  });

  it("练习进度文案覆盖进行中、已完成、已放弃与尚未练习", () => {
    expect(
      presetProgressText(
        makePaper({
          active_exercise_id: "exercise-live",
          completed: true,
          latest_score: {
            correct_count: 4,
            item_count: 5,
            correct_rate: 0.8,
            submitted_at: "2026-12-23T10:30:00Z",
          },
        }),
      ),
    ).toBe("进行中");
    expect(
      presetProgressText(
        makePaper({
          completed: true,
          latest_score: {
            correct_count: 4,
            item_count: 5,
            correct_rate: 0.8,
            submitted_at: "2026-12-23T10:30:00Z",
          },
        }),
      ),
    ).toBe("已完成 · 最近成绩 4/5（80%）");
    expect(presetProgressText(makePaper({ completed: true }))).toBe("已完成");
    expect(
      presetProgressText(
        makePaper({
          latest_attempt: {
            exercise_id: "exercise-abandoned",
            mode: "preset",
            exercise_status: "abandoned",
            correct_count: null,
            correct_rate: null,
            submitted_at: null,
            created_at: "2026-12-23T10:00:00Z",
          },
        }),
      ),
    ).toBe("已放弃");
    expect(presetProgressText(makePaper())).toBe("尚未练习");
  });
});
