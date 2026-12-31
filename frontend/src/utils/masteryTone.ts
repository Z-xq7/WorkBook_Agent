export type MasteryTone = "low" | "mid" | "high";

/**
 * 掌握度全站统一分档：
 * 低于 40% 待加强（琥珀），40%–59% 发展中（钴蓝），60% 及以上已掌握（青绿）。
 */
export function masteryTone(value: number): MasteryTone {
  if (!Number.isFinite(value) || value < 0.4) return "low";
  if (value < 0.6) return "mid";
  return "high";
}

/** 返回挂在元素上的语义色调类名，实际颜色由样式令牌决定。 */
export function masteryToneClass(value: number): string {
  return `mastery-tone--${masteryTone(value)}`;
}
