import { describe, expect, it, vi } from "vitest";

import { ApiError, createHttpClient } from "./http";


function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}


describe("http client", () => {
  it("sends credentials and the in-memory bearer token to same-origin APIs", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse(200, { id: "user-1" }),
    );
    const client = createHttpClient(fetchImpl);
    client.configure({ getAccessToken: () => "memory-token" });

    await expect(client.request("/me")).resolves.toEqual({ id: "user-1" });

    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe("/api/v1/me");
    expect(init?.credentials).toBe("include");
    expect(new Headers(init?.headers).get("authorization")).toBe("Bearer memory-token");
  });

  it("refreshes one time and retries an expired request once", async () => {
    const fetchImpl = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse(401, { code: "AUTH_TOKEN_EXPIRED", message: "expired", trace_id: "a" }),
      )
      .mockResolvedValueOnce(jsonResponse(200, { id: "user-1" }));
    const refresh = vi.fn().mockResolvedValue(true);
    const expired = vi.fn();
    const client = createHttpClient(fetchImpl);
    client.configure({
      getAccessToken: () => "old-token",
      refreshAccessToken: refresh,
      onSessionExpired: expired,
    });

    await expect(client.request("/me")).resolves.toEqual({ id: "user-1" });
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    expect(expired).not.toHaveBeenCalled();
  });

  it("never loops when the retried request is still unauthorized", async () => {
    const unauthorized = jsonResponse(401, {
      code: "AUTH_TOKEN_INVALID",
      message: "invalid",
      trace_id: "b",
    });
    const fetchImpl = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(unauthorized.clone())
      .mockResolvedValueOnce(unauthorized.clone());
    const refresh = vi.fn().mockResolvedValue(true);
    const expired = vi.fn();
    const client = createHttpClient(fetchImpl);
    client.configure({
      getAccessToken: () => "token",
      refreshAccessToken: refresh,
      onSessionExpired: expired,
    });

    await expect(client.request("/me")).rejects.toMatchObject({ code: "AUTH_TOKEN_INVALID" });
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    expect(expired).toHaveBeenCalledTimes(1);
  });

  it("shares one refresh between simultaneous expired requests", async () => {
    let resolveRefresh: ((value: boolean) => void) | undefined;
    const refreshResult = new Promise<boolean>((resolve) => {
      resolveRefresh = resolve;
    });
    const refresh = vi.fn(() => refreshResult);
    let callCount = 0;
    const fetchImpl = vi.fn<typeof fetch>(async (input, init) => {
      callCount += 1;
      if (callCount <= 2) {
        return jsonResponse(401, {
          code: "AUTH_TOKEN_EXPIRED",
          message: "expired",
          trace_id: "c",
        });
      }
      return jsonResponse(200, { url: String(input), header: new Headers(init?.headers).get("authorization") });
    });
    const client = createHttpClient(fetchImpl);
    client.configure({
      getAccessToken: () => "access",
      refreshAccessToken: refresh,
    });

    const requests = Promise.all([client.request("/one"), client.request("/two")]);
    await vi.waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    resolveRefresh?.(true);
    const results = await requests;
    expect(results).toHaveLength(2);
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it("exposes stable API errors without echoing untrusted response details", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse(422, {
        code: "VALIDATION_ERROR",
        message: "请求参数无效",
        trace_id: "trace-1",
      }),
    );
    const client = createHttpClient(fetchImpl);

    const error = await client.request("/auth/login").catch((reason: unknown) => reason);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 422,
      code: "VALIDATION_ERROR",
      message: "请求参数无效",
      traceId: "trace-1",
    });
  });

  it("can send an exact raw body with an explicit content type", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse(200, { valid: true }),
    );
    const client = createHttpClient(fetchImpl);

    await client.request("/admin/knowledge/import?mode=preview", {
      method: "POST",
      rawBody: "课程原始内容",
      headers: { "Content-Type": "text/csv" },
      skipRefresh: true,
    });

    const [, init] = fetchImpl.mock.calls[0];
    expect(init?.body).toBe("课程原始内容");
    expect(new Headers(init?.headers).get("content-type")).toBe("text/csv");
  });

  it("opens an authenticated stream and refreshes once on 401", async () => {
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new TextEncoder().encode("data: ok\n\n"));
        controller.close();
      },
    });
    const fetchImpl = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse(401, {
          code: "AUTH_TOKEN_EXPIRED",
          message: "expired",
          trace_id: "stream-a",
        }),
      )
      .mockResolvedValueOnce(
        new Response(stream, {
          status: 200,
          headers: { "content-type": "text/event-stream" },
        }),
      );
    const refresh = vi.fn().mockResolvedValue(true);
    const client = createHttpClient(fetchImpl);
    client.configure({
      getAccessToken: () => "stream-token",
      refreshAccessToken: refresh,
    });

    const response = await client.openStream(
      "/generation-tasks/task-1/stream",
    );

    expect(response.status).toBe(200);
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    const [url, init] = fetchImpl.mock.calls[1];
    expect(url).toBe("/api/v1/generation-tasks/task-1/stream");
    expect(new Headers(init?.headers).get("authorization")).toBe(
      "Bearer stream-token",
    );
    expect(new Headers(init?.headers).get("accept")).toBe("text/event-stream");
  });

  it("propagates stream abort and maps safe api errors", async () => {
    const abort = new DOMException("aborted", "AbortError");
    const abortingFetch = vi.fn<typeof fetch>().mockRejectedValue(abort);
    const abortedClient = createHttpClient(abortingFetch);
    const controller = new AbortController();

    await expect(
      abortedClient.openStream("/generation-tasks/task/stream", {
        signal: controller.signal,
      }),
    ).rejects.toBe(abort);
    expect(abortingFetch.mock.calls[0][1]?.signal).toBe(controller.signal);

    const failingFetch = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse(404, {
        code: "GENERATION_TASK_NOT_FOUND",
        message: "生成任务不存在",
        trace_id: "stream-b",
      }),
    );
    const failingClient = createHttpClient(failingFetch);
    await expect(
      failingClient.openStream("/generation-tasks/task/stream"),
    ).rejects.toMatchObject({
      status: 404,
      code: "GENERATION_TASK_NOT_FOUND",
    });
  });

  it("keeps stable error details available for safe conflict navigation", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse(409, {
        code: "GENERATION_ACTIVE_SCOPE_EXISTS",
        message: "已有进行中的练习",
        trace_id: "conflict",
        details: { existing_task_id: "task-current" },
      }),
    );
    const client = createHttpClient(fetchImpl);

    const error = await client.request("/generation-tasks").catch(
      (reason: unknown) => reason,
    );

    expect(error).toMatchObject({
      status: 409,
      details: { existing_task_id: "task-current" },
    });
  });

  it("downloads binary files with auth and parses UTF-8 file names", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(new Blob(["binary"]), {
        status: 200,
        headers: {
          "Content-Type": "application/pdf",
          "Content-Disposition":
            "attachment; filename=\"workbook-1.pdf\"; filename*=UTF-8''%E7%AD%94%E6%A1%88%E5%8D%B7.pdf",
        },
      }),
    );
    const client = createHttpClient(fetchImpl);
    client.configure({ getAccessToken: () => "download-token" });

    const result = await client.download("/workbooks/w1/download?kind=answer&format=pdf");
    expect(result.filename).toBe("答案卷.pdf");
    expect(result.contentType).toBe("application/pdf");
    expect(result.blob.size).toBeGreaterThan(0);
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe("/api/v1/workbooks/w1/download?kind=answer&format=pdf");
    expect(new Headers(init?.headers).get("authorization")).toBe("Bearer download-token");
  });

  it("refreshes once for an expired download and maps download errors", async () => {
    const fetchImpl = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse(401, { code: "AUTH_TOKEN_EXPIRED", message: "expired", trace_id: "a" }),
      )
      .mockResolvedValueOnce(
        new Response(new Blob(["binary"]), {
          status: 200,
          headers: { "Content-Disposition": 'attachment; filename="workbook-2.docx"' },
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse(409, { code: "EXPORT_FAILED", message: "导出失败，请重试", trace_id: "b" }),
      );
    const client = createHttpClient(fetchImpl);
    client.configure({
      getAccessToken: () => "token",
      refreshAccessToken: vi.fn().mockResolvedValue(true),
    });
    const result = await client.download("/workbooks/w2/download");
    expect(result.filename).toBe("workbook-2.docx");
    await expect(client.download("/workbooks/w3/download")).rejects.toMatchObject({
      status: 409,
      code: "EXPORT_FAILED",
    });
  });
});

