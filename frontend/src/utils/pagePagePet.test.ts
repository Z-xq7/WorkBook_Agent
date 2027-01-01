import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { beforeEach, describe, expect, it } from "vitest";

import {
  DEFAULT_PET_SETTINGS,
  PET_ACTIONS,
  PET_ACTION_META,
  PET_BOOKMARK_SHAPES,
  PET_CADENCE,
  PET_CLICK_SPEECHES,
  PET_DIZZY_SPEECHES,
  PET_DRAG_SPEECHES,
  PET_DOCK_CHROME_HEIGHT,
  PET_DOCKED_BUBBLE_WIDTH,
  PET_LEGACY_ENABLED_KEY,
  PET_LEGACY_SEASONAL_KEY,
  PET_LEGACY_STORAGE_KEYS,
  PET_POMODORO_BREAK_MS,
  PET_POMODORO_DEFAULT_MINUTES,
  PET_POMODORO_PRESETS,
  PET_PROP_META,
  PET_SCOPE_LABELS,
  PET_SHY_SPEECHES,
  PET_SPEECH_KIND_LABELS,
  PET_STICKERS,
  PET_TEMPERAMENT_LABELS,
  PET_WIDTH,
  advancePetStudyDay,
  appendStickerNote,
  buildAnswerReaction,
  buildPetSpeechPool,
  buildReviewReaction,
  buildReviewReminderSpeech,
  buildSubmitReaction,
  clampPetPosition,
  computeBallPlacement,
  computeBubblePlacement,
  computeSidebarDock,
  earnPetSticker,
  extractMasteryUps,
  formatPomodoroClock,
  isPetSuppressedAt,
  isPetSuppressedByScope,
  isSpeechHoldAction,
  migrateLegacyPetStorage,
  needsFadeOut,
  normalizePetSettings,
  pausePomodoro,
  petStorageKey,
  pickFrom,
  pickPetSpeech,
  pomodoroPillText,
  readPetPomodoro,
  readPetSettings,
  readPetStorage,
  readPetStickers,
  readPetStudyDay,
  remainingPomodoroMs,
  resumePomodoro,
  seasonalPropFor,
  startBreakPomodoro,
  startFocusPomodoro,
  stickersForAnswer,
  stickersForReview,
  stickersForSubmit,
  writePetSettings,
  writePetStorage,
} from "./pagePagePet";

function beijingAt(hour: number, minute = 0): Date {
  const date = new Date("2026-12-31T00:00:00Z");
  date.setUTCHours(hour - 8, minute, 0, 0);
  return date;
}

