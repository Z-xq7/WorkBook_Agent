import { afterEach, describe, expect, it, vi } from "vitest";

import {
  confirmToolCall,
  createConversation,
  decodeAssistantEvent,
  deleteAssistantAttachment,
  deleteConversation,
  getConversation,
  listConversations,
  regenerateAssistantMessage,
  streamAssistantMessage,
  uploadAssistantAttachment,
  type AssistantStreamEvent,
} from "./assistant";
import { apiClient, ApiError } from "./http";
import type { SseEvent } from "./sse";

function raw(event: string, data: unknown): SseEvent {
  return { event, data: JSON.stringify(data), id: null };
}

const doneData = {
  conversation_id: "conv-1",
  message_id: "msg-2",
  turn: 1,
  max_turns: 5,
  status: "active",
  tokens_in: 12,
  tokens_out: 8,
  cost_yuan: 0,
  model_source: "official",
  model: "deepseek-flash",
  degraded: false,
  fallback: false,
};

describe("decodeAssistantEvent", () => {
  it("decodes tool_call, confirm_card, message_delta and done events", () => {
    expect(
      decodeAssistantEvent(
        raw("tool_call", {
          tool_call_id: "call-1",
          tool: "search_questions",
          status: "succeeded",
          args: { query: "循环" },
          card: { type: "question_list", items: [], total: 0 },
          error_message: null,
        }),
      ),
    ).toEqual({
      type: "tool_call",
      data: {
        tool_call_id: "call-1",
        tool: "search_questions",
        status: "succeeded",
        args: { query: "循环" },
        card: { type: "question_list", items: [], total: 0 },
        error_message: null,
      },
    });

    expect(
      decodeAssistantEvent(
        raw("confirm_card", {
          tool_call_id: "call-2",
          tool: "generate_exercise",
          status: "awaiting_confirm",
          title: "生成 8 道练习题",
          detail: ["课程：Python 程序设计"],
          estimate: { duration: "约 10—30 秒", model_source: "official", model: "deepseek-flash" },
          card: { type: "confirm" },
        }),
      ),
    ).toMatchObject({
      type: "confirm_card",
      data: {
        tool_call_id: "call-2",
        tool: "generate_exercise",
        status: "awaiting_confirm",
        title: "生成 8 道练习题",
        detail: ["课程：Python 程序设计"],
      },
    });

    expect(
      decodeAssistantEvent(
        raw("message_delta", {
          conversation_id: "conv-1",
          message_id: "msg-2",
          delta: "正在整理",
        }),
      ),
    ).toEqual({
      type: "message_delta",
      data: { conversation_id: "conv-1", message_id: "msg-2", delta: "正在整理" },
    });

    expect(decodeAssistantEvent(raw("done", doneData))).toEqual({
      type: "done",
      data: doneData,
    });
  });

  it("ignores unknown events and malformed payloads", () => {
    expect(decodeAssistantEvent({ event: "done", data: "not-json", id: null })).toBeNull();
    expect(decodeAssistantEvent(raw("heartbeat", { ok: true }))).toBeNull();
    expect(
      decodeAssistantEvent(raw("tool_call", { tool_call_id: "x", tool: "t" })),
    ).toBeNull();
    expect(
      decodeAssistantEvent(
        raw("tool_call", {
          tool_call_id: "x",
          tool: "t",
          status: "pending",
          args: {},
          card: null,
          error_message: null,
        }),
      ),
    ).toBeNull();
    expect(
      decodeAssistantEvent(
        raw("confirm_card", {
          tool_call_id: "x",
          tool: "t",
          status: "succeeded",
          title: "t",
          detail: [],
          estimate: {},
        }),
      ),
    ).toBeNull();
    expect(
      decodeAssistantEvent(
        raw("message_delta", { conversation_id: "c", message_id: "m", delta: 3 }),
      ),
    ).toBeNull();
    expect(
      decodeAssistantEvent(raw("done", { ...doneData, model_source: "free" })),
    ).toBeNull();
    expect(decodeAssistantEvent(raw("done", { ...doneData, status: "active-ish" }))).toBeNull();
    expect(decodeAssistantEvent(raw("done", { ...doneData, fallback: "false" }))).toBeNull();
  });
});

