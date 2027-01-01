import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import {
  PET_ACTIONS,
  PET_ACTION_META,
  PET_ANGRY_SPEECHES,
  PET_CLICK_SPEECHES,
  PET_DIZZY_SPEECHES,
  PET_DRAG_SPEECHES,
  PET_POMODORO_BREAK_MS,
  PET_POMODORO_FOCUS_MS,
  PET_PROP_META,
  PET_SHY_SPEECHES,
  PET_SPEECH_KIND_LABELS,
  PET_STICKERS,
  PET_STORAGE_REVIEW_REMINDER,
  PET_STORAGE_STICKERS,
  advancePetVisit,
  appendStickerNote,
  buildAnswerReaction,
  buildPetSpeechPool,
  buildReviewReaction,
  buildReviewReminderSpeech,
  buildSubmitReaction,
  clampPetPosition,
  computeBallPlacement,
  computeBubblePlacement,
  earnPetSticker,
  extractMasteryUps,
  formatPomodoroClock,
  isPetSuppressedAt,
  isSpeechHoldAction,
  needsFadeOut,
  pickFrom,
  pickPetSpeech,
  pomodoroPillText,
  readPetPomodoro,
  readPetStickers,
  readPetVisit,
  remainingPomodoroMs,
  seasonalPropFor,
  stickersForAnswer,
  stickersForReview,
  stickersForSubmit,
} from "./pagePagePet";

function beijingAt(hour: number, minute = 0): Date {
  const date = new Date("2026-12-31T00:00:00Z");
  date.setUTCHours(hour - 8, minute, 0, 0);
  return date;
}

