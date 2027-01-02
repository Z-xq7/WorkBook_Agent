import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as assistantApi from "@/api/assistant";
import type {
  AssistantCardData,
  AssistantConversation,
  AssistantConversationDetail,
  AssistantMessage,
  AssistantToolCallRecord,
} from "@/api/assistant";
import { ApiError } from "@/api/http";
import * as modelSettingsApi from "@/api/modelSettings";
import { usePetStore } from "@/stores/pagePet";
import AssistantView from "./AssistantView.vue";

vi.mock("@/api/assistant", () => ({
  listConversations: vi.fn(),
  createConversation: vi.fn(),
  getConversation: vi.fn(),
  deleteConversation: vi.fn(),
  confirmToolCall: vi.fn(),
  streamAssistantMessage: vi.fn(),
  regenerateAssistantMessage: vi.fn(),
  uploadAssistantAttachment: vi.fn(),
  deleteAssistantAttachment: vi.fn(),
}));

vi.mock("@/api/modelSettings", () => ({
  getModelSettings: vi.fn(),
}));

const RouterLinkStub = {
  props: ["to"],
  template: "<a :data-to='typeof to === \"string\" ? to : \"\"'><slot /></a>",
};

function makeConversation(
  overrides: Partial<AssistantConversation> = {},
): AssistantConversation {
  return {
    id: "conv-1",
    title: "新会话",
    status: "active",
    turn_count: 0,
    max_turns: 5,
    tokens_in: 0,
    tokens_out: 0,
    cost_yuan: 0,
    created_at: "2026-12-24T00:00:00Z",
    updated_at: "2026-12-24T00:00:00Z",
    ended_at: null,
    ...overrides,
  };
}

function makeToolCall(
  card: AssistantCardData,
  overrides: Partial<AssistantToolCallRecord> = {},
): AssistantToolCallRecord {
  return {
    id: "call-1",
    tool_call_id: "call-1",
    seq: 1,
    tool: "generate_exercise",
    tool_name: "generate_exercise",
    args: {},
    status: "awaiting_confirm",
    refusal_reason: null,
    card,
    result_summary: null,
    error_message: null,
    latency_ms: null,
    cost_yuan: 0,
    created_at: "2026-12-24T00:00:00Z",
    confirmed_at: null,
    ...overrides,
  };
}

function makeMessage(
  overrides: Partial<AssistantMessage> = {},
): AssistantMessage {
  return {
    id: "msg-1",
    seq: 1,
    role: "assistant",
    content: "",
    created_at: "2026-12-24T00:00:00Z",
    tool_calls: [],
    ...overrides,
  };
}

function makeDetail(
  conversation: AssistantConversation,
  messages: AssistantMessage[] = [],
): AssistantConversationDetail {
  return { ...conversation, messages };
}

const confirmCard: AssistantCardData = {
  type: "confirm",
  status: "awaiting_confirm",
  title: "生成 8 道练习题",
  detail: ["课程：Python 程序设计", "题量：8 题"],
  estimate: {
    duration: "约 10—30 秒",
    model_source: "official",
    model: "deepseek-flash",
    model_label: "平台默认模型 deepseek-flash",
  },
};

function mountView() {
  return mount(AssistantView, {
    global: { stubs: { RouterLink: RouterLinkStub } },
  });
}

function okModelSettings(assistantModel = "assistant-model") {
  return {
    models: [
      {
        id: "model-1",
        name: "助手模型",
        api_base: "https://api.example.com/v1",
        model: assistantModel,
        api_key_configured: true,
        last_tested_at: null,
        updated_at: "2026-12-24T00:00:00Z",
      },
    ],
    limit: 10,
    defaults: { generation: "deepseek-flash", assistant: "deepseek-flash" },
    assignments: {
      generation: {
        scope: "generation" as const,
        model_id: null,
        model_name: null,
        effective: "official" as const,
        effective_model: "deepseek-flash",
      },
      assistant: {
        scope: "assistant" as const,
        model_id: "model-1",
        model_name: "助手模型",
        effective: "custom" as const,
        effective_model: assistantModel,
      },
    },
  };
}

beforeEach(() => {
  window.localStorage.clear();
});