describe("assistant api requests", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("uses the expected paths, methods and payloads", async () => {
    const request = vi.spyOn(apiClient, "request").mockResolvedValue({} as never);

    await createConversation();
    expect(request).toHaveBeenLastCalledWith("/assistant/conversations", {
      method: "POST",
    });

    await listConversations(2, 10);
    expect(request).toHaveBeenLastCalledWith("/assistant/conversations?page=2&size=10");

    await getConversation("conv/1");
    expect(request).toHaveBeenLastCalledWith("/assistant/conversations/conv%2F1");

    await deleteConversation("conv/1");
    expect(request).toHaveBeenLastCalledWith("/assistant/conversations/conv%2F1", {
      method: "DELETE",
    });

    await confirmToolCall("call/1", false);
    expect(request).toHaveBeenLastCalledWith("/assistant/tool-calls/call%2F1/confirm", {
      method: "POST",
      body: { confirm: false },
    });
  });
});

describe("streamAssistantMessage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  function sseResponse(body: string): Response {
    return new Response(body, {
      status: 200,
      headers: { "content-type": "text/event-stream" },
    });
  }

  it("parses valid events and reports done", async () => {
    const body = [
      `event: tool_call\ndata: ${JSON.stringify({
        tool_call_id: "c1",
        tool: "query_learning_state",
        status: "succeeded",
        args: {},
        card: { type: "learning_state", sections: [] },
        error_message: null,
      })}\n\n`,
      "event: unknown\ndata: {}\n\n",
      "event: message_delta\ndata: {not-json}\n\n",
      `event: message_delta\ndata: ${JSON.stringify({
        conversation_id: "conv-1",
        message_id: "msg-2",
        delta: "第一部分",
      })}\n\n`,
      `event: done\ndata: ${JSON.stringify(doneData)}\n\n`,
    ].join("");
    const post = vi
      .spyOn(apiClient, "postEventStream")
      .mockResolvedValue(sseResponse(body));
    const events: AssistantStreamEvent[] = [];

    await streamAssistantMessage("conv-1", "查一下我的学情", {
      onEvent: (event) => events.push(event),
    });

    expect(post).toHaveBeenCalledWith("/assistant/conversations/conv-1/messages", {
      body: { content: "查一下我的学情" },
      signal: undefined,
    });
    expect(events.map((event) => event.type)).toEqual([
      "tool_call",
      "message_delta",
      "done",
    ]);
  });

  it("sends attachment ids and model source when provided", async () => {
    const post = vi
      .spyOn(apiClient, "postEventStream")
      .mockResolvedValue(
        sseResponse(`event: done\ndata: ${JSON.stringify(doneData)}\n\n`),
      );
    await streamAssistantMessage("conv-1", "请参考附件", {
      attachmentIds: ["att-1", "att-2"],
      modelSource: "custom",
      onEvent: () => undefined,
    });
    expect(post).toHaveBeenCalledWith("/assistant/conversations/conv-1/messages", {
      body: {
        content: "请参考附件",
        attachment_ids: ["att-1", "att-2"],
        model_source: "custom",
      },
      signal: undefined,
    });
  });

  it("uploads and deletes assistant attachments", async () => {
    const request = vi
      .spyOn(apiClient, "request")
      .mockResolvedValueOnce({ id: "att-1" })
      .mockResolvedValueOnce(undefined);
    const file = new File(["for 循环"], "loops.txt", { type: "text/plain" });
    await expect(uploadAssistantAttachment(file)).resolves.toEqual({ id: "att-1" });
    const uploadCall = request.mock.calls[0]!;
    expect(uploadCall[0]).toBe("/assistant/attachments");
    const uploadOptions = uploadCall[1] as { method?: string; rawBody?: FormData };
    expect(uploadOptions.method).toBe("POST");
    expect(uploadOptions.rawBody).toBeInstanceOf(FormData);
    expect((uploadOptions.rawBody as FormData).get("file")).toBe(file);

    await deleteAssistantAttachment("att-1");
    expect(request).toHaveBeenLastCalledWith("/assistant/attachments/att-1", {
      method: "DELETE",
    });
  });

  it("fails when the stream ends without a valid done event", async () => {
    vi.spyOn(apiClient, "postEventStream").mockResolvedValue(
      sseResponse(
        `event: message_delta\ndata: ${JSON.stringify({
          conversation_id: "conv-1",
          message_id: "msg-2",
          delta: "半截",
        })}\n\n`,
      ),
    );
    const events: AssistantStreamEvent[] = [];
    await expect(
      streamAssistantMessage("conv-1", "你好", {
        onEvent: (event) => events.push(event),
      }),
    ).rejects.toMatchObject({
      code: "ASSISTANT_STREAM_INCOMPLETE",
      message: "消息流已中断，请重试",
    });
    expect(events).toHaveLength(1);
  });

  it("propagates HTTP errors and rejects responses without a body", async () => {
    vi.spyOn(apiClient, "postEventStream").mockRejectedValueOnce(
      new ApiError(429, "ASSISTANT_DAILY_LIMIT_REACHED", "今日新建会话数已达上限"),
    );
    await expect(
      streamAssistantMessage("conv-1", "你好", { onEvent: () => undefined }),
    ).rejects.toMatchObject({ code: "ASSISTANT_DAILY_LIMIT_REACHED" });

    vi.spyOn(apiClient, "postEventStream").mockResolvedValueOnce(
      new Response(null, { status: 200 }),
    );
    await expect(
      streamAssistantMessage("conv-1", "你好", { onEvent: () => undefined }),
    ).rejects.toMatchObject({ code: "ASSISTANT_STREAM_UNAVAILABLE" });
  });
});


