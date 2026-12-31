import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import * as settingsApi from "@/api/modelSettings";
import type {
  ModelScope,
  ModelSettingView,
  ModelSettingsResponse,
} from "@/api/modelSettings";
import ModelSettingsView from "./ModelSettingsView.vue";

vi.mock("@/api/modelSettings", () => ({
  getModelSettings: vi.fn(),
  saveModelSetting: vi.fn(),
  clearModelSetting: vi.fn(),
  testModelSetting: vi.fn(),
}));

const RouterLinkStub = {
  props: ["to"],
  template: "<a :data-to='typeof to === \"string\" ? to : \"\"'><slot /></a>",
};

function makeView(
  scope: ModelScope,
  overrides: Partial<ModelSettingView> = {},
): ModelSettingView {
  return {
    scope,
    enabled: false,
    api_base: null,
    model: null,
    api_key_configured: false,
    last_tested_at: null,
    updated_at: null,
    effective: "official",
    effective_model: "deepseek-flash",
    ...overrides,
  };
}

function makeResponse(
  generation: Partial<ModelSettingView> = {},
  assistant: Partial<ModelSettingView> = {},
): ModelSettingsResponse {
  return {
    scopes: {
      generation: makeView("generation", generation),
      assistant: makeView("assistant", assistant),
    },
  };
}

function mountView() {
  return mount(ModelSettingsView, {
    global: { stubs: { RouterLink: RouterLinkStub } },
  });
}