describe("http postEventStream", () => {
  it("posts a JSON body and accepts an event stream with bearer auth", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(
      new Response("event: done\ndata: {}\n\n", {
        status: 200,
        headers: { "content-type": "text/event-stream" },
      }),
    );
    const client = createHttpClient(fetchImpl);
    client.configure({ getAccessToken: () => "assistant-token" });

    const response = await client.postEventStream(
      "/assistant/conversations/conv-1/messages",
      { body: { content: "查一下我的学情" } },
    );

    expect(response.status).toBe(200);
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe("/api/v1/assistant/conversations/conv-1/messages");
    expect(init?.method).toBe("POST");
    expect(init?.credentials).toBe("include");
    expect(init?.body).toBe(JSON.stringify({ content: "查一下我的学情" }));
    const headers = new Headers(init?.headers);
    expect(headers.get("accept")).toBe("text/event-stream");
    expect(headers.get("content-type")).toBe("application/json");
    expect(headers.get("authorization")).toBe("Bearer assistant-token");
  });

  it("refreshes once on 401, forwards abort signals and maps JSON errors", async () => {
    const abort = new DOMException("aborted", "AbortError");
    const stream = new Response("data: ok\n\n", {
      status: 200,
      headers: { "content-type": "text/event-stream" },
    });
    const fetchImpl = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse(401, {
          code: "AUTH_TOKEN_EXPIRED",
          message: "expired",
          trace_id: "t1",
        }),
      )
      .mockResolvedValueOnce(stream);
    const refresh = vi.fn().mockResolvedValue(true);
    const client = createHttpClient(fetchImpl);
    client.configure({
      getAccessToken: () => "old",
      refreshAccessToken: refresh,
    });
    const controller = new AbortController();

    const response = await client.postEventStream("/assistant/path", {
      body: { content: "hi" },
      signal: controller.signal,
    });
    expect(response.status).toBe(200);
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(fetchImpl.mock.calls[0][1]?.signal).toBe(controller.signal);
    expect(fetchImpl.mock.calls[1][1]?.signal).toBe(controller.signal);

    const failing = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse(429, {
        code: "ASSISTANT_DAILY_LIMIT_REACHED",
        message: "今日新建会话数已达上限，请明天再试",
        trace_id: "t2",
      }),
    );
    const failingClient = createHttpClient(failing);
    await expect(
      failingClient.postEventStream("/assistant/path", { body: {} }),
    ).rejects.toMatchObject({
      status: 429,
      code: "ASSISTANT_DAILY_LIMIT_REACHED",
      message: "今日新建会话数已达上限，请明天再试",
    });

    const aborted = vi.fn<typeof fetch>().mockRejectedValue(abort);
    const abortedClient = createHttpClient(aborted);
    await expect(
      abortedClient.postEventStream("/assistant/path", {
        body: {},
        signal: controller.signal,
      }),
    ).rejects.toBe(abort);
  });

  it("supports custom headers and missing body without content-type", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(
      new Response("", { status: 200 }),
    );
    const client = createHttpClient(fetchImpl);
    await client.postEventStream("/assistant/path", {
      headers: { "X-Trace": "abc" },
    });
    const headers = new Headers(fetchImpl.mock.calls[0][1]?.headers);
    expect(headers.get("x-trace")).toBe("abc");
    expect(headers.get("content-type")).toBeNull();
    expect(fetchImpl.mock.calls[0][1]?.body).toBeUndefined();
  });
});
