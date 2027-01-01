import { beijingHour } from "./beijingTime";
import type { PetAction, PetStickerId } from "./petCatalog";
import type { PetScope, PetTemperament } from "./petStorage";

export * from "./petCatalog";
export * from "./pagePetPomodoro";
export * from "./petStorage";

const viteEnv = (import.meta as ImportMeta & { env?: { BASE_URL?: string } }).env;
const ASSET_BASE = (viteEnv?.BASE_URL ?? "/").replace(/\/+$/, "");

export const PET_AVATAR_SRC = `${ASSET_BASE}/assistant/avatar.webp`;

/** 桌宠尺寸（CSS 像素），与精灵表 340×425 保持 4:5。 */
export const PET_WIDTH = 152;
export const PET_HEIGHT = 190;
export const PET_BUBBLE_WIDTH = 292;
/** 吸附侧栏时收窄气泡，避免伸进右侧正文内容。 */
export const PET_DOCKED_BUBBLE_WIDTH = 212;
/** 吸附侧栏时为挂牌、计时胶囊与窄气泡预留的顶部空间（像素）。 */
export const PET_DOCK_CHROME_HEIGHT = 44;
export const PET_MOBILE_BREAKPOINT = 760;
export const PET_ASSISTANT_SIDEBAR_BREAKPOINT = 1024;
export const PET_VIEWPORT_MARGIN = 12;

export const PET_INITIAL_SPEECH_DELAY_MS = 1_500;
export const PET_SPEECH_VISIBLE_MS = 5_000;
export const PET_SPEECH_GAP_MIN_MS = 30_000;
export const PET_SPEECH_GAP_MAX_MS = 40_000;
export const PET_AMBIENT_MIN_MS = 15_000;
export const PET_AMBIENT_MAX_MS = 20_000;
/** 连续两次自动气泡被忽略后进入安静休息（不再生气催促）。 */
export const PET_IGNORED_REST_THRESHOLD = 2;
export const PET_REST_DURATION_MS = 90_000;
export const PET_REACTION_VISIBLE_MS = 4_600;
export const PET_EVENT_VISIBLE_MS = 5_200;
export const PET_STICKER_BUBBLE_MS = 3_800;
export const PET_POMODORO_BUBBLE_MS = 6_000;
export const PET_BALL_VISIBLE_MS = 3_500;
export const PET_BALL_COOLDOWN_MS = 120_000;
export const PET_REVIEW_REMINDER_DELAY_MS = 3_000;

export interface PetCadence {
  /** 自动搭话间隔；安静档不主动搭话。 */
  readonly speechGapMinMs: number | null;
  readonly speechGapMaxMs: number | null;
  readonly bubbleVisibleMs: number;
  readonly ambientMinMs: number;
  readonly ambientMaxMs: number;
  readonly exerciseAmbientMinMs: number;
  readonly exerciseAmbientMaxMs: number;
}

/**
 * 三档主动程度（默认标准）。标准档对应评审建议：
 * 自动话语 30–40 秒、气泡 5 秒、环境动作 15–20 秒；练习作答页不随机弹文字、环境动作更低频。
 */
export const PET_CADENCE: Record<PetTemperament, PetCadence> = {
  quiet: {
    speechGapMinMs: null,
    speechGapMaxMs: null,
    bubbleVisibleMs: 5_000,
    ambientMinMs: 24_000,
    ambientMaxMs: 36_000,
    exerciseAmbientMinMs: 45_000,
    exerciseAmbientMaxMs: 60_000,
  },
  standard: {
    speechGapMinMs: 30_000,
    speechGapMaxMs: 40_000,
    bubbleVisibleMs: 5_000,
    ambientMinMs: 15_000,
    ambientMaxMs: 20_000,
    exerciseAmbientMinMs: 22_000,
    exerciseAmbientMaxMs: 32_000,
  },
  lively: {
    speechGapMinMs: 20_000,
    speechGapMaxMs: 30_000,
    bubbleVisibleMs: 6_000,
    ambientMinMs: 9_000,
    ambientMaxMs: 13_000,
    exerciseAmbientMinMs: 14_000,
    exerciseAmbientMaxMs: 20_000,
  },
};