describe("AssistantView", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue(
      okModelSettings(),
    );
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      size: 20,
    });
  });

  it("空态展示快捷提问且不重复显示模型说明，点击示例只填入输入框", async () => {
    vi.mocked(assistantApi.createConversation).mockResolvedValue(
      makeConversation({ id: "conv-new" }),
    );
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find(".assistant-model-line").exists()).toBe(false);
    expect(wrapper.find(".assistant-head").exists()).toBe(false);
    const title = wrapper.find(".assistant-sidebar .assistant-title");
    expect(title.text()).toBe("学习助手");
    expect(title.attributes("id")).toBe("assistant-title");
    expect(wrapper.find(".assistant-mobile-title").text()).toBe("学习助手");
    expect(wrapper.text()).toContain("可以这样问");
    expect(wrapper.text()).toContain("还没有会话");
    expect(wrapper.text()).not.toMatch(/费用|价格|付费|免费|余额/);
    const textarea = wrapper.find("#assistant-input");
    await wrapper
      .findAll(".assistant-suggestion")
      .find((button) => button.text() === "查一下我的学情")!
      .trigger("click");
    expect((textarea.element as HTMLTextAreaElement).value).toBe("查一下我的学情");
    expect(assistantApi.streamAssistantMessage).not.toHaveBeenCalled();

    await wrapper.find(".assistant-new-btn").trigger("click");
    await flushPromises();
    expect(assistantApi.createConversation).toHaveBeenCalledTimes(1);
    expect(wrapper.find(".assistant-chat__title-wrap h2").text()).toBe("新会话");
    expect(wrapper.text()).toContain("第 0 / 5 轮");
  });

  it("加载最近会话与详情，流式追加回答并在 done 后刷新轮次与模型来源", async () => {
    const conversation = makeConversation({
      id: "conv-1",
      title: "查一下我的学情",
      turn_count: 0,
    });
    const initial = makeDetail(conversation, [
      makeMessage({ id: "m0", seq: 1, role: "user", content: "你好" }),
      makeMessage({ id: "m1", seq: 2, role: "assistant", content: "你好，请提问" }),
    ]);
    let releaseStream: (() => void) | undefined;
    let seenOptions: assistantApi.StreamAssistantMessageOptions | undefined;
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValueOnce(initial);
    vi.mocked(assistantApi.streamAssistantMessage).mockImplementation(
      async (_conversationId, _content, options) => {
        seenOptions = options;
        options.onEvent({
          type: "tool_call",
          data: {
            tool_call_id: "call-1",
            tool: "query_learning_state",
            status: "succeeded",
            args: {},
            card: {
              type: "learning_state",
              sections: ["statistics"],
              statistics: {
                submitted_exercise_count: 1,
                answered_count: 2,
                correct_rate: 0.5,
                active_wrong_count: 1,
                recent_30d_answer_count: 2,
              },
            },
            error_message: null,
          },
        });
        options.onEvent({
          type: "message_delta",
          data: {
            conversation_id: "conv-1",
            message_id: "m4",
            delta: "正在整理学情",
          },
        });
        await new Promise<void>((resolve) => {
          releaseStream = resolve;
        });
        options.onEvent({
          type: "message_delta",
          data: {
            conversation_id: "conv-1",
            message_id: "m4",
            delta: "，已完成。",
          },
        });
        options.onEvent({
          type: "done",
          data: {
            conversation_id: "conv-1",
            message_id: "m4",
            turn: 1,
            max_turns: 5,
            status: "active",
            tokens_in: 30,
            tokens_out: 10,
            cost_yuan: 0.001,
            model_source: "official",
            model: "deepseek-flash",
            degraded: false,
            fallback: false,
          },
        });
      },
    );
    const updatedConversation = {
      ...conversation,
      turn_count: 1,
      tokens_in: 30,
      tokens_out: 10,
    };
    const updatedDetail = makeDetail(updatedConversation, [
      ...initial.messages,
      makeMessage({ id: "m3", seq: 3, role: "user", content: "查一下我的学情" }),
      makeMessage({
        id: "m4",
        seq: 4,
        role: "assistant",
        content: "正在整理学情，已完成。",
        tool_calls: [
          makeToolCall(
            {
              type: "learning_state",
              sections: ["statistics"],
              statistics: {
                submitted_exercise_count: 1,
                answered_count: 2,
                correct_rate: 0.5,
                active_wrong_count: 1,
                recent_30d_answer_count: 2,
              },
            },
            { status: "succeeded", tool: "query_learning_state" },
          ),
        ],
      }),
    ]);
    vi.mocked(assistantApi.getConversation).mockResolvedValueOnce(updatedDetail);
    vi.mocked(assistantApi.listConversations)
      .mockResolvedValueOnce({
        items: [conversation],
        total: 1,
        page: 1,
        size: 20,
      })
      .mockResolvedValue({
        items: [updatedConversation],
        total: 1,
        page: 1,
        size: 20,
      });

    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.text()).toContain("你好，请提问");
    expect(wrapper.text()).toContain("第 0 / 5 轮");

    await wrapper.find("#assistant-input").setValue("查一下我的学情");
    await wrapper.find(".assistant-send").trigger("click");
    await vi.waitFor(() =>
      expect(assistantApi.streamAssistantMessage).toHaveBeenCalledTimes(1),
    );
    expect(assistantApi.streamAssistantMessage).toHaveBeenCalledWith(
      "conv-1",
      "查一下我的学情",
      expect.any(Object),
    );
    // 流式过程中显示临时回答与工具卡，发送按钮替换为停止生成按钮
    expect(wrapper.text()).toContain("正在整理学情");
    expect(wrapper.text()).toContain("已提交练习1 次");
    const stopButton = wrapper.find(".assistant-stop");
    expect(stopButton.attributes("aria-label")).toBe("停止生成");
    expect(stopButton.attributes("title")).toBe("停止生成");
    expect(stopButton.find("svg").exists()).toBe(true);
    expect(stopButton.text()).toBe("");
    expect(wrapper.find("#assistant-input").element).toHaveProperty("value", "");
    expect(wrapper.find(".assistant-send").exists()).toBe(false);
    expect(wrapper.find(".assistant-thinking").exists()).toBe(false);

    releaseStream?.();
    await flushPromises();
    expect(seenOptions?.onEvent).toBeTypeOf("function");
    expect(wrapper.text()).toContain("正在整理学情，已完成。");
    expect(wrapper.text()).toContain("第 1 / 5 轮");
    // 工具卡片排在 AI 回复之后、复制/重新生成操作条之前。
    const lastTurn = wrapper.findAll(".assistant-turn-content").at(-1)!;
    const html = lastTurn.html();
    expect(html.indexOf("assistant-cards")).toBeGreaterThan(-1);
    expect(html.indexOf("assistant-cards")).toBeLessThan(
      html.indexOf("assistant-msg-actions"),
    );
    expect(wrapper.find("#assistant-input").element).toHaveProperty("value", "");
    expect(wrapper.find(".assistant-send").text()).toBe("发送");
    expect(assistantApi.getConversation).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).not.toContain("0.001");
  });

  it("发送失败时用 alert 显示错误并保留输入", async () => {
    const conversation = makeConversation({ id: "conv-1", title: "已有会话" });
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(conversation),
    );
    let rejectStream: ((reason?: unknown) => void) | undefined;
    vi.mocked(assistantApi.streamAssistantMessage).mockImplementation(
      () =>
        new Promise<void>((_resolve, reject) => {
          rejectStream = reject;
        }),
    );
    const wrapper = mountView();
    await flushPromises();
    await wrapper.find("#assistant-input").setValue("帮我找一下循环的题");
    await wrapper.find(".assistant-send").trigger("click");
    await flushPromises();
    // 点击发送即清空输入框，首包前失败时恢复草稿供重试。
    expect(wrapper.find("#assistant-input").element).toHaveProperty("value", "");
    rejectStream?.(
      new ApiError(503, "LLM_TEMPORARY_FAILURE", "模型服务暂时不可用，请稍后重试"),
    );
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "模型服务暂时不可用，请稍后重试",
    );
    expect(wrapper.find("#assistant-input").element).toHaveProperty(
      "value",
      "帮我找一下循环的题",
    );
    expect(wrapper.find(".assistant-send").attributes("disabled")).toBeUndefined();
  });

  it("发送卡片可确认并在执行中禁用按钮，完成后展示任务结果", async () => {
    const conversation = makeConversation({ id: "conv-1", title: "生成练习" });
    const detail = makeDetail(conversation, [
      makeMessage({
        id: "m1",
        seq: 1,
        role: "assistant",
        content: "请确认是否执行“生成 8 道练习题”。",
        tool_calls: [makeToolCall(confirmCard)],
      }),
    ]);
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(detail);
    let resolveConfirm: ((record: AssistantToolCallRecord) => void) | undefined;
    vi.mocked(assistantApi.confirmToolCall).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveConfirm = resolve;
        }),
    );
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.text()).toContain("等待确认");
    expect(wrapper.text()).toContain("生成 8 道练习题");

    await wrapper.find(".assistant-confirm-btn").trigger("click");
    await vi.waitFor(() =>
      expect(assistantApi.confirmToolCall).toHaveBeenCalledWith("call-1", true),
    );
    expect(wrapper.find(".assistant-confirm-btn").text()).toBe("正在执行…");
    expect(wrapper.find(".assistant-confirm-btn").attributes("disabled")).toBeDefined();
    expect(wrapper.find(".assistant-cancel-btn").attributes("disabled")).toBeDefined();

    resolveConfirm?.(
      makeToolCall(
        {
          type: "generation_task",
          status: "succeeded",
          task_id: "t-1",
          exercise_id: "e-1",
          task_status: "pending",
          item_count: 8,
          model_source: "official",
          model: "deepseek-flash",
          progress_url: "/generate?task=t-1",
          exercise_url: "/exercises/e-1",
        },
        { status: "succeeded", confirmed_at: "2026-12-24T00:01:00Z" },
      ),
    );
    await flushPromises();
    expect(wrapper.text()).toContain("已创建生成任务");
    expect(wrapper.find("a[data-to='/generate?task=t-1']").exists()).toBe(true);
    expect(wrapper.find(".assistant-confirm-btn").exists()).toBe(false);
  });

  it("取消确认后展示已取消结果", async () => {
    const conversation = makeConversation({ id: "conv-1", title: "取消练习" });
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(conversation, [
        makeMessage({
          id: "m1",
          seq: 1,
          role: "assistant",
          content: "请确认",
          tool_calls: [makeToolCall(confirmCard)],
        }),
      ]),
    );
    vi.mocked(assistantApi.confirmToolCall).mockResolvedValue(
      makeToolCall(
        { type: "result", status: "rejected", message: "已取消本次操作" },
        { status: "rejected", confirmed_at: "2026-12-24T00:01:00Z" },
      ),
    );
    const wrapper = mountView();
    await flushPromises();
    await wrapper.find(".assistant-cancel-btn").trigger("click");
    await flushPromises();
    expect(assistantApi.confirmToolCall).toHaveBeenCalledWith("call-1", false);
    expect(wrapper.text()).toContain("已取消本次操作");
  });

  it("删除会话需要行内二次确认，删除当前会话后选中下一条", async () => {
    const first = makeConversation({ id: "conv-1", title: "第一个会话" });
    const second = makeConversation({ id: "conv-2", title: "第二个会话" });
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [first, second],
      total: 2,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation)
      .mockResolvedValueOnce(makeDetail(first))
      .mockResolvedValueOnce(makeDetail(second));
    vi.mocked(assistantApi.deleteConversation).mockResolvedValue();
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find(".assistant-chat__title-wrap h2").text()).toBe("第一个会话");

    await wrapper.find(".assistant-conv-delete").trigger("click");
    expect(assistantApi.deleteConversation).not.toHaveBeenCalled();
    const confirmButton = wrapper
      .findAll(".assistant-conv-side button")
      .find((button) => button.text() === "确认删除")!;
    await confirmButton.trigger("click");
    await flushPromises();
    expect(assistantApi.deleteConversation).toHaveBeenCalledWith("conv-1");
    expect(assistantApi.getConversation).toHaveBeenLastCalledWith("conv-2");
    expect(wrapper.find(".assistant-chat__title-wrap h2").text()).toBe("第二个会话");
    expect(wrapper.findAll(".assistant-conv-item")).toHaveLength(1);
  });

  it("会话达到轮次上限后禁用输入并提示新建任务", async () => {
    const ended = makeConversation({
      id: "conv-1",
      title: "已结束会话",
      status: "ended",
      turn_count: 5,
      ended_at: "2026-12-24T00:05:00Z",
    });
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [ended],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(ended, [
        makeMessage({ id: "m1", seq: 1, role: "assistant", content: "历史回答" }),
      ]),
    );
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.text()).toContain("本轮会话已达 5 轮上限，请新建任务继续。");
    expect(wrapper.text()).toContain("第 5 / 5 轮");
    expect(wrapper.find(".assistant-turn-limit").exists()).toBe(false);
    expect(wrapper.find("#assistant-input").attributes("disabled")).toBeDefined();
    expect(wrapper.find(".assistant-send").attributes("disabled")).toBeDefined();
    expect(wrapper.text()).toContain("历史回答");
  });

  it("接近轮次上限时提示剩余轮数，结束态不再显示接近提示", async () => {
    const active = makeConversation({
      id: "conv-1",
      title: "接近上限",
      status: "active",
      turn_count: 2,
      max_turns: 5,
    });
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [active],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(active, []),
    );
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find(".assistant-turn-limit").text()).toBe(
      "接近本轮会话上限（还可提问 3 轮），需要更多内容可新建任务。",
    );
    expect(wrapper.find("#assistant-input").attributes("disabled")).toBeUndefined();
    wrapper.unmount();

    const mid = makeConversation({
      id: "conv-2",
      title: "轮次充足",
      status: "active",
      turn_count: 1,
      max_turns: 5,
    });
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [mid],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(mid, []),
    );
    const second = mountView();
    await flushPromises();
    expect(second.find(".assistant-turn-limit").exists()).toBe(false);
    second.unmount();
  });

  it("新建会话达到每日上限时展示 alert 错误", async () => {
    vi.mocked(assistantApi.createConversation).mockRejectedValue(
      new ApiError(429, "ASSISTANT_DAILY_LIMIT_REACHED", "今日新建会话数已达上限，请明天再试"),
    );
    const wrapper = mountView();
    await flushPromises();
    await wrapper.find(".assistant-new-btn").trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "今日新建会话数已达上限，请明天再试",
    );
  });
});

