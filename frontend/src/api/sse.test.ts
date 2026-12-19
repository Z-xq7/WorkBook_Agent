import { describe, expect, it } from "vitest";

import { SseParser, consumeSse } from "./sse";

function byteStream(chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(chunk);
      }
      controller.close();
    },
  });
}

describe("sse parser", () => {
  it("parses events split across arbitrary chunks", () => {
    const parser = new SseParser();

    expect(parser.push("event: stage_")).toEqual([]);
    expect(parser.push("changed\nda")).toEqual([]);
    expect(parser.push('ta: {"stage":"generating"}\n')).toEqual([]);
    expect(parser.push("\n")).toEqual([
      {
        event: "stage_changed",
        data: '{"stage":"generating"}',
        id: null,
      },
    ]);
  });

  it("preserves multiline data crlf comments and utf8", async () => {
    const text =
      ": keep-alive\r\n" +
      "id: 7\r\nevent: question_ready\r\n" +
      'data: {"stem":"第一行\r\ndata: 第二行"}\r\n\r\n';
    const bytes = new TextEncoder().encode(text);
    const chunks = [
      bytes.slice(0, 19),
      bytes.slice(19, 27),
      bytes.slice(27, 51),
      bytes.slice(51),
    ];
    const events: unknown[] = [];

    await consumeSse(byteStream(chunks), (event) => events.push(event));

    expect(events).toEqual([
      {
        event: "question_ready",
        data: '{"stem":"第一行\n第二行"}',
        id: "7",
      },
    ]);
  });

  it("flushes the last event without a trailing blank line", () => {
    const parser = new SseParser();

    expect(parser.push("event: task_finished\ndata: ready")).toEqual([]);
    expect(parser.finish()).toEqual([
      { event: "task_finished", data: "ready", id: null },
    ]);
    expect(parser.finish()).toEqual([]);
  });
});