describe("pagePagePet 动作与播放节奏", () => {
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
    }
    expect(PET_ACTION_META.idle).toMatchObject({ frames: 40, frameMs: 40, loop: true, endsAt: "seamless_loop" });
    expect(PET_ACTION_META.nod).toMatchObject({ loop: false, endsAt: "start_pose" });
    expect(PET_ACTION_META.gift).toMatchObject({ endsAt: "custom_pose" });
  });

  it("末帧不回 idle 的单次动作需要淡出，循环与回到 idle 的动作不需要", () => {
    for (const action of ["nod", "comfort", "combo", "stretch", "sip", "shy", "dizzy", "gift"] as const) {
      expect(needsFadeOut(action), action).toBe(true);
    }
    for (const action of ["idle", "read", "focus", "drag", "greet", "celebrate", "play"] as const) {
      expect(needsFadeOut(action), action).toBe(false);
    }
  });

  it("三档主动程度符合评审标准：标准档 30–40 秒、气泡 5 秒、环境动作 15–20 秒", () => {
    expect(PET_CADENCE.standard).toMatchObject({
      speechGapMinMs: 30_000,
      speechGapMaxMs: 40_000,
      bubbleVisibleMs: 5_000,
      ambientMinMs: 15_000,
      ambientMaxMs: 20_000,
    });
    expect(PET_CADENCE.quiet.speechGapMinMs).toBeNull();
    expect(PET_CADENCE.quiet.speechGapMaxMs).toBeNull();
    expect(PET_CADENCE.quiet.ambientMinMs).toBeGreaterThan(PET_CADENCE.standard.ambientMinMs);
    expect(PET_CADENCE.lively.speechGapMinMs ?? Infinity).toBeLessThan(
      PET_CADENCE.standard.speechGapMinMs ?? Infinity,
    );
    expect(PET_CADENCE.lively.ambientMaxMs).toBeLessThan(PET_CADENCE.standard.ambientMaxMs);
    for (const temperament of ["quiet", "standard", "lively"] as const) {
      expect(PET_CADENCE[temperament].exerciseAmbientMinMs).toBeGreaterThanOrEqual(
        PET_CADENCE[temperament].ambientMinMs,
      );
    }
    expect(PET_TEMPERAMENT_LABELS).toEqual({ quiet: "安静", standard: "标准", lively: "活泼" });
    expect(PET_SCOPE_LABELS).toEqual({ all: "全站跟随", home: "仅首页显示" });
  });

  it("气泡期间保持的动作集合覆盖思考、鼓励、陪伴、无聊、生气、睡觉、阅读与指路", () => {
    for (const action of ["think", "encourage", "sleep", "bored", "lonely", "angry", "read", "point"] as const) {
      expect(isSpeechHoldAction(action)).toBe(true);
    }
    for (const action of ["idle", "greet", "celebrate", "play", "drag", "nod", "comfort", "combo"] as const) {
      expect(isSpeechHoldAction(action)).toBe(false);
    }
  });
});