describe("AssistantView 能力说明与学习计划入口", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue(
      okModelSettings(),
    );
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      size: 20,
    });
  });

  it("快捷提问覆盖学习计划能力并可填入输入框", async () => {
    const wrapper = mountView();
    await flushPromises();
    const labels = wrapper.findAll(".assistant-suggestion").map((item) => item.text());
    expect(labels).toContain("查一下我的学情");
    expect(labels).toContain("制定一周学习计划");
    expect(labels).toHaveLength(4);
    expect(labels).toContain("帮我找一下循环的题");
    const suggestion = wrapper
      .findAll(".assistant-suggestion")
      .find((button) => button.text() === "制定一周学习计划");
    expect(suggestion).toBeDefined();
    await suggestion!.trigger("click");
    expect(
      (wrapper.find("#assistant-input").element as HTMLTextAreaElement).value,
    ).toBe("帮我制定一周学习计划");
    expect(assistantApi.streamAssistantMessage).not.toHaveBeenCalled();
  });

  it("助手消息按 Markdown 渲染，用户消息保持纯文本", async () => {
    const conversation = makeConversation({ id: "conv-md", title: "你可以帮我做什么" });
    const initial = makeDetail(conversation, [
      makeMessage({ id: "u1", seq: 1, role: "user", content: "**这是用户原文**" }),
      makeMessage({
        id: "a1",
        seq: 2,
        role: "assistant",
        content:
          "## 我可以帮你\n\n- **查询学习情况**：看薄弱考点\n- 导出 `pdf` 练习册\n\n```python\nprint(1)\n```",
      }),
    ]);
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(initial);
    const wrapper = mountView();
    await flushPromises();

    const userBubble = wrapper.find(".assistant-bubble--user");
    expect(userBubble.text()).toBe("**这是用户原文**");
    expect(userBubble.find("strong").exists()).toBe(false);

    const assistantMd = wrapper.find(".assistant-md");
    expect(assistantMd.exists()).toBe(true);
    expect(assistantMd.find("h2").text()).toBe("我可以帮你");
    expect(assistantMd.find("ul li strong").text()).toBe("查询学习情况");
    expect(assistantMd.find("pre.md-code code").text()).toBe("print(1)");
    expect(assistantMd.text()).not.toContain("## 我可以帮你");
    expect(assistantMd.text()).not.toContain("**查询学习情况**");
  });

  it("流式回答同样按 Markdown 渲染", async () => {
    const conversation = makeConversation({ id: "conv-stream", title: "新会话" });
    const initial = makeDetail(conversation, []);
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(initial);
    let releaseStream: (() => void) | undefined;
    vi.mocked(assistantApi.streamAssistantMessage).mockImplementation(
      async (_conversationId, _content, options) => {
        options.onEvent({
          type: "message_delta",
          data: {
            conversation_id: "conv-stream",
            message_id: "m-live",
            delta: "## 实时标题\n\n- **实时重点**",
          },
        });
        await new Promise<void>((resolve) => {
          releaseStream = resolve;
        });
      },
    );
    const wrapper = mountView();
    await flushPromises();
    await wrapper.find("#assistant-input").setValue("你可以帮我做什么");
    await wrapper.find(".assistant-send").trigger("click");
    await flushPromises();

    expect(wrapper.find(".assistant-md h2").text()).toBe("实时标题");
    expect(wrapper.find(".assistant-md li strong").text()).toBe("实时重点");
    releaseStream?.();
    await flushPromises();
  });
});

