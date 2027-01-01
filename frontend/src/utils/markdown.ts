/**
 * 轻量安全 Markdown 渲染器：先按块/行内规则解析，所有用户文本经 HTML 转义，
 * 只输出白名单标签与固定属性，不保留原始 HTML、style 或事件属性。
 */

const ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (char) => ESCAPES[char] ?? char);
}

function applyEmphasis(input: string): string {
  return input
    .replace(/\*\*([^\n]+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^\w])__([^\n]+?)__(?=[^\w]|$)/g, "$1<strong>$2</strong>")
    .replace(/~~([^\n]+?)~~/g, "<del>$1</del>")
    .replace(/(^|[^\w*])\*([^*\n]+?)\*(?=[^\w*]|$)/g, "$1<em>$2</em>")
    .replace(/(^|[^\w])_([^_\n]+?)_(?=[^\w]|$)/g, "$1<em>$2</em>");
}

function renderInline(raw: string): string {
  const escaped = escapeHtml(raw.replace(/\u0000/g, ""));
  const stash: string[] = [];
  const reserve = (html: string): string => {
    stash.push(html);
    return `\u0000${stash.length - 1}\u0000`;
  };
  let text = escaped.replace(/`([^`\n]+)`/g, (_match, code: string) =>
    reserve(`<code>${code}</code>`),
  );
  text = text.replace(
    /\[([^\]\n]+)\]\(([^()\s]+)\)/g,
    (match, label: string, url: string) => {
      if (!/^(https?:\/\/|mailto:)/i.test(url)) return match;
      return reserve(
        `<a href="${url}" target="_blank" rel="noopener noreferrer">${applyEmphasis(label)}</a>`,
      );
    },
  );
  text = applyEmphasis(text).replace(/\n/g, "<br>");
  return text.replace(
    /\u0000(\d+)\u0000/g,
    (_match, index: string) => stash[Number(index)] ?? "",
  );
}

function splitTableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((cell) => cell.trim());
}

function isTableSeparator(line: string): boolean {
  if (!line.includes("-")) return false;
  const cells = splitTableRow(line);
  return cells.length > 0 && cells.every((cell) => /^:?-{2,}:?$/.test(cell));
}

function isBlockLine(line: string, next: string | undefined): boolean {
  if (/^\s*```/.test(line)) return true;
  if (/^#{1,4}\s+/.test(line)) return true;
  if (/^\s*([-*_])\1{2,}\s*$/.test(line)) return true;
  if (/^\s*>\s?/.test(line)) return true;
  if (/^\s*[-*+]\s+/.test(line)) return true;
  if (/^\s*\d+[.)]\s+/.test(line)) return true;
  if (
    line.includes("|") &&
    next !== undefined &&
    isTableSeparator(next)
  ) {
    return true;
  }
  return false;
}

export function renderMarkdown(source: string): string {
  const normalized = String(source ?? "").replace(/\r\n?/g, "\n");
  if (!normalized.trim()) return "";
  const lines = normalized.split("\n");
  const out: string[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index]!;
    if (line.trim() === "") {
      index += 1;
      continue;
    }

    const fence = /^\s*```([a-zA-Z0-9+#._-]*)\s*$/.exec(line);
    if (fence) {
      const lang = fence[1] ?? "";
      const body: string[] = [];
      index += 1;
      while (index < lines.length && !/^\s*```\s*$/.test(lines[index]!)) {
        body.push(lines[index]!);
        index += 1;
      }
      if (index < lines.length) index += 1;
      const langAttr = lang ? ` data-lang="${escapeHtml(lang)}"` : "";
      const label = lang ? `<span class="md-code-lang">${escapeHtml(lang)}</span>` : "";
      out.push(
        `<div class="md-code-block">${label}<button type="button" class="md-code-copy" data-copy-code>复制代码</button><pre class="md-code"${langAttr}><code>${escapeHtml(body.join("\n"))}</code></pre></div>`,
      );
      continue;
    }

    const heading = /^(#{1,4})\s+(.+?)\s*$/.exec(line);
    if (heading) {
      const level = heading[1]!.length;
      out.push(`<h${level}>${renderInline(heading[2]!)}</h${level}>`);
      index += 1;
      continue;
    }

    if (/^\s*([-*_])\1{2,}\s*$/.test(line)) {
      out.push("<hr>");
      index += 1;
      continue;
    }

    if (/^\s*>\s?/.test(line)) {
      const quote: string[] = [];
      while (index < lines.length && /^\s*>\s?/.test(lines[index]!)) {
        quote.push(lines[index]!.replace(/^\s*>\s?/, ""));
        index += 1;
      }
      out.push(`<blockquote><p>${renderInline(quote.join("\n"))}</p></blockquote>`);
      continue;
    }

    if (
      line.includes("|") &&
      index + 1 < lines.length &&
      isTableSeparator(lines[index + 1]!)
    ) {
      const headers = splitTableRow(line);
      index += 2;
      const rows: string[][] = [];
      while (
        index < lines.length &&
        lines[index]!.trim() !== "" &&
        lines[index]!.includes("|") &&
        !isBlockLine(lines[index]!, lines[index + 1])
      ) {
        const cells = splitTableRow(lines[index]!);
        rows.push(
          headers.map((_header, cellIndex) => cells[cellIndex] ?? ""),
        );
        index += 1;
      }
      const head = headers
        .map((cell) => `<th>${renderInline(cell)}</th>`)
        .join("");
      const body = rows
        .map(
          (cells) =>
            `<tr>${cells.map((cell) => `<td>${renderInline(cell)}</td>`).join("")}</tr>`,
        )
        .join("");
      out.push(
        `<table class="md-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`,
      );
      continue;
    }

    if (/^\s*[-*+]\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length && /^\s*[-*+]\s+/.test(lines[index]!)) {
        items.push(
          `<li>${renderInline(lines[index]!.replace(/^\s*[-*+]\s+/, ""))}</li>`,
        );
        index += 1;
      }
      out.push(`<ul>${items.join("")}</ul>`);
      continue;
    }

    if (/^\s*\d+[.)]\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length && /^\s*\d+[.)]\s+/.test(lines[index]!)) {
        items.push(
          `<li>${renderInline(lines[index]!.replace(/^\s*\d+[.)]\s+/, ""))}</li>`,
        );
        index += 1;
      }
      out.push(`<ol>${items.join("")}</ol>`);
      continue;
    }

    const paragraph: string[] = [];
    while (index < lines.length) {
      const current = lines[index]!;
      if (current.trim() === "") break;
      if (paragraph.length > 0 && isBlockLine(current, lines[index + 1])) {
        break;
      }
      paragraph.push(current);
      index += 1;
    }
    out.push(`<p>${renderInline(paragraph.join("\n"))}</p>`);
  }

  return out.join("\n");
}