describe("pagePagePet 话语池", () => {
  it("凌晨 0–5 点首条为夜猫子彩蛋，其余时段切换对应问候", () => {
    const late = buildPetSpeechPool(beijingAt(0, 30));
    expect(late[0].text).toContain("夜猫子");
    expect(late[0]).toMatchObject({ kind: "care", action: "encourage" });
    expect(buildPetSpeechPool(beijingAt(4, 59))[0].text).toContain("夜猫子");
    expect(buildPetSpeechPool(beijingAt(5))[0].text).not.toContain("夜猫子");
    for (const [hour, keyword] of [[5, "早上好"], [11, "中午"], [14, "下午"], [18, "晚上"], [23, "晚上"]] as const) {
      const pool = buildPetSpeechPool(beijingAt(hour));
      expect(pool[0].text).toContain(keyword);
      expect(new Set(pool.map((entry) => entry.text)).size).toBe(pool.length);
    }
  });

  it("话语池始终包含学习小技巧、真实冷知识与页页日常，并全部带合法类型", () => {
    for (const hour of [0, 8, 12, 15, 19, 23]) {
      const pool = buildPetSpeechPool(beijingAt(hour));
      expect(pool.some((entry) => entry.kind === "tip" && entry.action === "think")).toBe(true);
      expect(pool.some((entry) => entry.kind === "fact" && entry.action === "celebrate")).toBe(true);
      expect(pool.some((entry) => entry.kind === "chat")).toBe(true);
      for (const entry of pool) {
        expect(entry.text.trim().length).toBeGreaterThan(0);
        expect(PET_SPEECH_KIND_LABELS[entry.kind]).toBeTruthy();
      }
    }
    expect(buildPetSpeechPool(beijingAt(23, 30)).some((entry) => entry.action === "sleep")).toBe(true);
    expect(buildPetSpeechPool(beijingAt(8)).some((entry) => entry.action === "sleep")).toBe(false);
  });

  it("随机抽取会避开刚刚说过的文案，并保持边界安全", () => {
    const pool = buildPetSpeechPool(beijingAt(9));
    expect(pickPetSpeech(pool, null, () => 0)).toBe(pool[0]);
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

  it("摸摸头、害羞、拖动与眩晕回应均带明确动作", () => {
    expect(PET_CLICK_SPEECHES.some((entry) => entry.action === "celebrate")).toBe(true);
    expect(PET_DRAG_SPEECHES.every((entry) => entry.action === "greet")).toBe(true);
    expect(PET_SHY_SPEECHES.every((entry) => entry.action === "shy")).toBe(true);
    expect(PET_DIZZY_SPEECHES.every((entry) => entry.action === "dizzy")).toBe(true);
  });
});

describe("pagePagePet 学习反馈与书签规则", () => {
  it("学习反馈动作与文案覆盖对错、连对、交卷与复习", () => {
    expect(PET_SPEECH_KIND_LABELS.reaction).toBe("学习反馈");
    expect(buildAnswerReaction(true, 1)).toMatchObject({ kind: "reaction", action: "nod" });
    expect(buildAnswerReaction(true, 3).action).toBe("combo");
    expect(buildAnswerReaction(true, 3).text).toContain("连对 3 题");
    expect(buildAnswerReaction(false, 0)).toMatchObject({ kind: "reaction", action: "comfort" });
    expect(buildSubmitReaction(5, 5, [])).toMatchObject({ action: "celebrate" });
    expect(buildSubmitReaction(4, 5, []).action).toBe("nod");
    expect(buildSubmitReaction(1, 5, []).action).toBe("comfort");
    expect(buildSubmitReaction(1, 5, [{ name: "循环", before: 0.52, after: 0.63 }])).toMatchObject({
      action: "gift",
      text: expect.stringContaining("「循环」掌握度从 52% 升到 63%"),
    });
    expect(buildReviewReaction(true, true, [])).toMatchObject({ action: "celebrate" });
    expect(buildReviewReaction(true, false, [])).toMatchObject({ action: "nod" });
    expect(buildReviewReaction(false, false, [])).toMatchObject({ action: "comfort" });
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
    expect(
      extractMasteryUps([
        { knowledge_point_id: "kp-1", knowledge_point_name: "循环", before_value: 0.52, after_value: 0.64 },
        { knowledge_point_id: "kp-1", knowledge_point_name: "循环", before_value: 0.36, after_value: 0.42 },
        { knowledge_point_id: "kp-2", knowledge_point_name: "分支", before_value: 0.38, after_value: 0.45 },
      ]),
    ).toEqual([
      { name: "循环", before: 0.52, after: 0.64 },
      { name: "分支", before: 0.38, after: 0.45 },
    ]);
  });

  it("九枚书签造型与颜色各不相同，覆盖真实学习行为与一枚彩蛋", () => {
    expect(PET_STICKERS).toHaveLength(9);
    expect(PET_STICKERS.map((item) => item.id)).toEqual([
      "combo-3",
      "all-correct",
      "focus-25",
      "review-done",
      "mastery-up",
      "daily-goal",
      "study-streak-3",
      "hint-solve",
      "ball-catch",
    ]);
    expect(new Set(PET_STICKERS.map((item) => item.shape)).size).toBe(PET_STICKERS.length);
    expect(new Set(PET_STICKERS.map((item) => item.tone)).size).toBe(PET_STICKERS.length);
    for (const sticker of PET_STICKERS) {
      expect(PET_BOOKMARK_SHAPES[sticker.shape]).toBeTruthy();
      expect(sticker.iconPaths.length).toBeGreaterThan(0);
      expect(sticker.title.length).toBeGreaterThan(0);
      expect(sticker.description.length).toBeGreaterThan(0);
    }
    expect(PET_STICKERS.some((item) => item.id === "ball-catch")).toBe(true);
  });

  it("书签只在第一次达成时发放，并把新书签拼到反馈文案后；旧 id 自动迁移", () => {
    const now = new Date("2027-01-01T04:00:00Z");
    const first = earnPetSticker({}, "combo-3", now);
    expect(first.earned).toBe(true);
    expect(first.sticker?.title).toBe("连对三题");
    expect(first.state["combo-3"]).toBe(now.toISOString());
    expect(earnPetSticker(first.state, "combo-3", now).earned).toBe(false);
    expect(earnPetSticker({}, "not-exist" as never).earned).toBe(false);
    expect(readPetStickers("{bad")).toEqual({});
    expect(
      readPetStickers(
        JSON.stringify({
          "wrong-mastered": "2027-01-01",
          "night-owl": "2027-01-01",
          "visit-3": "2027-01-01",
          "first-correct": "2027-01-01",
          "combo-3": "2027-01-02",
        }),
      ),
    ).toEqual({ "review-done": "2027-01-01", "combo-3": "2027-01-02" });
    expect(appendStickerNote("答对了", [])).toBe("答对了");
    expect(appendStickerNote("答对了", ["连对三题"])).toBe("答对了 新书签：「连对三题」。");
    expect(stickersForAnswer(false, 0)).toEqual([]);
    expect(stickersForAnswer(true, 1)).toEqual([]);
    expect(stickersForAnswer(true, 3)).toEqual(["combo-3"]);
    expect(stickersForSubmit(3, 3, [])).toEqual(["all-correct"]);
    expect(stickersForSubmit(0, 3, [{ name: "循环", before: 0.5, after: 0.61 }])).toEqual(["mastery-up"]);
    expect(stickersForReview(true, true, [])).toEqual(["review-done"]);
    expect(stickersForReview(false, false, [{ name: "循环", before: 0.5, after: 0.61 }])).toEqual([
      "review-done",
      "mastery-up",
    ]);
  });

  it("连续学习天数按北京时间自然日推进，断档后重置", () => {
    const day1 = new Date("2027-01-01T10:00:00+08:00");
    const day1Later = new Date("2027-01-01T23:00:00+08:00");
    const day2 = new Date("2027-01-02T00:30:00+08:00");
    const day4 = new Date("2027-01-04T09:00:00+08:00");
    const first = advancePetStudyDay(null, day1);
    expect(first).toMatchObject({ streak: 1, changed: true, record: { dateKey: "2027-01-01", streak: 1 } });
    expect(advancePetStudyDay(first.record, day1Later)).toMatchObject({ streak: 1, changed: false });
    const second = advancePetStudyDay(first.record, day2);
    expect(second).toMatchObject({ streak: 2, changed: true });
    expect(advancePetStudyDay(second.record, day4)).toMatchObject({ streak: 1, record: { dateKey: "2027-01-04", streak: 1 } });
    expect(readPetStudyDay("not-json")).toBeNull();
    expect(readPetStudyDay(JSON.stringify({ dateKey: "2027-01-02", streak: 3 }))).toEqual({
      dateKey: "2027-01-02",
      streak: 3,
    });
  });
});

describe("pagePagePet 道具、季节与番茄钟", () => {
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
    expect(seasonalPropFor(new Date("2027-01-01T12:00:00+08:00"))).toBe("lantern");
    expect(seasonalPropFor(new Date("2027-01-05T12:00:00+08:00"))).toBe("snowflake");
    expect(seasonalPropFor(new Date("2027-02-20T12:00:00+08:00"))).toBe("snowflake");
    expect(seasonalPropFor(new Date("2027-04-10T12:00:00+08:00"))).toBe("sakura");
    expect(seasonalPropFor(new Date("2027-07-15T12:00:00+08:00"))).toBeNull();
    expect(seasonalPropFor(new Date("2027-10-01T12:00:00+08:00"))).toBe("maple");
    expect(seasonalPropFor(new Date("2026-12-31T16:30:00Z"))).toBe("lantern");
  });

  it("番茄钟支持 15/25/45 预设、暂停继续与旧数据迁移", () => {
    expect(PET_POMODORO_PRESETS).toEqual([15, 25, 45]);
    expect(PET_POMODORO_DEFAULT_MINUTES).toBe(25);
    expect(PET_POMODORO_BREAK_MS).toBe(5 * 60 * 1000);
    const focus = startFocusPomodoro(15, 1_000_000, 7);
    expect(focus).toMatchObject({
      phase: "focus",
      focusMinutes: 15,
      paused: false,
      endsAt: 1_000_000 + 15 * 60_000,
      startAnswered: 7,
    });
    expect(remainingPomodoroMs(focus, 1_000_000)).toBe(900_000);
    expect(pomodoroPillText(focus, 1_000_000)).toBe("专注 15:00");

    const paused = pausePomodoro(focus, 1_100_000);
    expect(paused).toMatchObject({ paused: true, endsAt: null, remainingMs: 800_000 });
    expect(pausePomodoro(paused, 2_000_000)).toBe(paused);
    expect(remainingPomodoroMs(paused, 9_000_000)).toBe(800_000);
    expect(pomodoroPillText(paused, 9_000_000)).toBe("专注 13:20");
    const resumed = resumePomodoro(paused, 5_000_000);
    expect(resumed).toMatchObject({ paused: false, endsAt: 5_800_000 });
    expect(resumePomodoro(resumed, 6_000_000)).toBe(resumed);

    const rest = startBreakPomodoro(2_000_000, 45);
    expect(rest).toMatchObject({ phase: "break", focusMinutes: 45 });
    expect(remainingPomodoroMs(rest, 2_090_000)).toBe(210_000);

    expect(formatPomodoroClock(0)).toBe("00:00");
    expect(formatPomodoroClock(61_000)).toBe("01:01");
    expect(formatPomodoroClock(25 * 60 * 1000)).toBe("25:00");

    expect(readPetPomodoro(null)).toBeNull();
    expect(readPetPomodoro("{bad")).toBeNull();
    expect(readPetPomodoro(JSON.stringify({ phase: "nap", endsAt: 1 }))).toBeNull();
    expect(readPetPomodoro(JSON.stringify({ phase: "focus", endsAt: null, paused: false }))).toBeNull();
    expect(readPetPomodoro(JSON.stringify({ phase: "focus", paused: true, remainingMs: 0 }))).toBeNull();
    // 旧版 {phase, endsAt} 迁移为 25 分钟预设
    expect(readPetPomodoro(JSON.stringify({ phase: "focus", endsAt: 1_500_000 }))).toEqual({
      phase: "focus",
      focusMinutes: 25,
      paused: false,
      endsAt: 1_500_000,
      remainingMs: 0,
      startAnswered: null,
    });
    expect(readPetPomodoro(JSON.stringify(paused))).toEqual(paused);
  });
});