describe("AssistantView 输入区附件与模型选择", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.localStorage.clear();
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue(
      okModelSettings(),
    );
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      size: 20,
    });
  });

  function seedConversation() {
    const conversation = makeConversation({ id: "conv-1", title: "继续讨论" });
    const detail = makeDetail(conversation, [
      makeMessage({ id: "m1", seq: 1, role: "assistant", content: "你好" }),
    ]);
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(detail);
    return detail;
  }

  const uploadedAttachment = {
    id: "att-1",
    filename: "loops.txt",
    media_type: "text/plain",
    file_size: 2048,
    char_count: 16,
    preview: "for 循环",
  };

  it("新建任务按钮带图标且位于历史会话标题上方，标题与按钮留有间距", async () => {
    const wrapper = mountView();
    await flushPromises();
    const sidebar = wrapper.find(".assistant-sidebar");
    const html = sidebar.html();
    const button = sidebar.find(".assistant-new-btn");
    expect(button.text()).toBe("新建任务");
    expect(button.find(".assistant-new-btn__icon").exists()).toBe(true);
    expect(sidebar.find(".assistant-sidebar__head h2").text()).toBe("历史会话");
    expect(html.indexOf("assistant-new-btn")).toBeLessThan(
      html.indexOf("assistant-sidebar__head"),
    );
  });

  it("输入区包含附件按钮与模型选择器，无自定义模型时只显示平台默认", async () => {
    const base = okModelSettings();
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue({
      ...base,
      models: [],
      assignments: {
        ...base.assignments,
        assistant: {
          scope: "assistant" as const,
          model_id: null,
          model_name: null,
          effective: "official" as const,
          effective_model: "deepseek-flash",
        },
      },
    });
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find(".assistant-attach-btn").attributes("aria-label")).toBe(
      "添加文件",
    );
    expect(
      wrapper.find('input[type="file"]').attributes("accept"),
    ).toContain(".pdf");
    expect(wrapper.find(".assistant-model-btn").text()).toContain("deepseek-flash");
    await wrapper.find(".assistant-model-btn").trigger("click");
    const options = wrapper.findAll(".assistant-model-option");
    expect(options).toHaveLength(1);
    expect(options[0]!.text()).toContain("平台默认");
    expect(wrapper.find(".assistant-model-menu__foot").text()).toContain(
      "配置自定义模型",
    );
  });

  it("选择模型后发送消息会携带 model_source", async () => {
    seedConversation();
    vi.mocked(assistantApi.streamAssistantMessage).mockImplementation(
      async (_conversationId, _content, options) => {
        options.onEvent({
          type: "done",
          data: {
            conversation_id: "conv-1",
            message_id: "m2",
            turn: 1,
            max_turns: 5,
            status: "active",
            tokens_in: 1,
            tokens_out: 1,
            cost_yuan: 0,
            model_source: "official",
            model: "deepseek-flash",
            degraded: false,
            fallback: false,
          },
        });
      },
    );
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find(".assistant-model-btn").text()).toContain("assistant-model");
    await wrapper.find(".assistant-model-btn").trigger("click");
    const options = wrapper.findAll(".assistant-model-option");
    expect(options.map((item) => item.text())).toEqual([
      "deepseek-flash平台默认",
      "assistant-model自定义模型",
    ]);
    await options[0]!.trigger("click");
    expect(wrapper.find(".assistant-model-btn").text()).toContain("deepseek-flash");

    await wrapper.find("#assistant-input").setValue("请用平台默认模型回答");
    await wrapper.find(".assistant-send").trigger("click");
    await flushPromises();
    expect(assistantApi.streamAssistantMessage).toHaveBeenCalledWith(
      "conv-1",
      "请用平台默认模型回答",
      expect.objectContaining({ modelSource: "official", attachmentIds: [] }),
    );
  });

  it("上传附件后展示文件条，发送时携带 attachment_ids 并在成功后清空", async () => {
    seedConversation();
    vi.mocked(assistantApi.uploadAssistantAttachment).mockResolvedValue(
      uploadedAttachment,
    );
    vi.mocked(assistantApi.streamAssistantMessage).mockImplementation(
      async (_conversationId, _content, options) => {
        options.onEvent({
          type: "done",
          data: {
            conversation_id: "conv-1",
            message_id: "m2",
            turn: 1,
            max_turns: 5,
            status: "active",
            tokens_in: 1,
            tokens_out: 1,
            cost_yuan: 0,
            model_source: "custom",
            model: "assistant-model",
            degraded: false,
            fallback: false,
          },
        });
      },
    );
    const wrapper = mountView();
    await flushPromises();
    const input = wrapper.find('input[type="file"]');
    const file = new File(["for 循环"], "loops.txt", { type: "text/plain" });
    Object.defineProperty(input.element, "files", {
      configurable: true,
      value: [file],
    });
    await input.trigger("change");
    await flushPromises();
    expect(assistantApi.uploadAssistantAttachment).toHaveBeenCalledWith(file);
    expect(wrapper.find(".assistant-attachment__name").text()).toBe("loops.txt");
    expect(wrapper.find(".assistant-attachment__meta").text()).toBe("2 KB");

    await wrapper.find("#assistant-input").setValue("请结合附件回答");
    await wrapper.find(".assistant-send").trigger("click");
    await flushPromises();
    expect(assistantApi.streamAssistantMessage).toHaveBeenCalledWith(
      "conv-1",
      "请结合附件回答",
      expect.objectContaining({ attachmentIds: ["att-1"] }),
    );
    expect(wrapper.find(".assistant-attachment").exists()).toBe(false);
  });

  it("移除附件调用删除接口，不支持的格式保留提示且不上传", async () => {
    seedConversation();
    vi.mocked(assistantApi.uploadAssistantAttachment).mockResolvedValue(
      uploadedAttachment,
    );
    vi.mocked(assistantApi.deleteAssistantAttachment).mockResolvedValue(undefined);
    const wrapper = mountView();
    await flushPromises();

    const badInput = wrapper.find('input[type="file"]');
    Object.defineProperty(badInput.element, "files", {
      configurable: true,
      value: [new File(["x"], "slides.pptx", { type: "application/octet-stream" })],
    });
    await badInput.trigger("change");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("格式不支持");
    expect(assistantApi.uploadAssistantAttachment).not.toHaveBeenCalled();

    Object.defineProperty(badInput.element, "files", {
      configurable: true,
      value: [new File(["for 循环"], "loops.txt", { type: "text/plain" })],
    });
    await badInput.trigger("change");
    await flushPromises();
    expect(wrapper.find(".assistant-attachment").exists()).toBe(true);
    await wrapper.find(".assistant-attachment__remove").trigger("click");
    await flushPromises();
    expect(assistantApi.deleteAssistantAttachment).toHaveBeenCalledWith("att-1");
    expect(wrapper.find(".assistant-attachment").exists()).toBe(false);
  });

  it("已保存的用户消息展示附件文件条", async () => {
    const conversation = makeConversation({ id: "conv-1", title: "带附件" });
    const detail = makeDetail(conversation, [
      makeMessage({
        id: "u1",
        seq: 1,
        role: "user",
        content: "请参考附件",
        attachments: [uploadedAttachment],
      }),
      makeMessage({ id: "a1", seq: 2, role: "assistant", content: "好的" }),
    ]);
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(detail);
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find(".assistant-bubble__file").text()).toContain("loops.txt");
  });
});