export const PET_TEMPERAMENT_LABELS: Record<PetTemperament, string> = {
  quiet: "安静",
  standard: "标准",
  lively: "活泼",
};

export const PET_SCOPE_LABELS: Record<PetScope, string> = {
  all: "全站跟随",
  home: "仅首页显示",
};

export type PetSpeechKind = "care" | "tip" | "fact" | "chat" | "reaction";

export interface PetSpeechAction {
  readonly label: string;
  readonly to: string;
  /** 为 true 时先执行“问页页”（把页面上下文发送给学习助手）。 */
  readonly ask?: boolean;
}

export interface PetSpeech {
  readonly text: string;
  readonly kind: PetSpeechKind;
  readonly action: PetAction;
  /** 可选跳转按钮（到期复习提醒的“去复习”、错题安慰里的“问页页”）。 */
  readonly cta?: PetSpeechAction;
}

export const PET_SPEECH_KIND_LABELS: Record<PetSpeechKind, string> = {
  care: "时段关怀",
  tip: "学习小技巧",
  fact: "冷知识",
  chat: "页页日常",
  reaction: "学习反馈",
};

/**
 * 页页文案池：全部为本地固定的时段关怀、学习建议、真实冷知识与角色日常，
 * 不抓取或编造新闻；时间相关文案排在最前面，首次展示贴合当前北京时间。
 */
const LATE_NIGHT_LINES = [
  "夜猫子，这么晚还不睡是有什么心事吗？",
  "凌晨了，脑子也需要休息；刷完这一题就早点睡吧。",
  "夜深人静还在学习很厉害，但别忘了明天也要有精神。",
];

const MORNING_LINES = [
  "早上好，今天也按自己的节奏慢慢来。",
  "清晨脑子最清爽，适合把昨天的错题再过一遍。",
];

const NOON_LINES = [
  "中午啦，记得吃饭和午休，别让题目占了胃。",
  "学一会儿就起身活动一下，眼睛和脖子都要休息。",
];

const AFTERNOON_LINES = [
  "下午容易犯困，先做几道简单题热热身吧。",
  "把大任务拆小一点，完成一个就划掉一个。",
];

const EVENING_LINES = [
  "晚上好，把今天最简单的收获记下来再收工。",
  "今天已经比昨天多会了一点，早点休息吧。",
];

const TIP_LINES = [
  "小技巧：错题只复盘「为什么错」，比重新抄一遍答案更有效。",
  "小技巧：用「先回忆再看答案」复习，记得比自己以为的牢。",
  "小技巧：把一次练习拆成 15 分钟一段，比硬撑着刷一小时更专注。",
];

const FACT_LINES = [
  "冷知识：世界上第一位程序员 Ada Lovelace 在 19 世纪就写下了给分析机的算法。",
  "冷知识：编译器会先记下遇到的名字，检查无误后才把代码翻译成机器指令。",
];

const CARE_ACTION: PetAction = "greet";
const LATE_NIGHT_ACTION: PetAction = "encourage";

function makeEntry(
  text: string,
  kind: PetSpeechKind,
  action: PetAction,
): PetSpeech {
  return { text, kind, action };
}

function careEntries(lines: readonly string[], action: PetAction): PetSpeech[] {
  return lines.map((text) => makeEntry(text, "care", action));
}

function entriesByAction(
  lines: readonly string[],
  action: PetAction,
  kind: PetSpeechKind = "chat",
): PetSpeech[] {
  return lines.map((text) => makeEntry(text, kind, action));
}

/** 角色日常：随机弹出时使用的安全文案。 */
export const PET_PLAY_LINES = [
  "页页自己玩会儿纸团，你专心写，我就在旁边。",
  "嘿，接住这个纸团——好吧，我自己玩也很开心。",
] as const;

export const PET_BORED_LINES = [
  "好无聊呀，你什么时候才理我？",
  "页页已经数完三遍书签的褶子了……",
] as const;

