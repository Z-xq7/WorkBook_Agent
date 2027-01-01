import { beijingHour } from "./beijingTime";

/**
 * 首页“学习小纸条”文案池：全部为本地固定的时间关怀、学习建议与冷知识，
 * 不抓取或伪造新闻；时间相关文案排在最前面，保证首次展示贴合当前时段。
 */
const LATE_NIGHT_WHISPERS = [
  "夜猫子，这么晚还不睡是有什么心事吗？",
  "凌晨了，脑子也需要休息；刷完这一题就早点睡吧。",
  "夜深人静还在学习很厉害，但别忘了明天也要有精神。",
];

const MORNING_WHISPERS = [
  "早上好，今天也按自己的节奏慢慢来。",
  "清晨脑子最清爽，适合把昨天的错题再过一遍。",
];

const NOON_WHISPERS = [
  "中午啦，记得吃饭和午休，别让题目占了胃。",
  "学一会儿就起身活动一下，眼睛和脖子都要休息。",
];

const AFTERNOON_WHISPERS = [
  "下午容易犯困，先做几道简单题热热身吧。",
  "把大任务拆小一点，完成一个就划掉一个。",
];

const EVENING_WHISPERS = [
  "晚上好，把今天最简单的收获记下来再收工。",
  "今天已经比昨天多会了一点，早点休息吧。",
];

const GENERAL_WHISPERS = [
  "小技巧：错题只复盘「为什么错」，比重新抄一遍答案更有效。",
  "小技巧：用「先回忆再看答案」复习，记得比自己以为的牢。",
  "小技巧：把一次练习拆成 15 分钟一段，比硬撑着刷一小时更专注。",
  "冷知识：世界上第一位程序员 Ada Lovelace 在 19 世纪就写下了给分析机的算法。",
  "冷知识：编译器会先记下遇到的名字，检查无误后才把代码翻译成机器指令。",
];

/** 按当前北京时间组装首页小纸条文案，首条一定是当前时段的彩蛋。 */
export function buildHomeWhispers(date: Date): string[] {
  const hour = beijingHour(date);
  let timely: string[];
  if (hour < 5) timely = LATE_NIGHT_WHISPERS;
  else if (hour < 11) timely = MORNING_WHISPERS;
  else if (hour < 14) timely = NOON_WHISPERS;
  else if (hour < 18) timely = AFTERNOON_WHISPERS;
  else timely = EVENING_WHISPERS;
  return [...timely, ...GENERAL_WHISPERS];
}

export type HomeWhisperKind = "care" | "tip" | "fact";

export type HomeWhisperMood = "greet" | "think" | "celebrate" | "encourage";

export const HOME_WHISPER_KIND_LABELS: Record<HomeWhisperKind, string> = {
  care: "时段关怀",
  tip: "学习小技巧",
  fact: "冷知识",
};

/** 按固定前缀识别纸条类型，供页页切换标签与动作。 */
export function classifyHomeWhisper(text: string): HomeWhisperKind {
  if (text.startsWith("小技巧：")) return "tip";
  if (text.startsWith("冷知识：")) return "fact";
  return "care";
}

/** 页页动作语义：小技巧思考、冷知识庆祝、深夜安慰、其余时段挥手问候。 */
export function homeWhisperMood(text: string): HomeWhisperMood {
  const kind = classifyHomeWhisper(text);
  if (kind === "tip") return "think";
  if (kind === "fact") return "celebrate";
  if (
    text.includes("夜猫子") ||
    text.includes("凌晨") ||
    text.includes("夜深人静")
  ) {
    return "encourage";
  }
  return "greet";
}
