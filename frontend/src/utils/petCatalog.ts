import { beijingDateKey } from "./beijingTime";

/** 精灵表原帧尺寸，与美术交付 manifest 保持一致。 */
export const PET_FRAME_WIDTH = 340;
export const PET_FRAME_HEIGHT = 425;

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
  "read",
  "nod",
  "comfort",
  "combo",
  "stretch",
  "focus",
  "point",
  "sip",
  "shy",
  "dizzy",
  "gift",
] as const;

export type PetAction = (typeof PET_ACTIONS)[number];

/**
 * 单次动作结束姿态：
 * - seamless_loop：循环动作首尾闭合
 * - idle：末帧回到 idle，可无缝切回
 * - start_pose / custom_pose：末帧不是 idle，结束前需要淡出再切回 idle
 */
export type PetActionEnd =
  | "seamless_loop"
  | "idle"
  | "start_pose"
  | "custom_pose";

export interface PetActionMeta {
  readonly src: string;
  readonly frames: number;
  readonly frameMs: number;
  readonly durationMs: number;
  readonly loop: boolean;
  readonly endsAt: PetActionEnd;
  readonly label: string;
}

const viteEnv = (import.meta as ImportMeta & { env?: { BASE_URL?: string } }).env;
const ASSET_BASE = (viteEnv?.BASE_URL ?? "/").replace(/\/+$/, "");
const PET_SHEET_ROOT = `${ASSET_BASE}/assistant/pet`;
export const PET_ASSET_ROOT = `${ASSET_BASE}/assistant`;
export const PET_PROP_ROOT = `${PET_ASSET_ROOT}/props`;

function sheet(action: string): string {
  return `${PET_SHEET_ROOT}/${action}.webp`;
}

function actionMeta(
  action: PetAction,
  frames: number,
  frameMs: number,
  loop: boolean,
  endsAt: PetActionEnd,
  label: string,
): PetActionMeta {
  return {
    src: sheet(action),
    frames,
    frameMs,
    durationMs: frames * frameMs,
    loop,
    endsAt,
    label,
  };
}

/** 22 组动作精灵表元数据：帧数 / 帧耗时 / 循环 / 结束姿态均取自美术交付 manifest（2027-01-01 v2）。 */
export const PET_ACTION_META: Record<PetAction, PetActionMeta> = {
  idle: actionMeta("idle", 40, 40, true, "seamless_loop", "待机 · 呼吸眨眼"),
  greet: actionMeta("greet", 30, 33, false, "idle", "打招呼 · 挥手问好"),
  think: actionMeta("think", 30, 40, true, "seamless_loop", "思考 · 托腮琢磨"),
  celebrate: actionMeta("celebrate", 30, 33, false, "idle", "庆祝 · 欢呼跳跃"),
  encourage: actionMeta("encourage", 30, 40, true, "seamless_loop", "鼓励 · 举星打气"),
  play: actionMeta("play", 36, 33, false, "idle", "自娱自乐 · 抛纸团"),
  bored: actionMeta("bored", 40, 45, true, "seamless_loop", "无聊 · 趴着发呆"),
  lonely: actionMeta("lonely", 30, 40, true, "seamless_loop", "想要陪伴 · 张望等待"),
  angry: actionMeta("angry", 30, 33, false, "idle", "生气 · 跺脚鼓腮"),
  sleep: actionMeta("sleep", 40, 50, true, "seamless_loop", "睡觉 · 蜷缩呼吸"),
  drag: actionMeta("drag", 24, 40, true, "seamless_loop", "被拎起 · 轻轻晃动"),
  read: actionMeta("read", 40, 45, true, "seamless_loop", "阅读 · 翻书抬头"),
  nod: actionMeta("nod", 24, 40, false, "start_pose", "点头 · 认真认可"),
  comfort: actionMeta("comfort", 35, 40, false, "start_pose", "安慰 · 递纸巾轻拍"),
  combo: actionMeta("combo", 30, 33, false, "start_pose", "连对 · 翻书生风"),
  stretch: actionMeta("stretch", 36, 40, false, "start_pose", "休息 · 伸懒腰举牌"),
  focus: actionMeta("focus", 40, 50, true, "seamless_loop", "专注 · 戴耳塞台灯"),
  point: actionMeta("point", 32, 40, true, "seamless_loop", "指向 · 指路提醒"),
  sip: actionMeta("sip", 28, 40, false, "start_pose", "喝热饮 · 捧杯小憩"),
  shy: actionMeta("shy", 28, 33, false, "start_pose", "害羞 · 捂脸偷看"),
  dizzy: actionMeta("dizzy", 30, 33, false, "custom_pose", "晕乎 · 晃头扶额"),
  gift: actionMeta("gift", 32, 40, false, "custom_pose", "送礼 · 书签惊喜"),
};

