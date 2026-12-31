import { describe, expect, it } from "vitest";

import { buildHomeWhispers } from "./homeWhisper";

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
});
