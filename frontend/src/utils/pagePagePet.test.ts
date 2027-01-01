import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import {
  PET_ACTIONS,
  PET_ACTION_META,
  PET_ANGRY_SPEECHES,
  PET_CLICK_SPEECHES,
  PET_DRAG_SPEECHES,
  PET_SPEECH_KIND_LABELS,
  buildPetSpeechPool,
  clampPetPosition,
  computeBubblePlacement,
  isPetSuppressedAt,
  isSpeechHoldAction,
  pickFrom,
  pickPetSpeech,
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

  it("生气、摸摸头与拖动回应均带明确动作", () => {
    expect(PET_ANGRY_SPEECHES.length).toBeGreaterThanOrEqual(2);
    for (const entry of PET_ANGRY_SPEECHES) {
      expect(entry.kind).toBe("chat");
      expect(entry.action).toBe("angry");
    }
    expect(PET_CLICK_SPEECHES.some((entry) => entry.action === "celebrate")).toBe(true);
    expect(PET_DRAG_SPEECHES.every((entry) => entry.action === "greet")).toBe(true);
  });

  it("11 组动作均有高帧率精灵表元数据", () => {
    expect(Object.keys(PET_ACTION_META).sort()).toEqual([...PET_ACTIONS].sort());
    const totalFrames = PET_ACTIONS.reduce((sum, action) => sum + PET_ACTION_META[action].frames, 0);
    expect(totalFrames).toBeGreaterThanOrEqual(120);
    for (const action of PET_ACTIONS) {
      const meta = PET_ACTION_META[action];
      expect(meta.src).toBe(`/assistant/pet/${action}.webp`);
      expect(meta.frames).toBeGreaterThanOrEqual(10);
      expect(meta.frameMs).toBeGreaterThanOrEqual(70);
      expect(meta.frameMs).toBeLessThanOrEqual(240);
      expect(meta.durationMs).toBe(meta.frames * meta.frameMs);
    }
    expect(PET_ACTION_META.idle).toMatchObject({ frames: 12, loop: true });
    expect(PET_ACTION_META.greet.loop).toBe(false);
    expect(PET_ACTION_META.angry.loop).toBe(false);
    expect(PET_ACTION_META.drag.loop).toBe(true);
  });

  it("气泡期间保持的动作集合覆盖思考、鼓励、陪伴、无聊、生气与睡觉", () => {
    for (const action of ["think", "encourage", "sleep", "bored", "lonely", "angry"] as const) {
      expect(isSpeechHoldAction(action)).toBe(true);
    }
    for (const action of ["idle", "greet", "celebrate", "play", "drag"] as const) {
      expect(isSpeechHoldAction(action)).toBe(false);
    }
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
});