/** 单次动作末帧不是 idle 时，结束前需要淡出再切回 idle。 */
export function needsFadeOut(action: PetAction): boolean {
  const meta = PET_ACTION_META[action];
  return !meta.loop && meta.endsAt !== "idle";
}

export type PetPropId =
  | "blank_sign"
  | "desk_lamp"
  | "earplugs"
  | "maple"
  | "snowflake"
  | "sakura"
  | "lantern";

export type PetPropLayer = "front" | "back" | "overlay";

export interface PetPropMeta {
  readonly id: PetPropId;
  readonly src: string;
  readonly label: string;
  readonly size: readonly [number, number];
  /** 在 340×425 画布上的建议渲染宽度。 */
  readonly displayWidth: number;
  /** 在 340×425 画布坐标系里的中心锚点。 */
  readonly anchor: { readonly x: number; readonly y: number };
  readonly layer: PetPropLayer;
}

function propMeta(
  id: PetPropId,
  label: string,
  size: [number, number],
  displayWidth: number,
  x: number,
  y: number,
  layer: PetPropLayer,
): PetPropMeta {
  return {
    id,
    src: `${PET_PROP_ROOT}/${id}.webp`,
    label,
    size,
    displayWidth,
    anchor: { x, y },
    layer,
  };
}

/** 7 件独立透明道具叠加层，锚点与宽度取自美术交付 manifest。 */
export const PET_PROP_META: Record<PetPropId, PetPropMeta> = {
  blank_sign: propMeta("blank_sign", "空白小提示牌", [128, 128], 108, 170, 280, "front"),
  desk_lamp: propMeta("desk_lamp", "小台灯", [96, 96], 84, 76, 362, "back"),
  earplugs: propMeta("earplugs", "珊瑚橙耳塞", [96, 96], 44, 216, 110, "front"),
  maple: propMeta("maple", "枫叶挂件", [96, 96], 64, 38, 50, "overlay"),
  snowflake: propMeta("snowflake", "雪花挂件", [96, 96], 60, 38, 50, "overlay"),
  sakura: propMeta("sakura", "樱花挂件", [96, 96], 60, 38, 50, "overlay"),
  lantern: propMeta("lantern", "小灯笼挂件", [96, 96], 48, 38, 52, "overlay"),
};

/**
 * 按北京时间返回当日季节 / 节庆挂件：
 * 元旦（1/1–1/3）灯笼；冬季（12–2 月）雪花；春季（3–5 月）樱花；秋季（9–11 月）枫叶；夏季留空。
 */
export function seasonalPropFor(date: Date): PetPropId | null {
  const key = beijingDateKey(date);
  const month = Number(key.slice(5, 7));
  const day = Number(key.slice(8, 10));
  if (month === 1 && day >= 1 && day <= 3) return "lantern";
  if (month === 12 || month === 1 || month === 2) return "snowflake";
  if (month >= 3 && month <= 5) return "sakura";
  if (month >= 9 && month <= 11) return "maple";
  return null;
}

export type PetStickerId =
  | "combo-3"
  | "all-correct"
  | "focus-25"
  | "review-done"
  | "mastery-up"
  | "daily-goal"
  | "study-streak-3"
  | "hint-solve"
  | "ball-catch";

