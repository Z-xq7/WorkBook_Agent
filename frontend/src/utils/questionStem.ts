export type StemSegmentKind = "text" | "code";

export interface StemSegment {
  kind: StemSegmentKind;
  content: string;
  language?: string;
}

const FENCE_PATTERN = /```([^\n]*)\n?([\s\S]*?)```/g;
const CHINESE_PATTERN = /[\u3400-\u9fff\uff00-\uffef]/;

/**
 * 判断一行是否更像程序代码而不是自然语言题干。
 * 只做保守识别：含中文或中文标点的行一律按题干文本处理，
 * 缩进行、关键字开头行、赋值语句与函数调用行按代码处理。
 */
function isCodeLine(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed) return false;
  if (CHINESE_PATTERN.test(trimmed)) return false;
  if (/^(?:\t| {2,})\S/.test(line)) return true;
  if (/^(?:#|\/\/|\/\*|\*)/.test(trimmed)) return true;
  if (
    /^(?:for|while|if|elif|else|def|class|return|import|from|print|break|continue|pass|try|except|finally|with|lambda|yield|switch|case|function|const|let|var|public|private|void|int|float|double|bool)\b/.test(
      trimmed,
    )
  ) {
    return true;
  }
  if (
    /^[A-Za-z_][\w.[\]]*\s*(?:[+\-*/%]?=|\+=|-=|\*=|\/=|%=)\s*[^=].*$/.test(
      trimmed,
    )
  ) {
    return true;
  }
  if (/^[A-Za-z_][\w.[\]]*\s*\(.*\)\s*;?$/.test(trimmed)) return true;
  if (/^[}\])\]]+\s*[),;]*$/.test(trimmed)) return true;
  return false;
}

function splitFenced(
  stem: string,
): { fenced: boolean; content: string; language: string }[] {
  const parts: { fenced: boolean; content: string; language: string }[] = [];
  let lastIndex = 0;
  FENCE_PATTERN.lastIndex = 0;
  let match = FENCE_PATTERN.exec(stem);
  while (match) {
    if (match.index > lastIndex) {
      parts.push({
        fenced: false,
        content: stem.slice(lastIndex, match.index),
        language: "",
      });
    }
    const language = (match[1] ?? "").trim().split(/\s+/)[0]?.slice(0, 20) ?? "";
    parts.push({ fenced: true, content: match[2] ?? "", language });
    lastIndex = match.index + match[0].length;
    match = FENCE_PATTERN.exec(stem);
  }
  if (lastIndex < stem.length || parts.length === 0) {
    parts.push({
      fenced: false,
      content: stem.slice(lastIndex),
      language: "",
    });
  }
  return parts;
}

function splitPlainSegment(text: string): StemSegment[] {
  const lines = text.split(/\r?\n/);
  const kinds = lines.map((line) => isCodeLine(line));
  // 代码块内部允许空行，但空行不能单独成块，也不能把两块代码切断。
  for (let index = 0; index < lines.length; index += 1) {
    if (lines[index]!.trim() !== "") continue;
    let previous = index - 1;
    while (previous >= 0 && lines[previous]!.trim() === "") previous -= 1;
    let next = index + 1;
    while (next < lines.length && lines[next]!.trim() === "") next += 1;
    if (previous >= 0 && next < lines.length && kinds[previous] && kinds[next]) {
      kinds[index] = true;
    }
  }
  const segments: StemSegment[] = [];
  let currentKind: StemSegmentKind | null = null;
  let buffer: string[] = [];
  const flush = () => {
    if (currentKind === null) return;
    const content = buffer.join("\n").trim();
    if (content) {
      segments.push({ kind: currentKind, content });
    }
    buffer = [];
  };
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]!;
    if (line.trim() === "" && currentKind === "text") {
      buffer.push(line);
      continue;
    }
    if (line.trim() === "" && currentKind === null) continue;
    const kind: StemSegmentKind = kinds[index] ? "code" : "text";
    if (currentKind === null) {
      currentKind = kind;
      buffer = [line];
      continue;
    }
    if (kind === currentKind) {
      buffer.push(line);
      continue;
    }
    flush();
    currentKind = kind;
    buffer = [line];
  }
  flush();
  return segments;
}

/**
 * 把题干拆成普通文本段与代码段，供页面用段落 + 深色代码块渲染。
 * 支持 Markdown 围栏代码块，也支持无围栏的多行代码题干。
 */
export function parseQuestionStem(stem: string): StemSegment[] {
  const normalized = (stem ?? "").replace(/\r\n?/g, "\n");
  if (!normalized.trim()) {
    return [];
  }
  const segments: StemSegment[] = [];
  for (const part of splitFenced(normalized)) {
    if (part.fenced) {
      const content = part.content.replace(/^\n+|\n+$/g, "");
      if (content.trim()) {
        segments.push({
          kind: "code",
          content,
          ...(part.language ? { language: part.language } : {}),
        });
      }
    } else {
      segments.push(...splitPlainSegment(part.content));
    }
  }
  return segments;
}
