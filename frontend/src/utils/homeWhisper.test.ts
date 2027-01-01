import { describe, expect, it } from "vitest";

import {
  HOME_WHISPER_KIND_LABELS,
  buildHomeWhispers,
  classifyHomeWhisper,
  homeWhisperMood,
} from "./homeWhisper";

function beijingAt(hour: number, minute = 0): Date {
  const date = new Date("2026-12-31T00:00:00Z");
  date.setUTCHours(hour - 8, minute, 0, 0);
  return date;
}

describe("homeWhisper", () => {
  it("凌晨 0–5 点首条为夜猫子彩蛋", () => {
    expect(buildHomeWhispers(beijingAt(0, 30))[0]).toContain("夜猫子");
    expect(buildHomeWhispers(beijingAt(4, 59))[0]).toContain("夜猫子");
    expect(buildHomeWhispers(beijingAt(5))[0]).not.toContain("夜猫子");
  });

  it("不同时段首条按时段切换，并始终附带学习建议或冷知识", () => {
    const cases: Array<[number, string]> = [
      [5, "早上好"],
      [11, "中午"],
      [14, "下午"],
      [18, "晚上"],
      [23, "晚上"],
    ];
    for (const [hour, keyword] of cases) {
      const messages = buildHomeWhispers(beijingAt(hour));
      expect(messages[0]).toContain(keyword);
      expect(messages.some((text) => text.startsWith("小技巧：") || text.startsWith("冷知识："))).toBe(true);
      expect(new Set(messages).size).toBe(messages.length);
    }
  });

  it("按固定前缀识别纸条类型与页页动作", () => {
    expect(classifyHomeWhisper("小技巧：先回忆再看答案。")).toBe("tip");
    expect(classifyHomeWhisper("冷知识：编译器会先扫描名字。")).toBe("fact");
    expect(classifyHomeWhisper("早上好，今天也按自己的节奏慢慢来。")).toBe("care");

    expect(HOME_WHISPER_KIND_LABELS).toEqual({
      care: "时段关怀",
      tip: "学习小技巧",
      fact: "冷知识",
    });

    expect(homeWhisperMood("早上好，今天也按自己的节奏慢慢来。")).toBe("greet");
    expect(homeWhisperMood("小技巧：把练习拆成小段。")).toBe("think");
    expect(homeWhisperMood("冷知识：编译器会先扫描名字。")).toBe("celebrate");
    expect(homeWhisperMood("夜猫子，这么晚还不睡是有什么心事吗？")).toBe("encourage");
    expect(homeWhisperMood("夜深人静还在学习很厉害，但别忘了明天也要有精神。")).toBe(
      "encourage",
    );
    expect(homeWhisperMood("晚上好，把今天最简单的收获记下来再收工。")).toBe("greet");

    for (const text of buildHomeWhispers(beijingAt(0, 30))) {
      const kind = classifyHomeWhisper(text);
      expect(["care", "tip", "fact"]).toContain(kind);
    }
  });
});