describe("pagePagePet", () => {
  it("凌晨 0–5 点首条为夜猫子彩蛋，其余时段切换对应问候", () => {
    const late = buildPetSpeechPool(beijingAt(0, 30));
    expect(late[0].text).toContain("夜猫子");
    expect(late[0]).toMatchObject({
      text: "夜猫子，这么晚还不睡是有什么心事吗？",
      kind: "care",
      action: "encourage",
    });
    expect(buildPetSpeechPool(beijingAt(4, 59))[0].text).toContain("夜猫子");
    expect(buildPetSpeechPool(beijingAt(5))[0].text).not.toContain("夜猫子");

    const cases: Array<[number, string]> = [
      [5, "早上好"],
      [11, "中午"],
      [14, "下午"],
      [18, "晚上"],
      [23, "晚上"],
    ];
    for (const [hour, keyword] of cases) {
      const pool = buildPetSpeechPool(beijingAt(hour));
      expect(pool[0].text).toContain(keyword);
      expect(pool[0].kind).toBe("care");
      expect(pool[0].action).toBe("greet");
      expect(new Set(pool.map((entry) => entry.text)).size).toBe(pool.length);
    }
  });

  it("话语池始终包含学习小技巧、真实冷知识与页页日常", () => {
    for (const hour of [0, 8, 12, 15, 19, 23]) {
      const pool = buildPetSpeechPool(beijingAt(hour));
      expect(pool.some((entry) => entry.kind === "tip" && entry.action === "think")).toBe(true);
      expect(pool.some((entry) => entry.kind === "fact" && entry.action === "celebrate")).toBe(true);
      expect(pool.some((entry) => entry.kind === "chat")).toBe(true);
      expect(pool.some((entry) => entry.action === "play")).toBe(true);
      expect(pool.some((entry) => entry.action === "lonely")).toBe(true);
      for (const entry of pool) {
        expect(entry.text.trim().length).toBeGreaterThan(0);
        expect(PET_SPEECH_KIND_LABELS[entry.kind]).toBeTruthy();
      }
    }
    const latePool = buildPetSpeechPool(beijingAt(23, 30));
    expect(latePool.some((entry) => entry.action === "sleep")).toBe(true);
    const morningPool = buildPetSpeechPool(beijingAt(8));
    expect(morningPool.some((entry) => entry.action === "sleep")).toBe(false);
  });

  it("随机抽取会避开刚刚说过的文案，并保持边界安全", () => {
    const pool = buildPetSpeechPool(beijingAt(9));
    const first = pickPetSpeech(pool, null, () => 0);
    expect(first).toBe(pool[0]);
    for (const value of [0, 0.25, 0.5, 0.75, 0.999]) {
      const picked = pickPetSpeech(pool, pool[0].text, () => value);
      expect(picked).toBeDefined();
      expect(picked?.text).not.toBe(pool[0].text);
    }
    expect(pickPetSpeech([], null)).toBeUndefined();
    expect(pickPetSpeech([pool[0]], pool[0].text, () => 0.4)?.text).toBe(pool[0].text);
    expect(pickFrom(["a", "b"], () => 1)).toBe("b");
    expect(pickFrom(["a", "b"], () => -1)).toBe("a");
    expect(pickFrom([])).toBeUndefined();
  });

  it("生气、摸摸头、害羞、拖动与眩晕回应均带明确动作", () => {
    expect(PET_ANGRY_SPEECHES.length).toBeGreaterThanOrEqual(2);
    for (const entry of PET_ANGRY_SPEECHES) {
      expect(entry.kind).toBe("chat");
      expect(entry.action).toBe("angry");
    }
    expect(PET_CLICK_SPEECHES.some((entry) => entry.action === "celebrate")).toBe(true);
    expect(PET_DRAG_SPEECHES.every((entry) => entry.action === "greet")).toBe(true);
    expect(PET_SHY_SPEECHES.every((entry) => entry.action === "shy")).toBe(true);
    expect(PET_DIZZY_SPEECHES.every((entry) => entry.action === "dizzy")).toBe(true);
  });

  it("22 组动作均有 20–30fps 精灵表元数据，并标注结束姿态", () => {
    expect(PET_ACTIONS).toHaveLength(22);
    expect(Object.keys(PET_ACTION_META).sort()).toEqual([...PET_ACTIONS].sort());
    const totalFrames = PET_ACTIONS.reduce((sum, action) => sum + PET_ACTION_META[action].frames, 0);
    expect(totalFrames).toBe(715);
    for (const action of PET_ACTIONS) {
      const meta = PET_ACTION_META[action];
      expect(meta.src).toBe(`/assistant/pet/${action}.webp`);
      expect(meta.frames).toBeGreaterThanOrEqual(24);
      expect(meta.frames).toBeLessThanOrEqual(40);
      expect([33, 40, 45, 50]).toContain(meta.frameMs);
      expect(meta.durationMs).toBe(meta.frames * meta.frameMs);
      expect(meta.label.trim().length).toBeGreaterThan(0);
    }
    expect(PET_ACTION_META.idle).toMatchObject({ frames: 40, frameMs: 40, loop: true, endsAt: "seamless_loop" });
    expect(PET_ACTION_META.greet).toMatchObject({ frames: 30, frameMs: 33, loop: false, endsAt: "idle" });
    expect(PET_ACTION_META.celebrate.endsAt).toBe("idle");
    expect(PET_ACTION_META.nod.endsAt).toBe("start_pose");
    expect(PET_ACTION_META.comfort.endsAt).toBe("start_pose");
    expect(PET_ACTION_META.stretch.endsAt).toBe("start_pose");
    expect(PET_ACTION_META.dizzy.endsAt).toBe("custom_pose");
    expect(PET_ACTION_META.gift.endsAt).toBe("custom_pose");
    expect(PET_ACTION_META.focus).toMatchObject({ frames: 40, frameMs: 50, loop: true });
    expect(PET_ACTION_META.drag.loop).toBe(true);
  });

  it("末帧不回 idle 的单次动作需要淡出，循环与回到 idle 的动作不需要", () => {
    for (const action of ["nod", "comfort", "combo", "stretch", "sip", "shy", "dizzy", "gift"] as const) {
      expect(needsFadeOut(action), action).toBe(true);
    }
    for (const action of ["idle", "read", "focus", "drag", "greet", "celebrate", "play", "angry"] as const) {
      expect(needsFadeOut(action), action).toBe(false);
    }
  });

  it("气泡期间保持的动作集合覆盖思考、鼓励、陪伴、无聊、生气、睡觉、阅读与指路", () => {
    for (const action of ["think", "encourage", "sleep", "bored", "lonely", "angry", "read", "point"] as const) {
      expect(isSpeechHoldAction(action)).toBe(true);
    }
    for (const action of ["idle", "greet", "celebrate", "play", "drag", "nod", "comfort", "combo"] as const) {
      expect(isSpeechHoldAction(action)).toBe(false);
    }
  });

  it("学习反馈动作与文案覆盖对错、连对、交卷与复习", () => {
    expect(PET_SPEECH_KIND_LABELS.reaction).toBe("学习反馈");
    expect(buildAnswerReaction(true, 1)).toMatchObject({ kind: "reaction", action: "nod" });
    expect(buildAnswerReaction(true, 3).action).toBe("combo");
    expect(buildAnswerReaction(true, 3).text).toContain("连对 3 题");
    expect(buildAnswerReaction(false, 0)).toMatchObject({ kind: "reaction", action: "comfort" });
    expect(buildSubmitReaction(5, 5, [])).toMatchObject({ action: "celebrate" });
    expect(buildSubmitReaction(5, 5, []).text).toContain("全对");
    expect(buildSubmitReaction(4, 5, []).action).toBe("nod");
    expect(buildSubmitReaction(1, 5, []).action).toBe("comfort");
    expect(buildSubmitReaction(1, 5, [{ name: "循环", before: 0.52, after: 0.63 }]).text).toContain(
      "「循环」掌握度从 52% 升到 63%",
    );
    expect(buildReviewReaction(true, true, [])).toMatchObject({ action: "celebrate" });
    expect(buildReviewReaction(true, false, [])).toMatchObject({ action: "nod" });
    expect(buildReviewReaction(false, false, [])).toMatchObject({ action: "comfort" });
    expect(buildReviewReaction(true, false, [{ name: "循环", before: 0.38, after: 0.42 }]).action).toBe("gift");
    const reminder = buildReviewReminderSpeech(3);
    expect(reminder).toMatchObject({ action: "point", cta: { to: "/wrong?tab=today" } });
    expect(reminder.text).toContain("3 道错题");
  });

  it("掌握度升级只统计跨过 40% / 60% 阈值的真实变化", () => {
    expect(extractMasteryUps([])).toEqual([]);
    expect(extractMasteryUps(undefined)).toEqual([]);
    expect(
      extractMasteryUps([
        { knowledge_point_id: "kp-1", knowledge_point_name: "循环", before_value: 0.3, after_value: 0.39 },
        { knowledge_point_id: "kp-2", knowledge_point_name: "分支", before_value: 0.62, after_value: 0.66 },
      ]),
    ).toEqual([]);
    const ups = extractMasteryUps([
      { knowledge_point_id: "kp-1", knowledge_point_name: "循环", before_value: 0.52, after_value: 0.64 },
      { knowledge_point_id: "kp-1", knowledge_point_name: "循环", before_value: 0.36, after_value: 0.42 },
      { knowledge_point_id: "kp-2", knowledge_point_name: "分支", before_value: 0.38, after_value: 0.45 },
    ]);
    expect(ups).toEqual([
      { name: "循环", before: 0.52, after: 0.64 },
      { name: "分支", before: 0.38, after: 0.45 },
    ]);
  });

  it("书签只在第一次达成时发放，并把新书签拼到反馈文案后", () => {
    expect(PET_STICKERS).toHaveLength(9);
    expect(PET_STICKERS.map((item) => item.id)).toEqual([
      "first-correct",
      "combo-3",
      "all-correct",
      "focus-25",
      "wrong-mastered",
      "ball-catch",
      "mastery-up",
      "night-owl",
      "visit-3",
    ]);
    for (const sticker of PET_STICKERS) {
      expect(sticker.title.length).toBeGreaterThan(0);
      expect(sticker.description.length).toBeGreaterThan(0);
      expect(sticker.iconPaths.length).toBeGreaterThan(0);
    }
    const now = new Date("2027-01-01T04:00:00Z");
    const first = earnPetSticker({}, "combo-3", now);
    expect(first.earned).toBe(true);
    expect(first.sticker?.title).toBe("连对三题");
    expect(first.state["combo-3"]).toBe(now.toISOString());
    const again = earnPetSticker(first.state, "combo-3", now);
    expect(again.earned).toBe(false);
    expect(again.state).toBe(first.state);
    expect(earnPetSticker({}, "not-exist" as never).earned).toBe(false);
    expect(readPetStickers("{bad")).toEqual({});
    expect(readPetStickers(JSON.stringify({ "combo-3": "2027-01-01", bogus: "x" }))).toEqual({
      "combo-3": "2027-01-01",
    });
    expect(appendStickerNote("答对了", [])).toBe("答对了");
    expect(appendStickerNote("答对了", ["连对三题"])).toBe("答对了 新书签：「连对三题」。");
    expect(stickersForAnswer(false, 0)).toEqual([]);
    expect(stickersForAnswer(true, 1)).toEqual(["first-correct"]);
    expect(stickersForAnswer(true, 3)).toEqual(["first-correct", "combo-3"]);
    expect(stickersForSubmit(3, 3, [])).toEqual(["first-correct", "all-correct"]);
    expect(stickersForSubmit(0, 3, [{ name: "循环", before: 0.5, after: 0.61 }])).toEqual(["mastery-up"]);
    expect(stickersForReview(true, true, [])).toEqual(["first-correct", "wrong-mastered"]);
  });

  it("连续陪伴天数按北京时间自然日推进，断档后重置", () => {
    const day1 = new Date("2027-01-01T10:00:00+08:00");
    const day1Later = new Date("2027-01-01T23:00:00+08:00");
    const day2 = new Date("2027-01-02T00:30:00+08:00");
    const day4 = new Date("2027-01-04T09:00:00+08:00");
    const first = advancePetVisit(null, day1);
    expect(first).toMatchObject({ streak: 1, changed: true, record: { dateKey: "2027-01-01", streak: 1 } });
    expect(advancePetVisit(first.record, day1Later)).toMatchObject({ streak: 1, changed: false });
    const second = advancePetVisit(first.record, day2);
    expect(second).toMatchObject({ streak: 2, changed: true, record: { dateKey: "2027-01-02", streak: 2 } });
    expect(advancePetVisit(second.record, day4)).toMatchObject({ streak: 1, record: { dateKey: "2027-01-04", streak: 1 } });
    expect(readPetVisit("not-json")).toBeNull();
    expect(readPetVisit(JSON.stringify({ dateKey: "2027-01-02", streak: 3 }))).toEqual({
      dateKey: "2027-01-02",
      streak: 3,
    });
  });

  it("道具元数据与季节挂件按北京时间切换，夏季留空", () => {
    expect(Object.keys(PET_PROP_META).sort()).toEqual([
      "blank_sign",
      "desk_lamp",
      "earplugs",
      "lantern",
      "maple",
      "sakura",
      "snowflake",
    ]);
    for (const prop of Object.values(PET_PROP_META)) {
      expect(prop.src).toBe(`/assistant/props/${prop.id}.webp`);
      expect(prop.size[0]).toBe(prop.size[1]);
      expect(prop.anchor.x).toBeGreaterThan(0);
      expect(prop.anchor.y).toBeGreaterThan(0);
    }
    expect(seasonalPropFor(new Date("2027-01-01T12:00:00+08:00"))).toBe("lantern");
    expect(seasonalPropFor(new Date("2027-01-05T12:00:00+08:00"))).toBe("snowflake");
    expect(seasonalPropFor(new Date("2027-02-20T12:00:00+08:00"))).toBe("snowflake");
    expect(seasonalPropFor(new Date("2027-04-10T12:00:00+08:00"))).toBe("sakura");
    expect(seasonalPropFor(new Date("2027-07-15T12:00:00+08:00"))).toBeNull();
    expect(seasonalPropFor(new Date("2027-10-01T12:00:00+08:00"))).toBe("maple");
    expect(seasonalPropFor(new Date("2027-12-31T23:30:00+08:00"))).toBe("snowflake");
    // 北京时间 2027-01-01 00:30（UTC 仍为 2026-12-31）按北京日期算元旦灯笼。
    expect(seasonalPropFor(new Date("2026-12-31T16:30:00Z"))).toBe("lantern");
  });

  it("番茄钟状态解析、剩余时间与格式化安全", () => {
    expect(PET_POMODORO_FOCUS_MS).toBe(25 * 60 * 1000);
    expect(PET_POMODORO_BREAK_MS).toBe(5 * 60 * 1000);
    expect(readPetPomodoro(null)).toBeNull();
    expect(readPetPomodoro("{bad")).toBeNull();
    expect(readPetPomodoro(JSON.stringify({ phase: "nap", endsAt: 1 }))).toBeNull();
    expect(readPetPomodoro(JSON.stringify({ phase: "focus", endsAt: "soon" }))).toBeNull();
    const state = { phase: "focus" as const, endsAt: 1_000_000 + 25 * 60 * 1000 };
    expect(readPetPomodoro(JSON.stringify(state))).toEqual(state);
    expect(remainingPomodoroMs(state, 1_000_000)).toBe(25 * 60 * 1000);
    expect(remainingPomodoroMs(state, 2_000_000)).toBe(500_000);
    expect(remainingPomodoroMs(state, 2_500_000)).toBe(0);
    expect(remainingPomodoroMs(state, 9_000_000)).toBe(0);
    expect(formatPomodoroClock(0)).toBe("00:00");
    expect(formatPomodoroClock(61_000)).toBe("01:01");
    expect(formatPomodoroClock(25 * 60 * 1000)).toBe("25:00");
    expect(pomodoroPillText(state, 1_000_000)).toBe("专注 25:00");
    expect(pomodoroPillText({ phase: "break", endsAt: 1_000_000 + 4 * 60 * 1000 }, 1_000_000)).toBe("休息 04:00");
  });

  it("纸团落点限制在视口内，且不会挡住桌宠中心", () => {
    const viewport = { viewportWidth: 1366, viewportHeight: 900 };
    const right = computeBallPlacement({ x: 1184, y: 684, side: 1, reach: 60, lift: 10, ...viewport });
    expect(right.left).toBeGreaterThan(120);
    expect(right.left + 1184 + 22).toBeLessThanOrEqual(1366 - 8 + 0.1);
    expect(right.top).toBeGreaterThan(0);
    const left = computeBallPlacement({ x: 40, y: 684, side: -1, reach: 80, lift: 0, ...viewport });
    expect(left.left + 40).toBeGreaterThanOrEqual(8);
    const topEdge = computeBallPlacement({ x: 600, y: 12, side: 1, reach: 44, lift: 0, ...viewport });
    expect(topEdge.top + 12).toBeGreaterThanOrEqual(8);
  });
});