/** 9 种不同书签造型，避免收集册像统一图标成就墙。 */
export type PetBookmarkShape =
  | "classic"
  | "swallowtail"
  | "flag"
  | "arch"
  | "leaf"
  | "tag"
  | "round"
  | "ribbon"
  | "stamp";

/** 48×72 书签轮廓路径（顶部为书签头，底部为各不相同的缺角 / 尖角 / 圆角）。 */
export const PET_BOOKMARK_SHAPES: Record<PetBookmarkShape, string> = {
  classic: "M10 5h28v60l-14-9-14 9z",
  swallowtail: "M10 5h28v60l-7-8-7 8-7-8-7 8z",
  flag: "M10 5h28v53l-28 10z",
  arch: "M10 13a14 8 0 0 1 28 0v52l-14-9-14 9z",
  leaf: "M24 4l13 10v49l-13 9-13-9V14z",
  tag: "M10 10l9-6h19v61l-14-9-14 9z",
  round: "M8 27a16 16 0 0 1 32 0v39l-16-8-16 8z",
  ribbon: "M12 5h24l6 9v51l-18-10-18 10V14z",
  stamp: "M12 6h24v56l-6-5-6 5-6-5-6 5z",
};

export interface PetStickerDef {
  readonly id: PetStickerId;
  readonly title: string;
  readonly description: string;
  readonly shape: PetBookmarkShape;
  /** 书签主色（填充），图标用纸白色描边。 */
  readonly tone: string;
  /** 24×24 小插画路径（描边绘制，绘制在书签中部）。 */
  readonly iconPaths: readonly string[];
}

/** 书签收集册：每枚书签只在真实学习 / 互动事件达成后发放，不设积分与抽奖。 */
export const PET_STICKERS: readonly PetStickerDef[] = [
  {
    id: "combo-3",
    title: "连对三题",
    description: "一次练习里连续答对 3 题",
    shape: "classic",
    tone: "#c2711c",
    iconPaths: [
      "M12 3.2c2.4 3 4.8 5 4.8 8.8a4.8 4.8 0 0 1-9.6 0c0-1.7.7-3.1 1.9-4.4.1 1.4.9 2.2 1.7 2.2 0-2.4.3-4.5 1.2-6.6z",
    ],
  },
  {
    id: "all-correct",
    title: "全对通关",
    description: "提交一份练习并全部答对",
    shape: "swallowtail",
    tone: "#2457d6",
    iconPaths: [
      "M5 5.6c2.5-.7 4.9-.4 7 1 2.1-1.4 4.5-1.7 7-1v12.6c-2.5-.7-4.9-.4-7 1-2.1-1.4-4.5-1.7-7-1z",
      "M12 6.6v12.4",
    ],
  },
  {
    id: "focus-25",
    title: "专注时光",
    description: "完成一次 15 分钟以上的专注",
    shape: "arch",
    tone: "#0f766e",
    iconPaths: [
      "M12 4.6a7.4 7.4 0 1 1 0 14.8 7.4 7.4 0 0 1 0-14.8z",
      "M12 8v4.4l3 1.8",
    ],
  },
  {
    id: "review-done",
    title: "复习打卡",
    description: "完成一次到期复习",
    shape: "ribbon",
    tone: "#2f7d4f",
    iconPaths: ["M19 12a7 7 0 1 1-2.05-4.95", "M19 5v4h-4", "M9 12.2l2.2 2.2 4-4.4"],
  },
  {
    id: "mastery-up",
    title: "掌握升级",
    description: "考点掌握度跨过 40% 或 60% 阈值",
    shape: "leaf",
    tone: "#7d4a8f",
    iconPaths: ["M4 17l5-5 3.4 3.2L20 7", "M15.2 7H20v4.8"],
  },
  {
    id: "daily-goal",
    title: "今日达标",
    description: "完成今日练习目标",
    shape: "flag",
    tone: "#c2410c",
    iconPaths: [
      "M12 4.5a7.5 7.5 0 1 1 0 15 7.5 7.5 0 0 1 0-15z",
      "M12 8.2a3.8 3.8 0 1 1 0 7.6 3.8 3.8 0 0 1 0-7.6z",
    ],
  },
  {
    id: "study-streak-3",
    title: "三日坚持",
    description: "连续三天完成真实学习任务",
    shape: "tag",
    tone: "#b63b4d",
    iconPaths: [
      "M5 6.5h14v12.8H5z",
      "M5 10.3h14",
      "M8.6 4.6v3.2M15.4 4.6v3.2",
    ],
  },
  {
    id: "hint-solve",
    title: "先思后解",
    description: "先用提示，再独立答对这道题",
    shape: "round",
    tone: "#a16207",
    iconPaths: [
      "M12 4a6 6 0 0 0-3.6 10.8c.6.5.9 1.2.9 1.9h5.4c0-.7.3-1.4.9-1.9A6 6 0 0 0 12 4z",
      "M9.8 19.2h4.4M10.6 21.4h2.8",
    ],
  },
  {
    id: "ball-catch",
    title: "接球高手",
    description: "接住页页抛出来的纸团（彩蛋）",
    shape: "stamp",
    tone: "#2f6f8f",
    iconPaths: [
      "M5.2 8.2l3.6-3 3.1 2.4 3.2-2.2 4 3.2-2.2 3.1 2 3.2-3 3.8-3.3-1.8-3.1 2.3-3.8-3 1.8-3.2-2.4-3.1z",
    ],
  },
];