describe("AssistantView 轻量会话列表与搜索", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.localStorage.clear();
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue(okModelSettings());
  });

  it("会话超过一屏时才显示搜索框，并按标题过滤", async () => {
    const many = Array.from({ length: 9 }, (_, index) =>
      makeConversation({
        id: `conv-${index}`,
        title: index === 4 ? "循环结构专题" : `会话 ${index}`,
      }),
    );
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: many,
      total: many.length,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(many[0]!),
    );
    const wrapper = mountView();
    await flushPromises();
    const search = wrapper.find(".assistant-conv-search input");
    expect(search.exists()).toBe(true);
    expect(wrapper.findAll(".assistant-conv-item")).toHaveLength(9);
    await search.setValue("循环");
    const items = wrapper.findAll(".assistant-conv-item");
    expect(items).toHaveLength(1);
    expect(items[0]!.text()).toContain("循环结构专题");
    await search.setValue("不存在");
    expect(wrapper.find(".assistant-sidebar__empty").text()).toContain("没有匹配的会话");
    wrapper.unmount();
  });

  it("会话少于等于 8 条时不显示搜索框，状态用圆点与读屏文案表达", async () => {
    const few = [
      makeConversation({ id: "conv-a", title: "会话 A", status: "active" }),
      makeConversation({ id: "conv-b", title: "会话 B", status: "ended" }),
    ];
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: few,
      total: few.length,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(makeDetail(few[0]!));
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find(".assistant-conv-search").exists()).toBe(false);
    const dots = wrapper.findAll(".assistant-conv-dot");
    expect(dots).toHaveLength(2);
    expect(dots[1]!.classes()).toContain("assistant-conv-dot--ended");
    expect(wrapper.findAll(".assistant-conv-side .tag")).toHaveLength(0);
    expect(wrapper.text()).toContain("进行中");
    wrapper.unmount();
  });
});


