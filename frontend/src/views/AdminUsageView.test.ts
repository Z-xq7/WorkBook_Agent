import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as adminUsageApi from "@/api/adminUsage";
import type { AdminUsage } from "@/api/adminUsage";
import { ApiError } from "@/api/http";
import AdminUsageView from "./AdminUsageView.vue";

vi.mock("@/api/adminUsage", () => ({
  getAdminUsage: vi.fn(),
}));

function usage(overrides: Partial<AdminUsage> = {}): AdminUsage {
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
      {
        feature: "generate",
        label: "题目生成",
        calls: 2,
        failed: 1,
        tokens_in: 90,
        tokens_out: 60,
        cost_yuan: 0.09,
      },
    ],
    by_model: [
      {
        model: "deepseek-flash",
        model_source: "official",
        calls: 4,
        tokens_in: 390,
        tokens_out: 100,
        cost_yuan: 0.24,
      },
      {
        model: "custom-model",
        model_source: "custom",
        calls: 1,
        tokens_in: 50,
        tokens_out: 20,
        cost_yuan: 0,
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
      {
        key: "question_feedback_suspend_threshold",
        label: "反馈自动停用阈值",
        value: "3",
        description: "同一题累计有效反馈达到该值自动转入复核池",
      },
    ],
    ...overrides,
  };
}

describe("AdminUsageView", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("展示本月成本、按功能与按模型用量、运行参数与标定观测", async () => {
    vi.mocked(adminUsageApi.getAdminUsage).mockResolvedValue(usage());
    const wrapper = mount(AdminUsageView);
    await flushPromises();

    expect(wrapper.get("h1").text()).toBe("用量与运行参数");
    expect(adminUsageApi.getAdminUsage).toHaveBeenCalledWith(30);
    const stats = wrapper.findAll(".usage-stat");
    expect(stats).toHaveLength(4);
    expect(stats[0]!.text()).toContain("本月平台成本（2026-12）");
    expect(stats[0]!.text()).toContain("¥0.24");
    expect(stats[1]!.text()).toContain("390 / 100");
    expect(stats[2]!.text()).toContain("67%");
    expect(stats[2]!.text()).toContain("成功 2 · 失败 1 · 取消 1");
    expect(stats[3]!.text()).toContain("2026-12-02 至 2026-12-31");

    const tables = wrapper.findAll(".usage-table");
    expect(tables).toHaveLength(2);
    const featureRows = tables[0]!.findAll("tbody tr");
    expect(featureRows).toHaveLength(2);
    expect(featureRows[0]!.text()).toContain("AI 学习助手");
    expect(featureRows[0]!.text()).toContain("¥0.12");
    const modelRows = tables[1]!.findAll("tbody tr");
    expect(modelRows).toHaveLength(2);
    expect(modelRows[0]!.text()).toContain("平台默认");
    expect(modelRows[1]!.text()).toContain("自定义");

    const configItems = wrapper.findAll(".usage-config__item");
    expect(configItems).toHaveLength(2);
    expect(configItems[0]!.text()).toContain("助手月度成本保护阈值（元）");
    expect(configItems[0]!.text()).toContain("50");
    expect(wrapper.text()).toContain("修改需调整服务端环境变量并重启服务");

    const tiers = wrapper.findAll(".usage-calibration__tiers li");
    expect(tiers).toHaveLength(3);
    expect(tiers[0]!.text()).toContain("基础");
    expect(tiers[0]!.text()).toContain("目标 85%");
    expect(tiers[0]!.text()).toContain("实测 100%");
    expect(tiers[0]!.text()).toContain("偏差 0.15");
    expect(tiers[1]!.text()).toContain("实测 暂无");
    expect(wrapper.text()).toContain("样本 1 题");
    expect(wrapper.text()).toContain("平均绝对偏差 0.15");
    wrapper.unmount();
  });

  it("切换 90 天窗口会按 days=90 重新请求", async () => {
    vi.mocked(adminUsageApi.getAdminUsage)
      .mockResolvedValueOnce(usage())
      .mockResolvedValueOnce(
        usage({
          window: { days: 90, start_date: "2026-10-03", end_date: "2026-12-31" },
          by_feature: [],
          by_model: [],
          generation: { total: 0, succeeded: 0, failed: 0, cancelled: 0, success_rate: null },
        }),
      );
    const wrapper = mount(AdminUsageView);
    await flushPromises();
    const buttons = wrapper.findAll(".usage-window-switch button");
    expect(buttons.map((b) => b.text())).toEqual(["近 30 天", "近 90 天"]);
    expect(buttons[0]!.attributes("aria-pressed")).toBe("true");
    await buttons[1]!.trigger("click");
    await flushPromises();

    expect(adminUsageApi.getAdminUsage).toHaveBeenLastCalledWith(90);
    expect(wrapper.findAll(".usage-window-switch button")[1]!.attributes("aria-pressed")).toBe("true");
    expect(wrapper.text()).toContain("窗口内暂无模型调用记录");
    expect(wrapper.findAll(".usage-table")).toHaveLength(0);
    expect(wrapper.findAll(".usage-stat")[2]!.text()).toContain("—");
    wrapper.unmount();
  });

  it("加载失败展示错误并可重试", async () => {
    vi.mocked(adminUsageApi.getAdminUsage)
      .mockRejectedValueOnce(new ApiError(503, "USAGE_UNAVAILABLE", "用量服务暂不可用"))
      .mockResolvedValueOnce(usage());
    const wrapper = mount(AdminUsageView);
    await flushPromises();

    expect(wrapper.get('[role="alert"]').text()).toContain("用量服务暂不可用");
    await wrapper.get('[role="alert"] button').trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.findAll(".usage-stat")).toHaveLength(4);
    wrapper.unmount();
  });
});
