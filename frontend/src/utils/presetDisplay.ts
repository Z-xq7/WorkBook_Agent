import type {
  PresetDifficulty,
  PresetPaperSummary,
} from "@/api/presetPapers";
import {
  PRESET_DIFFICULTY_LABELS,
  PRESET_DIFFICULTY_ORDER,
} from "@/api/presetPapers";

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

export function presetProgressText(
  paper: Pick<
    PresetPaperSummary,
    "active_exercise_id" | "completed" | "latest_score"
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
  return "尚未练习";
}