describe("学习助手回到最新按钮", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue(
      okModelSettings(),
    );
  });

  it("只要滚动离开底部就显示回到最新，回到阈值内后隐藏", async () => {
    const conversation = makeConversation({ id: "conv-scroll", title: "长会话" });
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(conversation, [
        makeMessage({ id: "m1", seq: 1, role: "user", content: "你好" }),
        makeMessage({ id: "m2", seq: 2, role: "assistant", content: "你好，请提问" }),
      ]),
    );
    const wrapper = mountView();
    await flushPromises();

    const log = wrapper.get(".assistant-messages");
    let scrollTop = 100;
    Object.defineProperty(log.element, "scrollHeight", { value: 1200, configurable: true });
    Object.defineProperty(log.element, "clientHeight", { value: 300, configurable: true });
    Object.defineProperty(log.element, "scrollTop", {
      get: () => scrollTop,
      set: (value: number) => {
        scrollTop = value;
      },
      configurable: true,
    });
    await log.trigger("scroll");
    expect(wrapper.find(".assistant-jump-latest").exists()).toBe(true);
    expect(wrapper.find(".assistant-jump-latest").text()).toBe("回到最新 ↓");

    scrollTop = 895;
    await log.trigger("scroll");
    expect(wrapper.find(".assistant-jump-latest").exists()).toBe(false);
    wrapper.unmount();
  });
});


