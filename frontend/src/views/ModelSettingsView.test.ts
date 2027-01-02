import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import * as settingsApi from "@/api/modelSettings";
import type {
  ModelAssignmentView,
  ModelConfigView,
  ModelScope,
  ModelSettingsResponse,
} from "@/api/modelSettings";
import ModelSettingsView from "./ModelSettingsView.vue";

vi.mock("@/api/modelSettings", () => ({
  getModelSettings: vi.fn(),
  createModelConfig: vi.fn(),
  updateModelConfig: vi.fn(),
  deleteModelConfig: vi.fn(),
  testModelConfig: vi.fn(),
  updateModelAssignment: vi.fn(),
}));

const RouterLinkStub = {
  props: ["to"],
  template: "<a :data-to='typeof to === \"string\" ? to : \"\"'><slot /></a>",
};

function makeModel(overrides: Partial<ModelConfigView> = {}): ModelConfigView {
  return {
    id: "model-1",
    name: "主力模型",
    api_base: "https://api.example.com/v1",
    model: "my-model",
    api_key_configured: true,
    last_tested_at: null,
    updated_at: "2026-12-24T00:00:00Z",
    ...overrides,
  };
}

function makeAssignment(
  scope: ModelScope,
  model: ModelConfigView | null,
): ModelAssignmentView {
  return {
    scope,
    model_id: model?.id ?? null,
    model_name: model?.name ?? null,
    effective: model ? "custom" : "official",
    effective_model: model?.model ?? "deepseek-flash",
  };
}

