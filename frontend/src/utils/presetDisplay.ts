import type {
  PresetDifficulty,
  PresetPaperSummary,
} from "@/api/presetPapers";
import {
  PRESET_DIFFICULTY_LABELS,
  PRESET_DIFFICULTY_ORDER,
} from "@/api/presetPapers";

const DUPLICATE_REASON_LABELS: Record<string, string> = {
  same_question: "同一题",
  same_stem: "题干相同",
  high_similarity: "高度相似",
};

const AVAILABILITY_REASON_LABELS: Record<string, string> = {
  missing: "题目不存在",
  deleted: "题目已删除",
  not_shared: "题目未处于共享可用状态",
  version_changed: "题目已修订",
  subject_mismatch: "题目不属于当前课程",
  type_unsupported: "题型不支持",
  primary_kp_missing: "题目缺少主考点",
};

export function formatPresetRate(rate: number): string {
  const percent = Math.round(rate * 1000) / 10;
  return `${Number.isInteger(percent) ? percent : percent.toFixed(1)}%`;
}

export function presetRatioText(
  ratio: Record<PresetDifficulty, number>,
): string {
  return PRESET_DIFFICULTY_ORDER.map(
    (key) => `${PRESET_DIFFICULTY_LABELS[key]} ${ratio[key] ?? 0}%`,
  ).join(" / ");
}

export function presetDuplicateReasonLabel(reason: string): string {
  return DUPLICATE_REASON_LABELS[reason] ?? "其他原因";
}

export function presetAvailabilityReasonLabel(reason: string): string {
  return AVAILABILITY_REASON_LABELS[reason] ?? "其他原因";
}

export function presetProgressText(
  paper: Pick<
    PresetPaperSummary,
    | "active_exercise_id"
    | "completed"
    | "latest_score"
    | "latest_attempt"
  >,
): string {
  if (paper.active_exercise_id) {
    return "进行中";
  }
  if (paper.completed) {
    if (paper.latest_score) {
      return `已完成 · 最近成绩 ${paper.latest_score.correct_count}/${paper.latest_score.item_count}（${formatPresetRate(paper.latest_score.correct_rate)}）`;
    }
    return "已完成";
  }
  if (paper.latest_attempt?.exercise_status === "abandoned") {
    return "已放弃";
  }
  return "尚未练习";
}