export const PET_LONELY_LINES = [
  "陪我待一会儿嘛，我不吵你。",
  "页页有点想你了，忙完记得看我一眼。",
] as const;

export const PET_SLEEP_LINES = [
  "困了……我先眯一小会儿，有事叫我。",
  "夜深了，页页靠着书签打个盹。",
] as const;

const PET_GENTLE_CHAT_LINES: readonly { text: string; action: PetAction }[] = [
  { text: "今天也辛苦啦，页页给你递一颗小星星。", action: "encourage" },
  { text: "写完这一小段就伸个懒腰吧，页页陪你。", action: "encourage" },
  { text: "页页在呢，需要我陪你学会儿吗？", action: "greet" },
];

/** 摸摸头 / 点击页页时的回应。 */
export const PET_CLICK_SPEECHES: readonly PetSpeech[] = [
  makeEntry("被你摸摸头，电量满格！", "chat", "celebrate"),
  makeEntry("嘿嘿，页页在呢。", "chat", "greet"),
  makeEntry("揉揉头，页页陪你一起加油。", "chat", "encourage"),
  makeEntry("要不要伸个懒腰？页页陪你歇十秒。", "chat", "encourage"),
];

/** 连续摸摸头第三次起的害羞回应。 */
export const PET_SHY_SPEECHES: readonly PetSpeech[] = [
  makeEntry("别、别一直摸啦……耳朵要红了。", "chat", "shy"),
  makeEntry("再摸下去，页页要躲进书签里了。", "chat", "shy"),
];

/** 拖动落地后的俏皮回应。 */
export const PET_DRAG_SPEECHES: readonly PetSpeech[] = entriesByAction(
  [
    "哇——别拎着我的书签尾巴！",
    "放我下来啦，我会自己走。",
    "好啦好啦，站在这儿陪你。",
  ],
  "greet",
);

/** 被大幅度甩动后的眩晕回应。 */
export const PET_DIZZY_SPEECHES: readonly PetSpeech[] = entriesByAction(
  ["转、转晕了……先让我扶着书签缓一缓。", "眼前的字都在打转了……"],
  "dizzy",
);

/** 按当前北京时间生成完整页页话语池，首条一定是当前时段的彩蛋。 */
export function buildPetSpeechPool(date: Date): PetSpeech[] {
  const hour = beijingHour(date);
  let timely: PetSpeech[];
  if (hour < 5) timely = careEntries(LATE_NIGHT_LINES, LATE_NIGHT_ACTION);
  else if (hour < 11) timely = careEntries(MORNING_LINES, CARE_ACTION);
  else if (hour < 14) timely = careEntries(NOON_LINES, CARE_ACTION);
  else if (hour < 18) timely = careEntries(AFTERNOON_LINES, CARE_ACTION);
  else timely = careEntries(EVENING_LINES, CARE_ACTION);

  const general: PetSpeech[] = [
    ...entriesByAction(TIP_LINES, "think", "tip"),
    ...entriesByAction(FACT_LINES, "celebrate", "fact"),
  ];

  const chatter: PetSpeech[] = [
    ...entriesByAction(PET_PLAY_LINES, "play"),
    ...entriesByAction(PET_BORED_LINES, "bored"),
    ...entriesByAction(PET_LONELY_LINES, "lonely"),
    ...PET_GENTLE_CHAT_LINES.map((entry) =>
      makeEntry(entry.text, "chat", entry.action),
    ),
  ];
  if (hour < 5 || hour >= 21) {
    chatter.push(...entriesByAction(PET_SLEEP_LINES, "sleep"));
  }

  return [...timely, ...general, ...chatter];
}

/** 从列表中按给定随机函数抽取一项；空列表返回 undefined。 */
export function pickFrom<T>(
  list: readonly T[],
  random: () => number = Math.random,
): T | undefined {
  if (list.length === 0) return undefined;
  const value = random();
  const safe = Number.isFinite(value) ? Math.min(Math.max(value, 0), 0.999999) : 0;
  return list[Math.floor(safe * list.length)];
}