describe("ModelSettingsView", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(settingsApi.getModelSettings).mockResolvedValue(makeResponse());
  });

  it("加载并展示两个作用域的当前生效模型、表单字段与说明，不回显密钥也不含价格文案", async () => {
    vi.mocked(settingsApi.getModelSettings).mockResolvedValue(
      makeResponse(
        {},
        {
          enabled: true,
          api_base: "https://api.example.com/v1",
          model: "assistant-model",
          api_key_configured: true,
          effective: "custom",
          effective_model: "assistant-model",
          updated_at: "2026-12-24T00:00:00Z",
          last_tested_at: "2026-12-24T00:01:00Z",
        },
      ),
    );
    const wrapper = mountView();
    await flushPromises();
    const text = wrapper.text();
    expect(text).toContain("模型设置");
    expect(text).toContain("题目生成");
    expect(text).toContain("学习助手");
    expect(text).toContain("平台默认模型 deepseek-flash");
    expect(text).toContain("自定义模型 assistant-model");
    expect(text).toContain("题目生成模型");
    expect(text).toContain("学习助手模型");
    expect(text).toContain("密钥保存后不再回显");
    expect(text).not.toMatch(/费用|价格|付费|免费|余额/);
    expect(wrapper.findAll(".model-settings-card")).toHaveLength(2);
    expect(wrapper.find("a[data-to='/assistant']").exists()).toBe(false);
    expect(wrapper.find("a[data-to='/generate']").exists()).toBe(false);
    const back = wrapper.find("a[data-to='/settings']");
    expect(back.exists()).toBe(true);
    expect(back.text()).toContain("返回个人设置");

    const baseInput = wrapper.find("#model-base-generation");
    expect(baseInput.exists()).toBe(false);
    const assistantBase = wrapper.find("#model-base-assistant");
    expect((assistantBase.element as HTMLInputElement).value).toBe(
      "https://api.example.com/v1",
    );
    const assistantKey = wrapper.find("#model-key-assistant");
    expect(assistantKey.attributes("type")).toBe("password");
    expect(assistantKey.attributes("placeholder")).toBe("留空保持已保存密钥");
    expect((assistantKey.element as HTMLInputElement).value).toBe("");
    expect(wrapper.find("#model-enabled-assistant").element).toHaveProperty(
      "checked",
      true,
    );
    expect(wrapper.find("#model-enabled-generation").element).toHaveProperty(
      "checked",
      false,
    );
    // 默认平台状态下只显示开关，不再出现重复语义的“使用平台默认”按钮。
    const generationCard = wrapper.findAll(".model-settings-card")[0]!;
    expect(
      generationCard.findAll("button").some((button) => button.text().includes("使用平台默认")),
    ).toBe(false);
  });

  it("保存时提交两作用域独立配置，成功后更新视图并清空密钥输入", async () => {
    const savedGeneration = makeView("generation", {
      enabled: true,
      api_base: "https://api.example.com/v1",
      model: "my-model",
      api_key_configured: true,
      effective: "custom",
      effective_model: "my-model",
      updated_at: "2026-12-24T00:02:00Z",
    });
    vi.mocked(settingsApi.saveModelSetting).mockResolvedValue(savedGeneration);
    const wrapper = mountView();
    await flushPromises();

    await wrapper.find("#model-enabled-generation").setValue(true);
    await wrapper.find("#model-base-generation").setValue(" https://api.example.com/v1 ");
    await wrapper.find("#model-name-generation").setValue(" my-model ");
    await wrapper.find("#model-key-generation").setValue("  sk-secret-key  ");
    await wrapper.findAll(".model-settings-form")[0]!.trigger("submit");
    await flushPromises();

    expect(settingsApi.saveModelSetting).toHaveBeenCalledWith("generation", {
      enabled: true,
      api_base: "https://api.example.com/v1",
      model: "my-model",
      api_key: "sk-secret-key",
    });
    const text = wrapper.text();
    expect(text).toContain("已保存");
    expect(text).toContain("自定义模型 my-model");
    const keyInput = wrapper.find("#model-key-generation");
    expect((keyInput.element as HTMLInputElement).value).toBe("");
    expect(keyInput.attributes("placeholder")).toBe("留空保持已保存密钥");
    expect(wrapper.find("#model-base-generation").element).toHaveProperty(
      "value",
      "https://api.example.com/v1",
    );
    // 停用提交 enabled=false 且未填写时传 null 字段
    vi.mocked(settingsApi.saveModelSetting).mockResolvedValue(
      makeView("generation", {
        enabled: false,
        api_base: "https://api.example.com/v1",
        model: "my-model",
        api_key_configured: true,
        effective: "official",
        effective_model: "deepseek-flash",
      }),
    );
    await wrapper.find("#model-enabled-generation").setValue(false);
    await wrapper.findAll(".model-settings-form")[0]!.trigger("submit");
    await flushPromises();
    expect(settingsApi.saveModelSetting).toHaveBeenLastCalledWith("generation", {
      enabled: false,
      api_base: "https://api.example.com/v1",
      model: "my-model",
      api_key: null,
    });
    expect(wrapper.text()).toContain("平台默认模型 deepseek-flash");
  });

  it("保存失败时以 alert 展示服务端原因并标记对应字段", async () => {
    vi.mocked(settingsApi.saveModelSetting).mockRejectedValue(
      new ApiError(422, "MODEL_SETTINGS_INVALID", "接口地址必须使用 HTTPS"),
    );
    const wrapper = mountView();
    await flushPromises();
    await wrapper.find("#model-enabled-generation").setValue(true);
    await wrapper.find("#model-base-generation").setValue("http://api.example.com/v1");
    await wrapper.findAll(".model-settings-form")[0]!.trigger("submit");
    await flushPromises();
    const alert = wrapper.findAll('[role="alert"]').find((item) =>
      item.text().includes("接口地址必须使用 HTTPS"),
    );
    expect(alert).toBeTruthy();
    expect(
      wrapper.find("#model-base-generation").attributes("aria-invalid"),
    ).toBe("true");
    expect(
      wrapper.find("#model-name-generation").attributes("aria-invalid"),
    ).toBe("false");
    expect((wrapper.find("#model-base-generation").element as HTMLInputElement).value).toBe(
      "http://api.example.com/v1",
    );
  });

  it("测试连接展示成功结果、失败原因与限流提示", async () => {
    vi.mocked(settingsApi.getModelSettings).mockResolvedValue(
      makeResponse(
        {},
        {
          enabled: true,
          api_base: "https://api.example.com/v1",
          model: "assistant-model",
          api_key_configured: true,
          effective: "custom",
          effective_model: "assistant-model",
        },
      ),
    );
    vi.mocked(settingsApi.testModelSetting).mockResolvedValueOnce({
      ok: true,
      message: "测试环境已完成配置校验",
      model: "assistant-model",
      latency_ms: 0,
    });
    const wrapper = mountView();
    await flushPromises();
    const assistantCard = wrapper.findAll(".model-settings-card")[1]!;
    await assistantCard
      .findAll("button")
      .find((button) => button.text() === "测试连接")!
      .trigger("click");
    await flushPromises();
    expect(settingsApi.testModelSetting).toHaveBeenCalledWith("assistant");
    expect(assistantCard.text()).toContain("连接成功（模型 assistant-model，0 毫秒）");
    expect(assistantCard.text()).toContain("测试环境已完成配置校验");

    vi.mocked(settingsApi.testModelSetting).mockResolvedValueOnce({
      ok: false,
      message: "密钥无效或接口地址、模型名不正确",
    });
    await wrapper
      .findAll(".model-settings-card")[1]!
      .findAll("button")
      .find((button) => button.text() === "测试连接")!
      .trigger("click");
    await flushPromises();
    expect(
      wrapper.findAll('[role="alert"]').some((item) =>
        item.text().includes("密钥无效或接口地址、模型名不正确"),
      ),
    ).toBe(true);

    vi.mocked(settingsApi.testModelSetting).mockRejectedValueOnce(
      new ApiError(429, "MODEL_TEST_RATE_LIMITED", "测试连接过于频繁，请稍后再试"),
    );
    await wrapper
      .findAll(".model-settings-card")[1]!
      .findAll("button")
      .find((button) => button.text() === "测试连接")!
      .trigger("click");
    await flushPromises();
    expect(
      wrapper.findAll('[role="alert"]').some((item) =>
        item.text().includes("测试连接过于频繁"),
      ),
    ).toBe(true);
  });

  it("恢复平台默认需要行内二次确认，确认后恢复默认状态并清空表单", async () => {
    const custom = makeResponse(
      {},
      {
        enabled: true,
        api_base: "https://api.example.com/v1",
        model: "assistant-model",
        api_key_configured: true,
        effective: "custom",
        effective_model: "assistant-model",
      },
    );
    vi.mocked(settingsApi.getModelSettings)
      .mockResolvedValueOnce(custom)
      .mockResolvedValue(makeResponse());
    vi.mocked(settingsApi.clearModelSetting).mockResolvedValue();
    const wrapper = mountView();
    await flushPromises();
    const assistantCard = wrapper.findAll(".model-settings-card")[1]!;

    await assistantCard
      .findAll("button")
      .find((button) => button.text() === "恢复平台默认")!
      .trigger("click");
    expect(settingsApi.clearModelSetting).not.toHaveBeenCalled();
    expect(wrapper.find(".model-clear-confirm").text()).toContain("确认清除");
    await wrapper
      .findAll(".model-clear-confirm button")
      .find((button) => button.text() === "取消")!
      .trigger("click");
    expect(wrapper.find(".model-clear-confirm").exists()).toBe(false);

    await wrapper
      .findAll(".model-settings-card")[1]!
      .findAll("button")
      .find((button) => button.text() === "恢复平台默认")!
      .trigger("click");
    await wrapper
      .findAll(".model-clear-confirm button")
      .find((button) => button.text() === "确认清除")!
      .trigger("click");
    await flushPromises();
    expect(settingsApi.clearModelSetting).toHaveBeenCalledWith("assistant");
    const text = wrapper.text();
    expect(text).toContain("已清除配置，已恢复平台默认模型");
    expect(wrapper.find("#model-base-assistant").exists()).toBe(false);
    expect(wrapper.find("#model-enabled-assistant").element).toHaveProperty(
      "checked",
      false,
    );
  });

  it("加载失败展示错误并支持重新加载", async () => {
    vi.mocked(settingsApi.getModelSettings)
      .mockRejectedValueOnce(new ApiError(500, "INTERNAL_ERROR", "模型设置加载失败"))
      .mockResolvedValueOnce(makeResponse());
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("模型设置加载失败");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "重新加载")!
      .trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".model-settings-card")).toHaveLength(2);
  });
});