describe("AssistantView 流式交互", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    window.localStorage.clear();
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue(
      okModelSettings(),
    );
  });

  it("流式过程中先显示阶段文案，再逐段展示回答", async () => {
    const conversation = makeConversation({ id: "conv-1", title: "阶段" });
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(conversation, []),
    );
    let release: (() => void) | undefined;
    let seenOnEvent: ((event: unknown) => void) | undefined;
    vi.mocked(assistantApi.streamAssistantMessage).mockImplementation(
      async (_id, _content, options) => {
        seenOnEvent = options.onEvent as (event: unknown) => void;
        options.onEvent({
          type: "stage",
          data: { stage: "understanding", label: "正在理解问题" },
        });
        await new Promise<void>((resolve) => {
          release = resolve;
        });
      },
    );
    const wrapper = mountView();
    await flushPromises();
    await wrapper.find("#assistant-input").setValue("解释 for 循环");
    await wrapper.find(".assistant-send").trigger("click");
    await flushPromises();

    expect(wrapper.find(".assistant-thinking").text()).toBe("正在理解问题");
    seenOnEvent?.({
      type: "stage",
      data: { stage: "composing", label: "正在整理回答" },
    });
    await flushPromises();
    expect(wrapper.find(".assistant-thinking").text()).toBe("正在整理回答");
    seenOnEvent?.({
      type: "message_delta",
      data: { conversation_id: "conv-1", message_id: "m-new", delta: "第一段" },
    });
    await flushPromises();
    expect(wrapper.find(".assistant-thinking").exists()).toBe(false);
    expect(wrapper.find(".assistant-bubble--assistant").text()).toContain("第一段");
    release?.();
    await flushPromises();
  });

  it("停止生成后保留已生成内容并显示已停止标记", async () => {
    const conversation = makeConversation({ id: "conv-1", title: "停止" });
    const interruptedDetail = makeDetail(conversation, [
      makeMessage({ id: "u1", seq: 1, role: "user", content: "你可以帮我做什么" }),
      makeMessage({
        id: "a1",
        seq: 2,
        role: "assistant",
        content: "## 我可以帮你",
        status: "stopped",
      }),
    ]);
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation)
      .mockResolvedValueOnce(makeDetail(conversation, []))
      .mockResolvedValue(interruptedDetail);
    vi.mocked(assistantApi.streamAssistantMessage).mockImplementation(
      async (_id, _content, options) => {
        options.onEvent({
          type: "message_delta",
          data: { conversation_id: "conv-1", message_id: "a1", delta: "## 我可以帮你" },
        });
        await new Promise<void>((_resolve, reject) => {
          options.signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        });
      },
    );
    const wrapper = mountView();
    await flushPromises();
    await wrapper.find("#assistant-input").setValue("你可以帮我做什么");
    await wrapper.find(".assistant-send").trigger("click");
    await flushPromises();

    expect(wrapper.find(".assistant-bubble--assistant").text()).toContain("我可以帮你");
    await wrapper.find(".assistant-stop").trigger("click");
    await flushPromises();

    expect(wrapper.find(".assistant-stop").exists()).toBe(false);
    expect(wrapper.find(".assistant-send").exists()).toBe(true);
    expect(wrapper.find(".assistant-msg-note--stopped").text()).toBe(
      "已停止生成，内容已保留",
    );
    expect(wrapper.find(".assistant-md h2").text()).toBe("我可以帮你");
    expect(assistantApi.getConversation).toHaveBeenCalledTimes(2);
  });

  it("助手回答常显图标操作并标注模型与回复时间", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-24T01:30:00Z"));
    try {
      const conversation = makeConversation({ id: "conv-1", title: "元信息" });
      vi.mocked(assistantApi.listConversations).mockResolvedValue({
        items: [conversation],
        total: 1,
        page: 1,
        size: 20,
      });
      vi.mocked(assistantApi.getConversation).mockResolvedValue(
        makeDetail(conversation, [
          makeMessage({ id: "u1", seq: 1, role: "user", content: "你好" }),
          makeMessage({
            id: "a1",
            seq: 2,
            role: "assistant",
            content: "第一条回答",
            model: "deepseek-flash",
            created_at: "2026-12-24T00:30:00Z",
          }),
          makeMessage({
            id: "a2",
            seq: 3,
            role: "assistant",
            content: "昨天的回答",
            model: null,
            created_at: "2026-12-23T12:05:00Z",
          }),
        ]),
      );
      const wrapper = mountView();
      await flushPromises();
      const actions = wrapper.findAll(".assistant-msg-actions");
      expect(actions).toHaveLength(2);
      expect(actions[0]!.findAll(".assistant-msg-action")).toHaveLength(1);
      expect(actions[1]!.findAll(".assistant-msg-action")).toHaveLength(2);
      const copy = actions[0]!.findAll(".assistant-msg-action")[0]!;
      expect(copy.find("svg").exists()).toBe(true);
      expect(copy.attributes("aria-label")).toBe("复制回答");
      const meta0 = actions[0]!.find(".assistant-msg-meta");
      expect(actions[0]!.find(".assistant-msg-actions__buttons .assistant-msg-meta").exists()).toBe(true);
      expect(meta0.find(".assistant-msg-meta__model").text()).toBe("deepseek-flash");
      expect(meta0.find(".assistant-msg-meta__time").text()).toBe("08:30");
      expect(meta0.text()).not.toContain("·");
      const meta1 = actions[1]!.find(".assistant-msg-meta");
      expect(meta1.find(".assistant-msg-meta__model").exists()).toBe(false);
      expect(meta1.find(".assistant-msg-meta__time").text()).toBe("12-23 20:05");
    } finally {
      vi.useRealTimers();
    }
  });

  it("复制回答会写入剪贴板并短暂显示已复制", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });
    const conversation = makeConversation({ id: "conv-1", title: "复制" });
    const content = "## 标题\n\n- 第一条";
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(conversation, [
        makeMessage({ id: "a1", seq: 1, role: "assistant", content }),
      ]),
    );
    const wrapper = mountView();
    await flushPromises();
    const copyButton = wrapper.findAll(".assistant-msg-action")[0]!;
    expect(copyButton.text()).toBe("复制");
    await copyButton.trigger("click");
    await flushPromises();
    expect(writeText).toHaveBeenCalledWith(content);
    expect(wrapper.findAll(".assistant-msg-action")[0]!.text()).toBe("已复制");
    expect(wrapper.findAll(".assistant-msg-action")[0]!.classes()).toContain(
      "assistant-msg-action--copied",
    );
  });

  it("重新生成会替换最后一条助手回复且不新增用户消息", async () => {
    const conversation = makeConversation({
      id: "conv-1",
      title: "重试",
      turn_count: 1,
    });
    const original = makeDetail(conversation, [
      makeMessage({ id: "u1", seq: 1, role: "user", content: "你可以帮我做什么" }),
      makeMessage({ id: "a1", seq: 2, role: "assistant", content: "旧回答" }),
    ]);
    const regenerated = makeDetail(conversation, [
      makeMessage({ id: "u1", seq: 1, role: "user", content: "你可以帮我做什么" }),
      makeMessage({ id: "a1", seq: 2, role: "assistant", content: "新回答" }),
    ]);
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation)
      .mockResolvedValueOnce(original)
      .mockResolvedValue(regenerated);
    vi.mocked(assistantApi.regenerateAssistantMessage).mockImplementation(
      async (_conversationId, _messageId, options) => {
        options.onEvent({
          type: "stage",
          data: { stage: "composing", label: "正在整理回答" },
        });
        options.onEvent({
          type: "message_delta",
          data: { conversation_id: "conv-1", message_id: "a1", delta: "新回答" },
        });
        options.onEvent({
          type: "done",
          data: {
            conversation_id: "conv-1",
            message_id: "a1",
            turn: 1,
            max_turns: 5,
            status: "active",
            tokens_in: 1,
            tokens_out: 2,
            cost_yuan: 0,
            model_source: "official",
            model: "deepseek-flash",
            degraded: false,
            fallback: false,
            message_status: "complete",
          },
        });
      },
    );
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.text()).toContain("旧回答");
    const regenerateButton = wrapper
      .findAll(".assistant-msg-action")
      .find((button) => button.text() === "重新生成");
    expect(regenerateButton).toBeDefined();
    await regenerateButton!.trigger("click");
    await flushPromises();

    expect(assistantApi.regenerateAssistantMessage).toHaveBeenCalledWith(
      "conv-1",
      "a1",
      expect.any(Object),
    );
    expect(assistantApi.streamAssistantMessage).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain("新回答");
    expect(wrapper.text()).not.toContain("旧回答");
    expect(wrapper.findAll(".assistant-bubble--user")).toHaveLength(1);
  });

  it("重新生成失败时恢复原回复并提示错误", async () => {
    const conversation = makeConversation({
      id: "conv-1",
      title: "重试失败",
      turn_count: 1,
    });
    const original = makeDetail(conversation, [
      makeMessage({ id: "u1", seq: 1, role: "user", content: "你可以帮我做什么" }),
      makeMessage({ id: "a1", seq: 2, role: "assistant", content: "旧回答" }),
    ]);
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(original);
    vi.mocked(assistantApi.regenerateAssistantMessage).mockRejectedValue(
      new ApiError(409, "ASSISTANT_REGENERATE_UNSUPPORTED", "只能重新生成最后一条助手回复。"),
    );
    const wrapper = mountView();
    await flushPromises();
    const regenerateButton = wrapper
      .findAll(".assistant-msg-action")
      .find((button) => button.text() === "重新生成");
    await regenerateButton!.trigger("click");
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain(
      "只能重新生成最后一条助手回复。",
    );
    expect(wrapper.text()).toContain("旧回答");
    expect(wrapper.find(".assistant-msg-actions").exists()).toBe(true);
  });

  it("中断的助手消息显示中断说明", async () => {
    const conversation = makeConversation({ id: "conv-1", title: "中断" });
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [conversation],
      total: 1,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(conversation, [
        makeMessage({
          id: "a1",
          seq: 1,
          role: "assistant",
          content: "已生成的半段",
          status: "interrupted",
        }),
      ]),
    );
    const wrapper = mountView();
    await flushPromises();
    expect(wrapper.find(".assistant-msg-note--interrupted").text()).toBe(
      "回答中断，以上为已生成内容",
    );
    expect(wrapper.findAll(".assistant-msg-action").some((b) => b.text() === "重新生成")).toBe(
      true,
    );
  });
});


