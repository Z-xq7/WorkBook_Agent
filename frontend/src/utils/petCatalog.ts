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
  | "first-correct"
  | "combo-3"
  | "all-correct"
  | "focus-25"
  | "wrong-mastered"
  | "ball-catch"
  | "mastery-up"
  | "night-owl"
  | "visit-3";

export interface PetStickerDef {
  readonly id: PetStickerId;
  readonly title: string;
  readonly description: string;
  /** 24×24 图标路径（描边绘制）。 */
  readonly iconPaths: readonly string[];
}

/** 书签收集册：每枚书签只在真实学习 / 互动事件达成后发放，不涉及积分与抽奖。 */
export const PET_STICKERS: readonly PetStickerDef[] = [
  {
    id: "first-correct",
    title: "初次答对",
    description: "在练习里第一次答对一题",
    iconPaths: ["M5 12.5l4.3 4.3L19 7.5"],
  },
  {
    id: "combo-3",
    title: "连对三题",
    description: "一次练习里连续答对 3 题",
    iconPaths: [
      "M12 3.2c2.4 3 4.8 5 4.8 8.8a4.8 4.8 0 0 1-9.6 0c0-1.7.7-3.1 1.9-4.4.1 1.4.9 2.2 1.7 2.2 0-2.4.3-4.5 1.2-6.6z",
    ],
  },
  {
    id: "all-correct",
    title: "全对通关",
    description: "提交一份练习并全部答对",
    iconPaths: [
      "M5 5.6c2.5-.7 4.9-.4 7 1 2.1-1.4 4.5-1.7 7-1v12.6c-2.5-.7-4.9-.4-7 1-2.1-1.4-4.5-1.7-7-1z",
      "M12 6.6v12.4",
    ],
  },
  {
    id: "focus-25",
    title: "专注二十五分钟",
    description: "完成一次 25 分钟专注计时",
    iconPaths: [
      "M12 4.2a7.8 7.8 0 1 1 0 15.6 7.8 7.8 0 0 1 0-15.6z",
      "M12 8.6a3.4 3.4 0 1 1 0 6.8 3.4 3.4 0 0 1 0-6.8z",
    ],
  },
  {
    id: "wrong-mastered",
    title: "错题出师",
    description: "把一道错题复习到已掌握",
    iconPaths: [
      "M8 4h8l-2.2 5.2",
      "M8 4l2.2 5.2",
      "M12 10.5a4.3 4.3 0 1 1 0 8.6 4.3 4.3 0 0 1 0-8.6z",
      "M10.4 14.8l1.2 1.2 2.2-2.4",
    ],
  },
  {
    id: "ball-catch",
    title: "接球高手",
    description: "接住页页抛出来的纸团",
    iconPaths: [
      "M5.2 8.2l3.6-3 3.1 2.4 3.2-2.2 4 3.2-2.2 3.1 2 3.2-3 3.8-3.3-1.8-3.1 2.3-3.8-3 1.8-3.2-2.4-3.1z",
    ],
  },
  {
    id: "mastery-up",
    title: "掌握升级",
    description: "考点掌握度跨过 40% 或 60% 阈值",
    iconPaths: ["M4 17l5-5 3.4 3.2L20 7", "M15.2 7H20v4.8"],
  },
  {
    id: "night-owl",
    title: "深夜陪伴",
    description: "凌晨 0–5 点仍在学习，页页陪你",
    iconPaths: ["M15.5 4.2a7.6 7.6 0 1 0 4.3 13.7A8 8 0 0 1 15.5 4.2z"],
  },
  {
    id: "visit-3",
    title: "连续三天",
    description: "连续 3 天打开练习册",
    iconPaths: [
      "M5 6.5h14v12.8H5z",
      "M5 10.3h14",
      "M8.6 4.6v3.2M15.4 4.6v3.2",
    ],
  },
];

export type PetStickerState = Record<string, string>;

/** 解析本地存储中的书签记录；格式异常时按空记录处理。 */
export function readPetStickers(raw: string | null): PetStickerState {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const state: PetStickerState = {};
    for (const def of PET_STICKERS) {
      const value = (parsed as Record<string, unknown>)[def.id];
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

export interface PetVisitRecord {
  readonly dateKey: string;
  readonly streak: number;
}

/** 解析最近一次访问记录（北京时间自然日）。 */
export function readPetVisit(raw: string | null): PetVisitRecord | null {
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

/** 按北京时间自然日推进连续陪伴天数：同日不变、隔一天 +1、断档重置为 1。 */
export function advancePetVisit(
  previous: PetVisitRecord | null,
  now: Date = new Date(),
): { record: PetVisitRecord; streak: number; changed: boolean } {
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
