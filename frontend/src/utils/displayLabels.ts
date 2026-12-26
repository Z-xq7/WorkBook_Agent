export const BLOOM_LABELS: Record<string, string> = {
  remember: "记忆",
  understand: "理解",
  apply: "应用",
  analyze: "分析",
};

export function bloomLabel(value: string): string {
  return BLOOM_LABELS[value] ?? value;
}

export const EXERCISE_SOURCE_LABELS: Record<string, string> = {
  generation: "智能生成",
  variant: "错题变式",
  wrong_review: "错题复习",
  preset_paper: "预置练习册",
  recommendation: "薄弱点专项",
  workbook: "自动组卷",
};

export function exerciseSourceLabel(source: string): string {
  return EXERCISE_SOURCE_LABELS[source] ?? source;
}