describe("pagePagePet 本地存储与用户隔离", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("存储键按用户 ID 隔离，未登录使用 local 作用域", () => {
    expect(petStorageKey("student-a", "stickers")).toBe(
      "workbook.pagePagePet.student-a.stickers",
    );
    expect(petStorageKey("", "stickers")).toBe("workbook.pagePagePet.local.stickers");
    expect(petStorageKey(null, "stickers")).toBe("workbook.pagePagePet.local.stickers");
    writePetStorage("student-a", "bookmarkWear", "combo-3");
    expect(readPetStorage("student-a", "bookmarkWear")).toBe("combo-3");
    expect(readPetStorage("student-b", "bookmarkWear")).toBeNull();
    expect(readPetStorage(null, "bookmarkWear")).toBeNull();
  });

  it("学习伙伴设置读写兼容非法数据，默认标准档", () => {
    expect(DEFAULT_PET_SETTINGS).toEqual({
      enabled: true,
      scope: "all",
      temperament: "standard",
      seasonal: true,
    });
    expect(normalizePetSettings(null)).toEqual(DEFAULT_PET_SETTINGS);
    expect(normalizePetSettings({ enabled: false, scope: "home", temperament: "lively", seasonal: false })).toEqual({
      enabled: false,
      scope: "home",
      temperament: "lively",
      seasonal: false,
    });
    expect(normalizePetSettings({ scope: "everywhere", temperament: "wild", enabled: "yes" })).toEqual({
      enabled: true,
      scope: "all",
      temperament: "standard",
      seasonal: true,
    });
    expect(readPetSettings("student-a")).toEqual(DEFAULT_PET_SETTINGS);
    writePetSettings("student-a", { ...DEFAULT_PET_SETTINGS, temperament: "quiet" });
    expect(readPetSettings("student-a").temperament).toBe("quiet");
    expect(readPetSettings("student-b").temperament).toBe("standard");
  });

  it("旧版全局键在首次绑定时迁移到当前用户，其他账号不会继承", () => {
    localStorage.setItem(PET_LEGACY_STORAGE_KEYS.stickers, JSON.stringify({ "combo-3": "2027-01-01" }));
    localStorage.setItem(PET_LEGACY_STORAGE_KEYS.position, JSON.stringify({ x: 10, y: 20 }));
    localStorage.setItem(PET_LEGACY_STORAGE_KEYS.chatPaused, "1");
    localStorage.setItem(PET_LEGACY_ENABLED_KEY, "0");
    localStorage.setItem(PET_LEGACY_SEASONAL_KEY, "0");
    localStorage.setItem("workbook.pagePagePet.visit", JSON.stringify({ dateKey: "2026-12-30", streak: 2 }));

    migrateLegacyPetStorage("student-a");
    expect(readPetStorage("student-a", "stickers")).toBe(JSON.stringify({ "combo-3": "2027-01-01" }));
    expect(readPetStorage("student-a", "position")).toBe(JSON.stringify({ x: 10, y: 20 }));
    expect(readPetSettings("student-a")).toEqual({
      enabled: false,
      scope: "all",
      temperament: "quiet",
      seasonal: false,
    });
    expect(localStorage.getItem(PET_LEGACY_STORAGE_KEYS.stickers)).toBeNull();
    expect(localStorage.getItem(PET_LEGACY_ENABLED_KEY)).toBeNull();
    expect(readPetStorage("student-a", "studyDays")).toBeNull();
    expect(localStorage.getItem("workbook.pagePagePet.visit")).toBeNull();

    migrateLegacyPetStorage("student-b");
    expect(readPetStorage("student-b", "stickers")).toBeNull();
    expect(readPetSettings("student-b")).toEqual(DEFAULT_PET_SETTINGS);

    // local 作用域不迁移旧全局键
    localStorage.setItem(PET_LEGACY_STORAGE_KEYS.position, JSON.stringify({ x: 1, y: 2 }));
    migrateLegacyPetStorage(null);
    expect(readPetStorage(null, "position")).toBeNull();
    expect(localStorage.getItem(PET_LEGACY_STORAGE_KEYS.position)).not.toBeNull();
  });
});