export type PetStickerState = Record<string, string>;

/**
 * 解析本地存储中的书签记录；格式异常时按空记录处理。
 * 旧版书签 id 做兼容迁移：wrong-mastered → review-done；其余已下架书签忽略。
 */
export function readPetStickers(raw: string | null): PetStickerState {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const source = parsed as Record<string, unknown>;
    const state: PetStickerState = {};
    for (const def of PET_STICKERS) {
      const legacyValue = def.id === "review-done" ? source["wrong-mastered"] : undefined;
      const value = source[def.id] ?? legacyValue;
      if (typeof value === "string" && value) state[def.id] = value;
    }
    return state;
  } catch {
    return {};
  }
}

/** 发放一枚书签；已拥有时不重复发放。 */
export function earnPetSticker(
  state: PetStickerState,
  id: PetStickerId,
  now: Date = new Date(),
): { state: PetStickerState; earned: boolean; sticker: PetStickerDef | null } {
  const sticker = PET_STICKERS.find((item) => item.id === id) ?? null;
  if (!sticker || state[id]) return { state, earned: false, sticker: null };
  return {
    state: { ...state, [id]: now.toISOString() },
    earned: true,
    sticker,
  };
}

export interface PetStudyDayRecord {
  readonly dateKey: string;
  readonly streak: number;
}

/** 解析最近一次“完成真实学习任务”的日期记录。 */
export function readPetStudyDay(raw: string | null): PetStudyDayRecord | null {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as { dateKey?: unknown; streak?: unknown };
    if (typeof parsed.dateKey !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(parsed.dateKey)) {
      return null;
    }
    const streak = typeof parsed.streak === "number" && Number.isFinite(parsed.streak)
      ? Math.max(1, Math.floor(parsed.streak))
      : 1;
    return { dateKey: parsed.dateKey, streak };
  } catch {
    return null;
  }
}

/** 按北京时间自然日推进连续学习天数：同日不变、隔一天 +1、断档重置为 1。 */
export function advancePetStudyDay(
  previous: PetStudyDayRecord | null,
  now: Date = new Date(),
): { record: PetStudyDayRecord; streak: number; changed: boolean } {
  const today = beijingDateKey(now);
  if (previous && previous.dateKey === today) {
    return { record: previous, streak: previous.streak, changed: false };
  }
  let streak = 1;
  if (previous) {
    const previousDay = Date.parse(`${previous.dateKey}T00:00:00Z`);
    const currentDay = Date.parse(`${today}T00:00:00Z`);
    const diffDays = Math.round((currentDay - previousDay) / 86_400_000);
    if (diffDays === 1) streak = previous.streak + 1;
  }
  return { record: { dateKey: today, streak }, streak, changed: true };
}
