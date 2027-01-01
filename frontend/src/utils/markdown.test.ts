import { describe, expect, it } from "vitest";

import { renderMarkdown } from "./markdown";

describe("renderMarkdown", () => {
  it("returns empty string for blank input", () => {
    expect(renderMarkdown("")).toBe("");
    expect(renderMarkdown("   \n\t ")).toBe("");
  });

  it("renders headings, emphasis, code spans and paragraphs", () => {
    const html = renderMarkdown(
      "## 小结\n\n这是**粗体**、*斜体*、~~删除~~和 `a < b` 行内代码。",
    );
    expect(html).toContain("<h2>小结</h2>");
    expect(html).toContain("<strong>粗体</strong>");
    expect(html).toContain("<em>斜体</em>");
    expect(html).toContain("<del>删除</del>");
    expect(html).toContain("<code>a &lt; b</code>");
  });

  it("renders unordered, ordered lists, blockquote and horizontal rule", () => {
    const html = renderMarkdown(
      "- 第一项\n- 第二项 **重点**\n\n1. 步骤一\n2. 步骤二\n\n> 引用内容\n\n---",
    );
    expect(html).toContain("<ul><li>第一项</li><li>第二项 <strong>重点</strong></li></ul>");
    expect(html).toContain("<ol><li>步骤一</li><li>步骤二</li></ol>");
    expect(html).toContain("<blockquote><p>引用内容</p></blockquote>");
    expect(html).toContain("<hr>");
  });

  it("renders fenced code blocks without parsing markdown inside", () => {
    const html = renderMarkdown(
      "```python\nprint('**不是粗体**')\n<script>x()</script>\n```",
    );
    expect(html).toContain('<pre class="md-code" data-lang="python"><code>');
    expect(html).toContain("print(&#39;**不是粗体**&#39;)");
    expect(html).toContain("&lt;script&gt;x()&lt;/script&gt;");
    expect(html).not.toContain("<strong>不是粗体</strong>");
    expect(html).not.toContain("<script>");
  });

  it("renders safe links only and keeps unsafe targets as text", () => {
    const html = renderMarkdown(
      "[课程页](https://example.com/a?x=1&y=2) [写信](mailto:teacher@example.com)",
    );
    expect(html).toContain(
      '<a href="https://example.com/a?x=1&amp;y=2" target="_blank" rel="noopener noreferrer">课程页</a>',
    );
    expect(html).toContain('<a href="mailto:teacher@example.com"');

    const unsafe = renderMarkdown(
      "[x](javascript:alert) [y](data:text/html,hi) [z](file:///c:/a)",
    );
    expect(unsafe).not.toContain("<a ");
    expect(unsafe).toContain("[x](javascript:alert)");
    expect(unsafe).toContain("[y](data:text/html,hi)");
    expect(unsafe).toContain("[z](file:///c:/a)");
  });

  it("escapes raw HTML and inline script payloads", () => {
    const html = renderMarkdown(
      '<script>alert(1)</script>\n\n<img src=x onerror=alert(2)>',
    );
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;script&gt;alert(1)&lt;/script&gt;");
    expect(html).toContain("&lt;img src=x onerror=alert(2)&gt;");
  });

  it("does not italicize snake_case identifiers", () => {
    const html = renderMarkdown("变量 snake_case_name 保持不变，_强调_ 正常生效。");
    expect(html).toContain("snake_case_name");
    expect(html).not.toContain("<em>case");
    expect(html).toContain("<em>强调</em>");
  });

  it("renders simple tables and pads short rows", () => {
    const html = renderMarkdown(
      "| 名称 | 数量 |\n| --- | ---: |\n| `for` 循环 | 3 |\n| 缺列 |",
    );
    expect(html).toContain('<table class="md-table"><thead><tr><th>名称</th><th>数量</th></tr></thead>');
    expect(html).toContain("<tr><td><code>for</code> 循环</td><td>3</td></tr>");
    expect(html).toContain("<tr><td>缺列</td><td></td></tr>");
    expect(html).toContain("</tbody></table>");
  });

  it("keeps single line breaks inside a paragraph", () => {
    const html = renderMarkdown("第一行\n第二行");
    expect(html).toBe("<p>第一行<br>第二行</p>");
  });

  it("renders headings inside bullet content without breaking the list", () => {
    const html = renderMarkdown("# 标题\n\n正文");
    expect(html).toBe("<h1>标题</h1>\n<p>正文</p>");
  });
});

describe("markdown code block copy controls", () => {
  it("wraps fenced code blocks with a copy button and language label", () => {
    const html = renderMarkdown("```python\nprint(1)\n```");
    expect(html).toContain('<div class="md-code-block">');
    expect(html).toContain('<span class="md-code-lang">python</span>');
    expect(html).toContain('data-copy-code');
    expect(html).toContain("复制代码");
    expect(html).toContain('<pre class="md-code" data-lang="python"><code>print(1)</code></pre>');
  });

  it("escapes html inside code blocks", () => {
    const html = renderMarkdown("```\n<script>alert(1)</script>\n```");
    expect(html).toContain("&lt;script&gt;alert(1)&lt;/script&gt;");
    expect(html).not.toContain("<script>");
  });
});