describe("问页页自动提问", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("打开学习助手时新建会话并自动发送携带页面上下文的提问", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const prompt =
      "页页，请先不要直接给答案，给我当前这道题的思路提示。\n题型：单选题\n题目：break 的作用是什么？";
    const conversation = makeConversation({ id: "conv-ask", title: "新会话" });
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue(okModelSettings());
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      size: 20,
    });
    vi.mocked(assistantApi.createConversation).mockResolvedValue(conversation);
    vi.mocked(assistantApi.streamAssistantMessage).mockResolvedValue(undefined as never);
    vi.mocked(assistantApi.getConversation).mockResolvedValue(
      makeDetail(conversation, [
        makeMessage({ id: "m1", seq: 1, role: "user", content: prompt }),
        makeMessage({ id: "m2", seq: 2, role: "assistant", content: "先想想 break 会跳出哪一层循环。" }),
      ]),
    );
    const pet = usePetStore();
    pet.bindUser("local");
    pet.requestAssistant(prompt);

    const wrapper = mount(AssistantView, {
      global: { plugins: [pinia], stubs: { RouterLink: RouterLinkStub } },
    });
    await flushPromises();
    await flushPromises();
    await flushPromises();

    expect(assistantApi.createConversation).toHaveBeenCalledTimes(1);
    expect(assistantApi.streamAssistantMessage).toHaveBeenCalledWith(
      "conv-ask",
      prompt,
      expect.objectContaining({ attachmentIds: [] }),
    );
    expect(pet.pendingAssistantAsk).toBeNull();
    expect(wrapper.text()).toContain("先想想 break 会跳出哪一层循环。");
    wrapper.unmount();
  });

  it("没有待发送提问时不会自动新建会话或发送消息", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    vi.mocked(modelSettingsApi.getModelSettings).mockResolvedValue(okModelSettings());
    vi.mocked(assistantApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      size: 20,
    });
    const wrapper = mount(AssistantView, {
      global: { plugins: [pinia], stubs: { RouterLink: RouterLinkStub } },
    });
    await flushPromises();
    expect(assistantApi.createConversation).not.toHaveBeenCalled();
    expect(assistantApi.streamAssistantMessage).not.toHaveBeenCalled();
    wrapper.unmount();
  });
});
