import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as modelSettingsApi from "@/api/modelSettings";
import ModelSourceNotice from "./ModelSourceNotice.vue";

vi.mock("@/api/modelSettings", () => ({
  getModelSettings: vi.fn(),
}));

const RouterLinkStub = {
  props: ["to"],
  template: "<a :data-to='typeof to === \"string\" ? to : \"\"'><slot /></a>",
};

function response(generation: { effective: "official" | "custom"; effective_model: string }) {
  const base = {
    enabled: false,
    api_base: null,
    model: null,
    api_key_configured: false,
    last_tested_at: null,
    updated_at: null,
  };
  return {
    scopes: {
      generation: { ...base, scope: "generation" as const, ...generation },
      assistant: {
        ...base,
        scope: "assistant" as const,
        effective: "official" as const,
        effective_model: "deepseek-flash",
      },
    },
  };
}

describe("ModelSourceNotice", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("加载失败时静默回退平台默认模型文案", async () => {
    vi.mocked(modelSettingsApi.getModelSettings).mockRejectedValue(
      new Error("network"),
    );
    const wrapper = mount(ModelSourceNotice, {
      global: { stubs: { RouterLink: RouterLinkStub } },
    });
    await flushPromises();
    expect(wrapper.text()).toContain("题目生成模型：平台默认模型 deepseek-flash");
    expect(wrapper.find("a[data-to='/settings/model']").exists()).toBe(true);
  });

  it("展示自定义模型来源并只查询一次设置", async () => {
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue(
      response({ effective: "custom", effective_model: "my-model" }),
    );
    const wrapper = mount(ModelSourceNotice, {
      props: { scope: "generation" },
      global: { stubs: { RouterLink: RouterLinkStub } },
    });
    await flushPromises();
    expect(wrapper.text()).toContain("题目生成模型：自定义模型 my-model");
    expect(wrapper.find("a[data-to='/settings/model']").text()).toBe("模型设置");
    expect(modelSettingsApi.getModelSettings).toHaveBeenCalledTimes(1);
  });

  it("助手作用域使用助手模型前缀", async () => {
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue(
      response({ effective: "official", effective_model: "deepseek-flash" }),
    );
    const wrapper = mount(ModelSourceNotice, {
      props: { scope: "assistant" },
      global: { stubs: { RouterLink: RouterLinkStub } },
    });
    await flushPromises();
    expect(wrapper.text()).toContain("助手模型：平台默认模型 deepseek-flash");
  });
});