describe("pagePagePet placement helpers", () => {
  it("窄屏与学习助手单栏布局不渲染桌宠", () => {
    expect(isPetSuppressedAt(375, "/")).toBe(true);
    expect(isPetSuppressedAt(760, "/assistant")).toBe(true);
    expect(isPetSuppressedAt(761, "/")).toBe(false);
    expect(isPetSuppressedAt(900, "/assistant")).toBe(true);
    expect(isPetSuppressedAt(1024, "/assistant")).toBe(true);
    expect(isPetSuppressedAt(1025, "/assistant")).toBe(false);
    expect(isPetSuppressedAt(1366, "/mastery")).toBe(false);
  });

  it("视口约束保证桌宠始终留在边距内", () => {
    expect(clampPetPosition(-100, 2000, { width: 1366, height: 900 })).toEqual({
      x: 12,
      y: 698,
    });
    expect(clampPetPosition(500, 400, { width: 1366, height: 900 })).toEqual({
      x: 500,
      y: 400,
    });
    expect(clampPetPosition(5000, 5000, { width: 300, height: 240 })).toEqual({
      x: 136,
      y: 38,
    });
  });

  it("气泡按剩余空间决定上方或下方、左对齐或右对齐", () => {
    expect(
      computeBubblePlacement({
        x: 12,
        y: 12,
        text: "早上好",
        viewportWidth: 1366,
        viewportHeight: 900,
      }),
    ).toEqual({ below: true, alignLeft: true });
    expect(
      computeBubblePlacement({
        x: 1184,
        y: 684,
        text: "早上好",
        viewportWidth: 1366,
        viewportHeight: 900,
      }),
    ).toEqual({ below: false, alignLeft: false });
    // 顶部但下方空间不足时改为上方，避免小高度窗口被裁切。
    expect(
      computeBubblePlacement({
        x: 400,
        y: 200,
        text: "这是一条比较长的提示文案，用来估算多行气泡的高度和翻转位置。",
        viewportWidth: 1366,
        viewportHeight: 360,
      }).below,
    ).toBe(false);
  });
});