/** 随机抽取下一条话语，避开刚刚说过的文案；池中只有一条时原样返回。 */
export function pickPetSpeech(
  pool: readonly PetSpeech[],
  excludeText: string | null,
  random: () => number = Math.random,
): PetSpeech | undefined {
  if (pool.length === 0) return undefined;
  const candidates = pool.filter((entry) => entry.text !== excludeText);
  return pickFrom(candidates.length > 0 ? candidates : pool, random);
}

/** 气泡展示期间保持对应动作的循环动作（不短暂播放后回到待机）。 */
export function isSpeechHoldAction(action: PetAction): boolean {
  return (
    action === "think" ||
    action === "encourage" ||
    action === "sleep" ||
    action === "bored" ||
    action === "lonely" ||
    action === "angry" ||
    action === "read" ||
    action === "point"
  );
}

export interface PetMasteryUp {
  readonly name: string;
  readonly before: number;
  readonly after: number;
}

export interface MasteryChangeLike {
  readonly knowledge_point_id: string;
  readonly knowledge_point_name: string;
  readonly before_value: number;
  readonly after_value: number;
}

function crossedThreshold(before: number, after: number): number | null {
  for (const threshold of [0.6, 0.4]) {
    if (before < threshold - 1e-9 && after >= threshold - 1e-9) return threshold;
  }
  return null;
}

/**
 * 从掌握度变化记录中找出跨过 40% / 60% 阈值的考点（真实数据，不做任何估算）；
 * 同一考点只保留跨过最高阈值的一条，按阈值与提升幅度排序。
 */
export function extractMasteryUps(
  changes: readonly MasteryChangeLike[] | null | undefined,
): PetMasteryUp[] {
  const best = new Map<
    string,
    { name: string; before: number; after: number; threshold: number }
  >();
  for (const change of changes ?? []) {
    const threshold = crossedThreshold(change.before_value, change.after_value);
    if (threshold === null) continue;
    const previous = best.get(change.knowledge_point_id);
    if (
      !previous ||
      threshold > previous.threshold ||
      (threshold === previous.threshold && change.after_value > previous.after)
    ) {
      best.set(change.knowledge_point_id, {
        name: change.knowledge_point_name,
        before: change.before_value,
        after: change.after_value,
        threshold,
      });
    }
  }
  return [...best.values()]
    .sort(
      (left, right) =>
        right.threshold - left.threshold || right.after - left.after,
    )
    .map(({ name, before, after }) => ({ name, before, after }));
}