function makeSettings(
  models: ModelConfigView[] = [],
  generation: ModelConfigView | null = null,
  assistant: ModelConfigView | null = null,
  limit = 10,
): ModelSettingsResponse {
  return {
    models,
    limit,
    defaults: { generation: "deepseek-flash", assistant: "deepseek-flash" },
    assignments: {
      generation: makeAssignment("generation", generation),
      assistant: makeAssignment("assistant", assistant),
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
    vi.mocked(settingsApi.getModelSettings).mockResolvedValue(makeSettings());
  });

  it("加载后展示用途分配、我的模型空态与上限，说明不回显密钥且无价格文案", async () => {
    const wrapper = mountView();
    await flushPromises();
    const text = wrapper.text();
    expect(text).toContain("模型设置");
    expect(text).toContain("模型用途分配");
    expect(text).toContain("题目生成模型");
    expect(text).toContain("学习助手模型");
    expect(text).toContain("平台默认模型 deepseek-flash");
    expect(text).toContain("我的模型");
    expect(text).toContain("0 / 10");
    expect(text).toContain("还没有添加模型配置");
    expect(text).toContain("密钥只写不回显");
    expect(text).not.toMatch(/费用|价格|付费|免费|余额/);
    expect(wrapper.find("a[data-to='/settings']").text()).toContain("返回个人设置");
    expect(wrapper.find("a[data-to='/assistant']").exists()).toBe(false);
    // 没有模型时用途下拉禁用
    expect(
      (wrapper.find("#model-assign-generation").element as HTMLSelectElement).disabled,
    ).toBe(true);
    expect(wrapper.find(".model-config-form").exists()).toBe(false);
    expect(wrapper.find(".model-library-empty").exists()).toBe(true);
    expect(wrapper.find(".model-settings-card").exists()).toBe(true);
  });

  it("添加模型前先做本地必填校验，保存时提交去除首尾空格的配置并刷新列表", async () => {
    const created = makeModel({
      id: "model-new",
      name: "备用模型",
      api_base: "https://api.example.com/v2",
      model: "my-model-2",
    });
    vi.mocked(settingsApi.createModelConfig).mockResolvedValue(created);
    vi.mocked(settingsApi.getModelSettings)
      .mockResolvedValueOnce(makeSettings())
      .mockResolvedValueOnce(makeSettings([created], null, created));
    const wrapper = mountView();
    await flushPromises();

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "添加模型")!
      .trigger("click");
    expect(wrapper.find(".model-config-form-card").exists()).toBe(true);
    expect(wrapper.find("#model-config-form-title").text()).toBe("添加模型配置");

    await wrapper.find(".model-config-form").trigger("submit");
    expect(wrapper.find(".model-config-form-card .form-notice").text()).toBe(
      "请输入模型名称",
    );
    expect(settingsApi.createModelConfig).not.toHaveBeenCalled();

    await wrapper.find("#model-config-name").setValue(" 备用模型 ");
    await wrapper.find(".model-config-form").trigger("submit");
    expect(wrapper.find(".model-config-form-card .form-notice").text()).toBe(
      "请输入接口地址",
    );

    await wrapper.find("#model-config-base").setValue(" https://api.example.com/v2 ");
    await wrapper.find("#model-config-model").setValue(" my-model-2 ");
    await wrapper.find(".model-config-form").trigger("submit");
    expect(wrapper.find(".model-config-form-card .form-notice").text()).toBe(
      "请输入 API Key",
    );
    expect(
      wrapper.find("#model-config-key").attributes("aria-invalid"),
    ).toBe("true");

    await wrapper.find("#model-config-key").setValue("  sk-secret-key  ");
    await wrapper.find(".model-config-form").trigger("submit");
    await flushPromises();

    expect(settingsApi.createModelConfig).toHaveBeenCalledWith({
      name: "备用模型",
      api_base: "https://api.example.com/v2",
      model: "my-model-2",
      api_key: "sk-secret-key",
    });
    expect(wrapper.find(".model-config-form").exists()).toBe(false);
    expect(wrapper.find(".model-library-count").text()).toBe("1 / 10");
    expect(wrapper.text()).toContain("已添加模型配置");
    expect(wrapper.text()).toContain("备用模型");
    expect(wrapper.text()).toContain("my-model-2");
    expect(wrapper.text()).toContain("已保存（不回显）");
    expect(wrapper.find(".model-config-tag").text()).toBe("学习助手");
    // 保存成功后的选择器未被重置
    expect(settingsApi.getModelSettings).toHaveBeenCalledTimes(2);
  });

  it("编辑模型时回显名称、接口地址与模型名，密钥留空则省略 api_key", async () => {
    const model = makeModel({
      last_tested_at: "2026-12-24T00:01:00Z",
    });
    vi.mocked(settingsApi.getModelSettings).mockResolvedValue(makeSettings([model], model));
    const updated = makeModel({
      name: "改名模型",
      model: "my-model-2",
      last_tested_at: null,
    });
    vi.mocked(settingsApi.updateModelConfig).mockResolvedValue(updated);
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find(".model-config-card__meta").text()).toContain(
      "2026-12-24 08:01",
    );
    await wrapper
      .findAll(".model-config-card button")
      .find((button) => button.text() === "编辑")!
      .trigger("click");
    expect(wrapper.find("#model-config-form-title").text()).toBe("编辑模型配置");
    expect((wrapper.find("#model-config-name").element as HTMLInputElement).value).toBe(
      "主力模型",
    );
    expect((wrapper.find("#model-config-base").element as HTMLInputElement).value).toBe(
      "https://api.example.com/v1",
    );
    expect((wrapper.find("#model-config-model").element as HTMLInputElement).value).toBe(
      "my-model",
    );
    const keyInput = wrapper.find("#model-config-key");
    expect((keyInput.element as HTMLInputElement).value).toBe("");
    expect(keyInput.attributes("placeholder")).toBe("留空保持已保存密钥");
    expect(keyInput.attributes("type")).toBe("password");

    await wrapper.find("#model-config-name").setValue(" 改名模型 ");
    await wrapper.find("#model-config-model").setValue(" my-model-2 ");
    await wrapper.find(".model-config-form").trigger("submit");
    await flushPromises();
    expect(settingsApi.updateModelConfig).toHaveBeenCalledWith("model-1", {
      name: "改名模型",
      api_base: "https://api.example.com/v1",
      model: "my-model-2",
    });
    expect(wrapper.text()).toContain("已保存模型配置");

    // 填写新密钥时会提交 api_key
    await wrapper
      .findAll(".model-config-card button")
      .find((button) => button.text() === "编辑")!
      .trigger("click");
    await wrapper.find("#model-config-key").setValue("  sk-new-key  ");
    await wrapper.find(".model-config-form").trigger("submit");
    await flushPromises();
    expect(settingsApi.updateModelConfig).toHaveBeenLastCalledWith("model-1", {
      name: "主力模型",
      api_base: "https://api.example.com/v1",
      model: "my-model",
      api_key: "sk-new-key",
    });
  });

  it("保存失败展示后端错误并把字段标记为 aria-invalid", async () => {
    vi.mocked(settingsApi.getModelSettings).mockResolvedValue(makeSettings());
    vi.mocked(settingsApi.createModelConfig).mockRejectedValue(
      new ApiError(422, "MODEL_SETTINGS_INVALID", "接口地址必须使用 HTTPS"),
    );
    const wrapper = mountView();
    await flushPromises();
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "添加模型")!
      .trigger("click");
    await wrapper.find("#model-config-name").setValue("测试");
    await wrapper.find("#model-config-base").setValue("http://api.example.com");
    await wrapper.find("#model-config-model").setValue("m");
    await wrapper.find("#model-config-key").setValue("k");
    await wrapper.find(".model-config-form").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".model-config-form-card .form-notice").text()).toBe(
      "接口地址必须使用 HTTPS",
    );
    expect(wrapper.find("#model-config-base").attributes("aria-invalid")).toBe(
      "true",
    );
    expect(wrapper.find(".model-config-form").exists()).toBe(true);
  });

  it("测试连接成功显示耗时并刷新最近测试时间，失败显示原因", async () => {
    const model = makeModel();
    const tested = makeModel({ last_tested_at: "2026-12-24T00:02:00Z" });
    vi.mocked(settingsApi.getModelSettings)
      .mockResolvedValueOnce(makeSettings([model]))
      .mockResolvedValueOnce(makeSettings([tested]));
    vi.mocked(settingsApi.testModelConfig).mockResolvedValue({
      ok: true,
      message: "测试环境已完成配置校验",
      model: "my-model",
      latency_ms: 0,
    });
    const wrapper = mountView();
    await flushPromises();
    await wrapper
      .findAll(".model-config-card button")
      .find((button) => button.text() === "测试连接")!
      .trigger("click");
    await flushPromises();
    expect(settingsApi.testModelConfig).toHaveBeenCalledWith("model-1");
    expect(wrapper.find(".model-config-card").text()).toContain(
      "连接成功（模型 my-model，0 毫秒）",
    );
    expect(wrapper.find(".model-config-card__meta").text()).toContain(
      "2026-12-24 08:02",
    );

    vi.mocked(settingsApi.testModelConfig).mockResolvedValue({
      ok: false,
      message: "连接模型服务超时，请检查接口地址与网络",
    });
    await wrapper
      .findAll(".model-config-card button")
      .find((button) => button.text() === "测试连接")!
      .trigger("click");
    await flushPromises();
    expect(wrapper.find(".model-config-card .form-notice").text()).toBe(
      "连接模型服务超时，请检查接口地址与网络",
    );
  });

  it("用途分配可分别指向不同模型或恢复平台默认，失败时回滚下拉框", async () => {
    const first = makeModel({ id: "model-1", name: "主力模型", model: "model-a" });
    const second = makeModel({
      id: "model-2",
      name: "备用模型",
      model: "model-b",
      api_base: "https://api.example.com/v2",
    });
    vi.mocked(settingsApi.getModelSettings).mockResolvedValue(
      makeSettings([first, second], first, null),
    );
    vi.mocked(settingsApi.updateModelAssignment).mockImplementation(
      async (scope, modelId) => {
        const chosen = modelId === "model-2" ? second : null;
        return {
          scope,
          model_id: chosen?.id ?? null,
          model_name: chosen?.name ?? null,
          effective: chosen ? "custom" : "official",
          effective_model: chosen?.model ?? "deepseek-flash",
        };
      },
    );
    const wrapper = mountView();
    await flushPromises();

    const generation = wrapper.find("#model-assign-generation");
    expect((generation.element as HTMLSelectElement).value).toBe("model-1");
    expect(wrapper.find(".model-assignment-row").text()).toContain(
      "当前模型：自定义模型 主力模型（model-a）",
    );
    // 学习助手初始为平台默认，下拉为平台默认项
    const assistant = wrapper.find("#model-assign-assistant");
    expect((assistant.element as HTMLSelectElement).value).toBe("");

    await assistant.setValue("model-2");
    await flushPromises();
    expect(settingsApi.updateModelAssignment).toHaveBeenCalledWith(
      "assistant",
      "model-2",
    );
    expect(wrapper.text()).toContain("当前模型：自定义模型 备用模型（model-b）");
    expect(wrapper.findAll(".model-config-tag").map((tag) => tag.text())).toEqual([
      "题目生成",
      "学习助手",
    ]);

    // 恢复平台默认
    await wrapper.find("#model-assign-generation").setValue("");
    await flushPromises();
    expect(settingsApi.updateModelAssignment).toHaveBeenLastCalledWith(
      "generation",
      null,
    );
    expect(wrapper.text()).toContain("当前模型：平台默认模型 deepseek-flash");

    // 失败回滚到原选项
    vi.mocked(settingsApi.updateModelAssignment).mockRejectedValue(
      new ApiError(404, "MODEL_CONFIG_NOT_FOUND", "所选模型配置不存在"),
    );
    await wrapper.find("#model-assign-assistant").setValue("");
    await flushPromises();
    expect(
      (wrapper.find("#model-assign-assistant").element as HTMLSelectElement).value,
    ).toBe("model-2");
    expect(wrapper.find(".model-assignment-row .form-notice").text()).toBe(
      "所选模型配置不存在",
    );
  });

  it("删除模型需行内二次确认，删除后刷新并显示结果", async () => {
    const model = makeModel();
    vi.mocked(settingsApi.getModelSettings)
      .mockResolvedValueOnce(makeSettings([model], model))
      .mockResolvedValueOnce(makeSettings());
    vi.mocked(settingsApi.deleteModelConfig).mockResolvedValue();
    const wrapper = mountView();
    await flushPromises();

    await wrapper
      .findAll(".model-config-card button")
      .find((button) => button.text() === "删除")!
      .trigger("click");
    const confirm = wrapper.find(".model-config-confirm");
    expect(confirm.exists()).toBe(true);
    expect(confirm.text()).toContain("确认删除「主力模型」？");
    await confirm.findAll("button").find((b) => b.text() === "取消")!.trigger("click");
    expect(wrapper.find(".model-config-confirm").exists()).toBe(false);
    expect(settingsApi.deleteModelConfig).not.toHaveBeenCalled();

    await wrapper
      .findAll(".model-config-card button")
      .find((button) => button.text() === "删除")!
      .trigger("click");
    await wrapper.find(".model-config-confirm .secondary-action").trigger("click");
    await flushPromises();
    expect(settingsApi.deleteModelConfig).toHaveBeenCalledWith("model-1");
    expect(wrapper.text()).toContain("已删除模型配置「主力模型」");
    expect(wrapper.find(".model-library-empty").exists()).toBe(true);
    expect(wrapper.find(".model-library-count").text()).toBe("0 / 10");
  });

  it("达到数量上限时禁用添加并提示，加载失败可重试", async () => {
    const models = Array.from({ length: 10 }, (_, index) =>
      makeModel({
        id: `model-${index + 1}`,
        name: `模型 ${index + 1}`,
        model: `model-${index + 1}`,
      }),
    );
    vi.mocked(settingsApi.getModelSettings).mockResolvedValue(makeSettings(models));
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find(".model-library-count").text()).toBe("10 / 10");
    const add = wrapper
      .findAll("button")
      .find((button) => button.text() === "添加模型")!;
    expect(add.attributes("disabled")).toBeDefined();
    expect(wrapper.find(".model-library-limit").text()).toContain(
      "已达到 10 个模型配置上限",
    );
    wrapper.unmount();

    vi.mocked(settingsApi.getModelSettings).mockRejectedValueOnce(
      new Error("down"),
    );
    const failed = mountView();
    await flushPromises();
    expect(failed.find(".model-settings__load-error").text()).toContain(
      "模型设置加载失败",
    );
    vi.mocked(settingsApi.getModelSettings).mockResolvedValue(makeSettings());
    await failed
      .findAll("button")
      .find((button) => button.text() === "重新加载")!
      .trigger("click");
    await flushPromises();
    expect(failed.find(".model-library-empty").exists()).toBe(true);
  });
});
