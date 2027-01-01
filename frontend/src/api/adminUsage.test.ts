import { describe, expect, it, vi } from "vitest";

import { getAdminUsage, parseAdminUsage } from "./adminUsage";
import { apiClient } from "./http";

export function usageFixture(): Record<string, unknown> {
  return {
    window: { days: 30, start_date: "2026-12-02", end_date: "2026-12-31" },
    month: { label: "2026-12", cost_yuan: 0.24, tokens_in: 390, tokens_out: 100 },
    by_feature: [
      {
        feature: "assistant",
        label: "AI 学习助手",
        calls: 2,
        failed: 1,
        tokens_in: 150,
        tokens_out: 60,
        cost_yuan: 0.12,
      },
    ],
    by_model: [
      {
        model: "deepseek-flash",
        model_source: "official",
        calls: 3,
        tokens_in: 390,
        tokens_out: 100,
        cost_yuan: 0.24,
      },
    ],
    generation: {
      total: 4,
      succeeded: 2,
      failed: 1,
      cancelled: 1,
      success_rate: 0.667,
    },
    calibration: {
      sample_count: 1,
      mean_abs_deviation: 0.15,
      tiers: [
        { difficulty: "basic", label: "基础", target_rate: 0.85, actual_rate: 1, deviation: 0.15, answered: 1 },
        { difficulty: "intermediate", label: "提高", target_rate: 0.65, actual_rate: null, deviation: null, answered: 0 },
        { difficulty: "advanced", label: "进阶", target_rate: 0.45, actual_rate: null, deviation: null, answered: 0 },
      ],
    },
    config: [
      {
        key: "assistant_monthly_protection_yuan",
        label: "助手月度成本保护阈值（元）",
        value: "50",
        description: "官方模型助手当月成本达到该值后暂停回答",
      },
    ],
  };
}

describe("parseAdminUsage", () => {
  it("解析合法用量响应", () => {
    const parsed = parseAdminUsage(usageFixture());
    expect(parsed.window.days).toBe(30);
    expect(parsed.month.cost_yuan).toBe(0.24);
    expect(parsed.by_feature[0]?.label).toBe("AI 学习助手");
    expect(parsed.by_model[0]?.model_source).toBe("official");
    expect(parsed.generation.success_rate).toBe(0.667);
    expect(parsed.calibration.tiers).toHaveLength(3);
    expect(parsed.config[0]?.key).toBe("assistant_monthly_protection_yuan");
  });

  it("允许成功率为 null 与空列表", () => {
    const raw = usageFixture();
    raw.by_feature = [];
    raw.by_model = [];
    raw.generation = { total: 0, succeeded: 0, failed: 0, cancelled: 0, success_rate: null };
    const parsed = parseAdminUsage(raw);
    expect(parsed.by_feature).toEqual([]);
    expect(parsed.generation.success_rate).toBeNull();
  });

  it.each([
    ["窗口天数非法", { ...usageFixture(), window: { days: 7, start_date: "2026-12-01", end_date: "2026-12-31" } }],
    ["日期格式非法", { ...usageFixture(), window: { days: 30, start_date: "2026/12/02", end_date: "2026-12-31" } }],
    ["成本为负", { ...usageFixture(), month: { label: "2026-12", cost_yuan: -1, tokens_in: 0, tokens_out: 0 } }],
    ["功能缺少标签", { ...usageFixture(), by_feature: [{ feature: "assistant", calls: 1 }] }],
    ["模型来源非法", { ...usageFixture(), by_model: [{ model: "m", model_source: "other", calls: 1, tokens_in: 0, tokens_out: 0, cost_yuan: 0 }] }],
    ["成功率缺失但有终态", { ...usageFixture(), generation: { total: 1, succeeded: 1, failed: 0, cancelled: 0, success_rate: null } }],
    ["成功率超出范围", { ...usageFixture(), generation: { total: 1, succeeded: 1, failed: 0, cancelled: 0, success_rate: 1.4 } }],
    ["标定层级顺序错", { ...usageFixture(), calibration: { sample_count: 0, mean_abs_deviation: null, tiers: [{ difficulty: "advanced" }, { difficulty: "basic" }, { difficulty: "intermediate" }] } }],
    ["配置项缺值", { ...usageFixture(), config: [{ key: "k", label: "l", description: "d" }] }],
  ])("拒绝非法结构：%s", (_label, payload) => {
    expect(() => parseAdminUsage(payload)).toThrowError(/用量数据格式异常/);
  });

  it("按指定窗口请求并带 days 参数", async () => {
    const spy = vi.spyOn(apiClient, "request").mockResolvedValue(usageFixture());
    await getAdminUsage(90);
    expect(spy).toHaveBeenCalledWith("/admin/usage?days=90");
    vi.restoreAllMocks();
  });
});