function pct(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function masteryUpSentence(ups: readonly PetMasteryUp[]): string {
  const top = ups[0]!;
  const extra = ups.length > 1 ? `，另外 ${ups.length - 1} 个考点也进步了` : "";
  return `「${top.name}」掌握度从 ${pct(top.before)} 升到 ${pct(top.after)}${extra}`;
}

/** 单题判定反馈：答错安慰、连对里程碑 combo（答对普通题只播放短动作，不弹气泡）。 */
export function buildAnswerReaction(correct: boolean, streak: number): PetSpeech {
  if (!correct) {
    return makeEntry("错一题没关系，先看懂解析再走。", "reaction", "comfort");
  }
  if (streak >= 3 && streak % 3 === 0) {
    return makeEntry(`连对 ${streak} 题！节奏正好，保持住。`, "reaction", "combo");
  }
  return makeEntry("答对了，稳稳拿下。", "reaction", "nod");
}

/** 整卷提交反馈：优先提示掌握度升级，其次全对，再按正确率给不同动作。 */
export function buildSubmitReaction(
  correct: number,
  total: number,
  masteryUps: readonly PetMasteryUp[],
): PetSpeech {
  if (masteryUps.length > 0) {
    return makeEntry(
      `${masteryUpSentence(masteryUps)}，又扎实了一点。`,
      "reaction",
      "gift",
    );
  }
  if (total > 0 && correct === total) {
    return makeEntry(`全对！${total} 题都答对了，太漂亮了。`, "reaction", "celebrate");
  }
  const ratio = total > 0 ? correct / total : 0;
  if (ratio >= 0.6) {
    return makeEntry(`答对 ${correct} / ${total} 题，节奏不错。`, "reaction", "nod");
  }
  return makeEntry(
    `这卷答对 ${correct} / ${total} 题，错题已经收进错题本，晚点一起过一遍。`,
    "reaction",
    "comfort",
  );
}

/** 错题复习单题反馈：出师庆祝、掌握度升级、答对点头、答错安慰。 */
export function buildReviewReaction(
  correct: boolean,
  mastered: boolean,
  masteryUps: readonly PetMasteryUp[],
): PetSpeech {
  if (mastered) {
    return makeEntry("又一道错题出师啦，复习没白费。", "reaction", "celebrate");
  }
  if (masteryUps.length > 0) {
    return makeEntry(`${masteryUpSentence(masteryUps)}。`, "reaction", "gift");
  }
  if (correct) {
    return makeEntry("复习答对！这一轮稳稳拿下。", "reaction", "nod");
  }
  return makeEntry("没关系，这道题下次再遇到就不怕了。", "reaction", "comfort");
}

/** 到期复习提醒：指向右方并用真实数量，附带跳转按钮。 */
export function buildReviewReminderSpeech(dueCount: number): PetSpeech {
  return {
    text: `今天有 ${dueCount} 道错题到期待复习，要我带你去吗？`,
    kind: "reaction",
    action: "point",
    cta: { label: "去复习", to: "/wrong?tab=today" },
  };
}

/** 单题 / 整卷 / 复习反馈可尝试发放的书签（已拥有时由发放函数忽略）。 */
export function stickersForAnswer(correct: boolean, streak: number): PetStickerId[] {
  if (!correct) return [];
  return streak >= 3 ? ["combo-3"] : [];
}

export function stickersForSubmit(
  correct: number,
  total: number,
  masteryUps: readonly PetMasteryUp[],
): PetStickerId[] {
  const ids: PetStickerId[] = [];
  if (total > 0 && correct === total) ids.push("all-correct");
  if (masteryUps.length > 0) ids.push("mastery-up");
  return ids;
}

export function stickersForReview(
  _correct: boolean,
  _mastered: boolean,
  masteryUps: readonly PetMasteryUp[],
): PetStickerId[] {
  const ids: PetStickerId[] = ["review-done"];
  if (masteryUps.length > 0) ids.push("mastery-up");
  return ids;
}

/** 把新解锁的书签标题拼到气泡文案后面，没有新书签时原样返回。 */
export function appendStickerNote(text: string, titles: readonly string[]): string {
  if (titles.length === 0) return text;
  return `${text} 新书签：${titles.map((title) => `「${title}」`).join("")}。`;
}

export interface PetViewport {
  readonly width: number;
  readonly height: number;
}

export function clampPetPosition(
  nextX: number,
  nextY: number,
  viewport: PetViewport,
  margin: number = PET_VIEWPORT_MARGIN,
): { x: number; y: number } {
  const maxX = Math.max(margin, viewport.width - PET_WIDTH - margin);
  const maxY = Math.max(margin, viewport.height - PET_HEIGHT - margin);
  return {
    x: Math.min(Math.max(nextX, margin), maxX),
    y: Math.min(Math.max(nextY, margin), maxY),
  };
}

/** 窄屏与学习助手单栏布局下不渲染桌宠，避免遮挡输入区。 */
export function isPetSuppressedAt(width: number, path: string): boolean {
  if (width <= PET_MOBILE_BREAKPOINT) return true;
  if (/^\/assistant(?:\/|$)/.test(path) && width <= PET_ASSISTANT_SIDEBAR_BREAKPOINT) {
    return true;
  }
  return false;
}

/** 显示范围：仅首页显示时，非首页路径不渲染桌宠。 */
export function isPetSuppressedByScope(scope: PetScope, path: string): boolean {
  if (scope !== "home") return false;
  return path !== "/" && path !== "";
}

/**
 * 吸附左侧导航栏的空白区（导航项与账号卡之间）：不遮挡右侧正文内容。
 * 空间不足或侧栏过窄时返回 null，由调用方回退到右下角。
 */
export function computeSidebarDock(options: {
  readonly sidebarLeft: number;
  readonly sidebarWidth: number;
  readonly navBottom: number;
  readonly accountTop: number;
}): { x: number; y: number } | null {
  const { sidebarLeft, sidebarWidth, navBottom, accountTop } = options;
  if (sidebarWidth < PET_WIDTH + 16) return null;
  const top = navBottom + 6;
  const bottom = accountTop - 8;
  // 预留角色本体 + 顶部挂牌 / 计时胶囊 / 窄气泡所需空间，避免吸附后仍压住导航或账号卡。
  if (bottom - top < PET_HEIGHT + PET_DOCK_CHROME_HEIGHT) return null;
  return {
    x: Math.round(sidebarLeft + (sidebarWidth - PET_WIDTH) / 2),
    y: Math.round(bottom - PET_HEIGHT),
  };
}

export interface PetBubblePlacement {
  readonly below: boolean;
  readonly alignLeft: boolean;
}

/** 根据气泡文字估算高度，选择不会被视口裁切的上/下与左/右展开方向。 */
export function computeBubblePlacement(options: {
  readonly x: number;
  readonly y: number;
  readonly text: string;
  readonly viewportWidth: number;
  readonly viewportHeight: number;
  readonly bubbleWidth?: number;
}): PetBubblePlacement {
  const { x, y, text, viewportWidth, viewportHeight } = options;
  const width = options.bubbleWidth ?? PET_BUBBLE_WIDTH;
  const charsPerLine = Math.max(1, Math.floor((width - 26) / 13));
  const lines = Math.max(1, Math.ceil(Array.from(text).length / charsPerLine));
  const bubbleHeight = 76 + (lines - 1) * 22;
  const belowTop = y + PET_HEIGHT - 22;
  const aboveBottom = y + 26;
  const fitsBelow = belowTop + bubbleHeight <= viewportHeight - 8;
  const fitsAbove = aboveBottom - bubbleHeight >= 8;
  let below: boolean;
  if (fitsBelow && !fitsAbove) below = true;
  else if (fitsAbove && !fitsBelow) below = false;
  else if (!fitsAbove && !fitsBelow) {
    below = viewportHeight - (y + PET_HEIGHT) > y;
  } else below = y < 210;

  const rightAlignedLeft = x + PET_WIDTH - 4 - width;
  const leftAlignedRight = x + 4 + width;
  const fitsRightSide = rightAlignedLeft >= 8;
  const fitsLeftSide = leftAlignedRight <= viewportWidth - 8;
  let alignLeft: boolean;
  if (fitsLeftSide && !fitsRightSide) alignLeft = true;
  else if (fitsRightSide && !fitsLeftSide) alignLeft = false;
  else if (!fitsLeftSide && !fitsRightSide) {
    alignLeft = x < viewportWidth - PET_WIDTH - x;
  } else alignLeft = x < 200;
  return { below, alignLeft };
}

/** 纸团落点（相对桌宠容器左上角），限制在视口内，避免飞出去点不到。 */
export function computeBallPlacement(options: {
  readonly x: number;
  readonly y: number;
  readonly side: -1 | 1;
  readonly reach: number;
  readonly lift: number;
  readonly viewportWidth: number;
  readonly viewportHeight: number;
  readonly ballSize?: number;
}): { left: number; top: number } {
  const { x, y, side, reach, lift, viewportWidth, viewportHeight } = options;
  const size = options.ballSize ?? 22;
  const rawLeft = side < 0 ? -reach : PET_WIDTH + reach * 0.55 - size;
  const rawTop = 48 + lift;
  const worldLeft = Math.min(
    Math.max(x + rawLeft, 8),
    Math.max(8, viewportWidth - size - 8),
  );
  const worldTop = Math.min(
    Math.max(y + rawTop, 8),
    Math.max(8, viewportHeight - size - 8),
  );
  return { left: Math.round(worldLeft - x), top: Math.round(worldTop - y) };
}
