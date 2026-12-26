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

export function formatBeijingDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const pick = (type: Intl.DateTimeFormatPartTypes): string =>
    parts.find((part) => part.type === type)?.value ?? "";
  return `${pick("year")}-${pick("month")}-${pick("day")}`;
}
