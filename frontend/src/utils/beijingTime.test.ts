import { describe, expect, it } from "vitest";

import {
  beijingDateKey,
  beijingGreeting,
  beijingHour,
  beijingMinutes,
  formatBeijingClock,
  formatBeijingReplyTime,
  formatBeijingTodayText,
} from "./beijingTime";

function beijingAt(day: string, hour: number, minute = 0): Date {
  // 北京时间 = UTC+8。
  const utcHour = hour - 8;
  const base = new Date(`${day}T00:00:00Z`);
  base.setUTCHours(utcHour, minute, 0, 0);
  return base;
}

describe("beijingTime", () => {
  it("跨 UTC 日界时按北京时间归属日期与小时", () => {
    const utcLate = new Date("2026-12-29T16:30:00Z");
    expect(beijingDateKey(utcLate)).toBe("2026-12-30");
    expect(beijingHour(utcLate)).toBe(0);
    expect(beijingMinutes(utcLate)).toBe(30);
    expect(beijingGreeting(utcLate)).toBe("晚上好");

    const beijingLateNight = new Date("2026-12-29T15:59:00Z");
    expect(beijingDateKey(beijingLateNight)).toBe("2026-12-29");
    expect(beijingHour(beijingLateNight)).toBe(23);
    expect(beijingMinutes(beijingLateNight)).toBe(23 * 60 + 59);
    expect(beijingGreeting(beijingLateNight)).toBe("晚上好");
  });

  it("问候语在 5/11/14/18 点边界切换，凌晨仍为晚上好", () => {
    expect(beijingGreeting(beijingAt("2026-12-30", 0))).toBe("晚上好");
    expect(beijingGreeting(beijingAt("2026-12-30", 4, 59))).toBe("晚上好");
    expect(beijingGreeting(beijingAt("2026-12-30", 5))).toBe("上午好");
    expect(beijingGreeting(beijingAt("2026-12-30", 10, 59))).toBe("上午好");
    expect(beijingGreeting(beijingAt("2026-12-30", 11))).toBe("下午好");
    expect(beijingGreeting(beijingAt("2026-12-30", 13, 59))).toBe("下午好");
    expect(beijingGreeting(beijingAt("2026-12-30", 14))).toBe("傍晚好");
    expect(beijingGreeting(beijingAt("2026-12-30", 17, 59))).toBe("傍晚好");
    expect(beijingGreeting(beijingAt("2026-12-30", 18))).toBe("晚上好");
    expect(beijingGreeting(beijingAt("2026-12-30", 23, 59))).toBe("晚上好");
  });

  it("当前日期文本按北京时区输出月日与星期", () => {
    const text = formatBeijingTodayText(new Date("2026-12-29T16:30:00Z"));
    expect(text).toContain("12月30日");
    expect(text).toContain("星期三");
  });

  it("任意时刻的北京日期键均为 YYYY-MM-DD", () => {
    for (const value of [
      "2026-01-01T00:00:00Z",
      "2026-06-30T15:59:59Z",
      "2026-06-30T16:00:00Z",
      "2026-12-31T23:59:59+08:00",
    ]) {
      expect(beijingDateKey(new Date(value))).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    }
    expect(beijingDateKey(new Date("2026-06-30T16:00:00Z"))).toBe("2026-07-01");
    expect(beijingDateKey(new Date("2026-12-31T23:59:59+08:00"))).toBe("2026-12-31");
  });

  it("分钟数在整点与 24 点归零边界正确", () => {
    expect(beijingMinutes(beijingAt("2026-12-30", 0, 0))).toBe(0);
    expect(beijingMinutes(beijingAt("2026-12-30", 7, 30))).toBe(450);
    expect(beijingMinutes(beijingAt("2026-12-30", 23, 59))).toBe(1439);
  });

  it("助手回复时间当天只显示时分，跨天带日期，跨年带年份，非法值返回空", () => {
    const now = new Date("2026-12-30T12:30:00Z"); // 北京时间 20:30
    expect(formatBeijingClock(new Date("2026-12-30T12:05:00Z"))).toBe("20:05");
    expect(formatBeijingReplyTime("2026-12-30T12:05:00Z", now)).toBe("20:05");
    expect(formatBeijingReplyTime("2026-12-29T12:05:00Z", now)).toBe("12-29 20:05");
    expect(formatBeijingReplyTime("2025-12-30T12:10:00Z", now)).toBe("2025-12-30 20:10");
    expect(formatBeijingReplyTime("not-a-date", now)).toBe("");
  });
});