describe("assistant streaming helpers", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("decodes stage events and optional message_status", () => {
    expect(
      decodeAssistantEvent(
        raw("stage", { stage: "querying", label: "正在查询学习数据" }),
      ),
    ).toEqual({
      type: "stage",
      data: { stage: "querying", label: "正在查询学习数据" },
    });
    expect(decodeAssistantEvent(raw("stage", { stage: "other", label: "x" }))).toBeNull();
    expect(decodeAssistantEvent(raw("stage", { stage: "querying", label: "" }))).toBeNull();
    expect(
      decodeAssistantEvent(
        raw("done", { ...doneData, message_status: "stopped" }),
      ),
    ).toEqual({
      type: "done",
      data: { ...doneData, message_status: "stopped" },
    });
    expect(decodeAssistantEvent(raw("done", doneData))).toEqual({
      type: "done",
      data: doneData,
    });
    expect(
      decodeAssistantEvent(raw("done", { ...doneData, message_status: "weird" })),
    ).toEqual({ type: "done", data: doneData });
  });

  it("regenerateAssistantMessage posts to the regenerate endpoint with model_source", async () => {
    const spy = vi.spyOn(apiClient, "postEventStream").mockResolvedValue(
      new Response(
        `event: done\ndata: ${JSON.stringify(doneData)}\n\n`,
        { status: 200 },
      ),
    );
    const events: AssistantStreamEvent[] = [];
    await regenerateAssistantMessage("conv-1", "msg-2", {
      modelSource: "official",
      onEvent: (event) => events.push(event),
    });
    expect(spy).toHaveBeenCalledWith(
      "/assistant/conversations/conv-1/messages/msg-2/regenerate",
      expect.objectContaining({ body: { model_source: "official" } }),
    );
    expect(events.map((event) => event.type)).toEqual(["done"]);
  });
});