describe("pagePagePet 位置与气泡定位", () => {
  it("窄屏与学习助手单栏布局不渲染桌宠；仅首页模式在非首页隐藏", () => {
    expect(isPetSuppressedAt(375, "/")).toBe(true);
    expect(isPetSuppressedAt(760, "/assistant")).toBe(true);
    expect(isPetSuppressedAt(761, "/")).toBe(false);
    expect(isPetSuppressedAt(900, "/assistant")).toBe(true);
    expect(isPetSuppressedAt(1024, "/assistant")).toBe(true);
    expect(isPetSuppressedAt(1025, "/assistant")).toBe(false);
    expect(isPetSuppressedAt(1366, "/mastery")).toBe(false);
    expect(isPetSuppressedByScope("all", "/mastery")).toBe(false);
    expect(isPetSuppressedByScope("home", "/")).toBe(false);
    expect(isPetSuppressedByScope("home", "/mastery")).toBe(true);
  });

  it("侧栏空白区足够时吸附到导航与账号卡之间，不足时返回 null", () => {
    expect(
      computeSidebarDock({ sidebarLeft: 0, sidebarWidth: 232, navBottom: 567, accountTop: 834 }),
    ).toEqual({ x: 40, y: 636 });
    expect(
      computeSidebarDock({ sidebarLeft: 0, sidebarWidth: 232, navBottom: 567, accountTop: 702 }),
    ).toBeNull();
    expect(
      computeSidebarDock({ sidebarLeft: 0, sidebarWidth: 150, navBottom: 10, accountTop: 900 }),
    ).toBeNull();
    // 需要同时容纳角色与顶部挂牌/气泡区（PET_HEIGHT + PET_DOCK_CHROME_HEIGHT）
    expect(PET_DOCK_CHROME_HEIGHT).toBeGreaterThanOrEqual(40);
    expect(
      computeSidebarDock({
        sidebarLeft: 0,
        sidebarWidth: 232,
        navBottom: 567,
        accountTop: 567 + 6 + 190 + PET_DOCK_CHROME_HEIGHT + 8 - 1,
      }),
    ).toBeNull();
    // 计算出的桌宠完整落在导航与账号卡之间且不越出侧栏宽度
    const dock = computeSidebarDock({ sidebarLeft: 0, sidebarWidth: 232, navBottom: 567, accountTop: 834 })!;
    expect(dock.y).toBeGreaterThanOrEqual(567);
    expect(dock.y + 190).toBeLessThanOrEqual(834);
    expect(dock.x + PET_WIDTH).toBeLessThanOrEqual(232);
  });

  it("视口约束保证桌宠始终留在边距内", () => {
    expect(clampPetPosition(-100, 2000, { width: 1366, height: 900 })).toEqual({ x: 12, y: 698 });
    expect(clampPetPosition(500, 400, { width: 1366, height: 900 })).toEqual({ x: 500, y: 400 });
    expect(clampPetPosition(5000, 5000, { width: 300, height: 240 })).toEqual({ x: 136, y: 38 });
  });

  it("气泡按剩余空间决定上下、左右方向，并支持吸附时的窄气泡宽度", () => {
    expect(
      computeBubblePlacement({ x: 12, y: 12, text: "早上好", viewportWidth: 1366, viewportHeight: 900 }),
    ).toEqual({ below: true, alignLeft: true });
    expect(
      computeBubblePlacement({ x: 1184, y: 684, text: "早上好", viewportWidth: 1366, viewportHeight: 900 }),
    ).toEqual({ below: false, alignLeft: false });
    // 吸附侧栏：x=40 时右侧放不下 292 宽，改用左对齐窄气泡
    const docked = computeBubblePlacement({
      x: 40,
      y: 636,
      text: "早上好",
      viewportWidth: 1366,
      viewportHeight: 900,
      bubbleWidth: PET_DOCKED_BUBBLE_WIDTH,
    });
    expect(docked).toEqual({ below: false, alignLeft: true });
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

  it("纸团落点限制在视口内", () => {
    const viewport = { viewportWidth: 1366, viewportHeight: 900 };
    const right = computeBallPlacement({ x: 1184, y: 684, side: 1, reach: 60, lift: 10, ...viewport });
    expect(right.left).toBeGreaterThan(120);
    expect(right.left + 1184 + 22).toBeLessThanOrEqual(1366);
    const left = computeBallPlacement({ x: 40, y: 684, side: -1, reach: 80, lift: 0, ...viewport });
    expect(left.left + 40).toBeGreaterThanOrEqual(8);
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

describe("pagePagePet 素材文件", () => {
  it("精灵表实际宽度与帧数元数据一致（340×425/帧）", () => {
    for (const action of PET_ACTIONS) {
      const file = resolve(process.cwd(), `public/assistant/pet/${action}.webp`);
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