function webpCanvasSize(path: string): { width: number; height: number } {
  const buffer = readFileSync(path);
  if (buffer.toString("ascii", 0, 4) !== "RIFF" || buffer.toString("ascii", 8, 12) !== "WEBP" || buffer.toString("ascii", 12, 16) !== "VP8X") {
    throw new Error(`不是 VP8X WebP：${path}`);
  }
  const width = 1 + (buffer[24]! | (buffer[25]! << 8) | (buffer[26]! << 16));
  const height = 1 + (buffer[27]! | (buffer[28]! << 8) | (buffer[29]! << 16));
  return { width, height };
}

describe("pagePagePet sprite assets", () => {
  it("精灵表实际宽度与帧数元数据一致（340×425/帧）", () => {
    for (const action of PET_ACTIONS) {
      const file = resolve(
        process.cwd(),
        `public/assistant/pet/${action}.webp`,
      );
      const size = webpCanvasSize(file);
      expect(size.width, `${action} 精灵表宽度`).toBe(PET_ACTION_META[action].frames * 340);
      expect(size.height, `${action} 精灵表高度`).toBe(425);
    }
  });

  it("7 件道具素材存在且尺寸与元数据一致", () => {
    for (const prop of Object.values(PET_PROP_META)) {
      const file = resolve(process.cwd(), `public/assistant/props/${prop.id}.webp`);
      const size = webpCanvasSize(file);
      expect([size.width, size.height], `${prop.id} 道具尺寸`).toEqual([...prop.size]);
    }
  });
});
