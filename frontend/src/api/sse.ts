export interface SseEvent {
  event: string;
  data: string;
  id: string | null;
}

export class SseParser {
  private buffer = "";
  private eventName = "";
  private dataLines: string[] = [];
  private eventId: string | null = null;
  private finished = false;

  push(chunk: string): SseEvent[] {
    if (this.finished) {
      return [];
    }
    this.buffer += chunk;
    return this.drain(false);
  }

  finish(): SseEvent[] {
    if (this.finished) {
      return [];
    }
    const events = this.drain(true);
    this.finished = true;
    return events;
  }

  private drain(final: boolean): SseEvent[] {
    const events: SseEvent[] = [];
    while (this.buffer.length > 0) {
      const boundary = this.findLineBoundary(final);
      if (boundary === null) {
        if (final) {
          const line = this.buffer;
          this.buffer = "";
          this.consumeLine(line, events);
        }
        break;
      }
      const line = this.buffer.slice(0, boundary.index);
      this.buffer = this.buffer.slice(boundary.index + boundary.width);
      this.consumeLine(line, events);
    }
    if (final) {
      this.dispatch(events);
    }
    return events;
  }

  private findLineBoundary(
    final: boolean,
  ): { index: number; width: number } | null {
    for (let index = 0; index < this.buffer.length; index += 1) {
      const character = this.buffer[index];
      if (character === "\n") {
        return { index, width: 1 };
      }
      if (character === "\r") {
        if (index === this.buffer.length - 1 && !final) {
          return null;
        }
        return {
          index,
          width: this.buffer[index + 1] === "\n" ? 2 : 1,
        };
      }
    }
    return null;
  }

  private consumeLine(line: string, events: SseEvent[]): void {
    if (line === "") {
      this.dispatch(events);
      return;
    }
    if (line.startsWith(":")) {
      return;
    }
    const colon = line.indexOf(":");
    const field = colon < 0 ? line : line.slice(0, colon);
    const rawValue = colon < 0 ? "" : line.slice(colon + 1);
    const value = rawValue.startsWith(" ") ? rawValue.slice(1) : rawValue;
    if (field === "data") {
      this.dataLines.push(value);
    } else if (field === "event") {
      this.eventName = value;
    } else if (field === "id" && !value.includes("\0")) {
      this.eventId = value || null;
    }
  }

  private dispatch(events: SseEvent[]): void {
    if (this.dataLines.length > 0) {
      events.push({
        event: this.eventName || "message",
        data: this.dataLines.join("\n"),
        id: this.eventId,
      });
    }
    this.eventName = "";
    this.dataLines = [];
  }
}

export async function consumeSse(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: SseEvent) => void,
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const parser = new SseParser();
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      for (const event of parser.push(decoder.decode(value, { stream: true }))) {
        onEvent(event);
      }
    }
    const tail = decoder.decode();
    for (const event of [...parser.push(tail), ...parser.finish()]) {
      onEvent(event);
    }
  } finally {
    reader.releaseLock();
  }
}
