import { beijingHour } from "./beijingTime";

export const PET_ACTIONS = [
  "idle",
  "greet",
  "think",
  "celebrate",
  "encourage",
  "play",
  "bored",
  "lonely",
  "angry",
  "sleep",
  "drag",
] as const;

export type PetAction = (typeof PET_ACTIONS)[number];

export interface PetActionMeta {
  readonly src: string;
  readonly frames: number;
  readonly frameMs: number;
  readonly durationMs: number;
  readonly loop: boolean;
}

const viteEnv = (import.meta as ImportMeta & { env?: { BASE_URL?: string } }).env;
const ASSET_BASE = (viteEnv?.BASE_URL ?? "/").replace(/\/+$/, "");
const PET_SHEET_ROOT = `${ASSET_BASE}/assistant/pet`;

function sheet(action: string): string {
  return `${PET_SHEET_ROOT}/${action}.webp`;
}

/** 11 组动作精灵表元数据：全部与 public/assistant/pet 下素材一一对应。 */
export const PET_ACTION_META: Record<PetAction, PetActionMeta> = {
  idle: { src: sheet("idle"), frames: 12, frameMs: 125, durationMs: 1500, loop: true },
  greet: { src: sheet("greet"), frames: 12, frameMs: 90, durationMs: 1080, loop: false },
  think: { src: sheet("think"), frames: 10, frameMs: 120, durationMs: 1200, loop: true },
  celebrate: { src: sheet("celebrate"), frames: 12, frameMs: 80, durationMs: 960, loop: false },
  encourage: { src: sheet("encourage"), frames: 10, frameMs: 120, durationMs: 1200, loop: true },
  play: { src: sheet("play"), frames: 15, frameMs: 85, durationMs: 1275, loop: false },
  bored: { src: sheet("bored"), frames: 14, frameMs: 160, durationMs: 2240, loop: true },
  lonely: { src: sheet("lonely"), frames: 12, frameMs: 110, durationMs: 1320, loop: true },
  angry: { src: sheet("angry"), frames: 14, frameMs: 80, durationMs: 1120, loop: false },
  sleep: { src: sheet("sleep"), frames: 12, frameMs: 240, durationMs: 2880, loop: true },
  drag: { src: sheet("drag"), frames: 10, frameMs: 90, durationMs: 900, loop: true },
};

export const PET_ASSET_ROOT = `${ASSET_BASE}/assistant`;
export const PET_AVATAR_SRC = `${PET_ASSET_ROOT}/avatar.webp`;
export const PET_FX_SPARKLES = `${PET_ASSET_ROOT}/fx_sparkles.webp`;
export const PET_FX_CONFETTI = `${PET_ASSET_ROOT}/fx_confetti.webp`;

export const PET_STORAGE_ENABLED = "workbook.pagePagePet.enabled";
export const PET_STORAGE_POSITION = "workbook.pagePagePet.position";
export const PET_STORAGE_CHAT_PAUSED = "workbook.pagePagePet.chatPaused";

/** 桌宠尺寸（CSS 像素），与精灵表 340×425 保持 4:5。 */
export const PET_WIDTH = 152;
export const PET_HEIGHT = 190;
export const PET_BUBBLE_WIDTH = 292;
export const PET_MOBILE_BREAKPOINT = 760;
export const PET_ASSISTANT_SIDEBAR_BREAKPOINT = 1024;
export const PET_VIEWPORT_MARGIN = 12;

export const PET_INITIAL_SPEECH_DELAY_MS = 1_500;
export const PET_SPEECH_VISIBLE_MS = 9_000;
export const PET_SPEECH_GAP_MIN_MS = 16_000;
export const PET_SPEECH_GAP_MAX_MS = 28_000;
export const PET_AMBIENT_MIN_MS = 7_000;
export const PET_AMBIENT_MAX_MS = 13_000;
export const PET_IGNORED_ANGRY_THRESHOLD = 2;
export const PET_ANGRY_DELAY_MS = 650;
export const PET_ANGRY_VISIBLE_MS = 8_000;
export const PET_REACTION_VISIBLE_MS = 5_200;

export type PetSpeechKind = "care" | "tip" | "fact" | "chat";

export interface PetSpeech {
  readonly text: string;
  readonly kind: PetSpeechKind;
  readonly action: PetAction;
}

export const PET_SPEECH_KIND_LABELS: Record<PetSpeechKind, string> = {
  care: "时段关怀",
  tip: "学习小技巧",
  fact: "冷知识",
  chat: "页页日常",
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

/** 角色日常：随机弹出时使用的安全文案（不含生气触发句）。 */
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

/** 被发现长时间冷落时的生气台词。 */
export const PET_ANGRY_SPEECHES: readonly PetSpeech[] = entriesByAction(
  [
    "喂——你已经很久没理我了！",
    "再不理我，我就把你的草稿纸折成纸飞机了！",
    "哼，我先转过去冷静一下。",
  ],
  "angry",
);

/** 摸摸头 / 点击页页时的回应。 */
export const PET_CLICK_SPEECHES: readonly PetSpeech[] = [
  makeEntry("被你摸摸头，电量满格！", "chat", "celebrate"),
  makeEntry("嘿嘿，页页在呢。", "chat", "greet"),
  makeEntry("揉揉头，页页陪你一起加油。", "chat", "encourage"),
  makeEntry("要不要伸个懒腰？页页陪你歇十秒。", "chat", "encourage"),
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

export function isSpeechHoldAction(action: PetAction): boolean {
  return (
    action === "think" ||
    action === "encourage" ||
    action === "sleep" ||
    action === "bored" ||
    action === "lonely" ||
    action === "angry"
  );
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
}): PetBubblePlacement {
  const { x, y, text, viewportWidth, viewportHeight } = options;
  const charsPerLine = Math.max(1, Math.floor((PET_BUBBLE_WIDTH - 26) / 13));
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

  const rightAlignedLeft = x + PET_WIDTH - 4 - PET_BUBBLE_WIDTH;
  const leftAlignedRight = x + 4 + PET_BUBBLE_WIDTH;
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
