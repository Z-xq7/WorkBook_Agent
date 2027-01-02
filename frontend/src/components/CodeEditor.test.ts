import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import CodeEditor from "./CodeEditor.vue";

function mountEditor(overrides: Record<string, unknown> = {}) {
  return mount(CodeEditor, {
    props: {
      modelValue: "",
      label: "代码作答",
      ...overrides,
    },
  });
}

describe("CodeEditor", () => {
  it("展示行号并按 Python 语法高亮关键字、字符串、注释、数字与内置函数", () => {
    const wrapper = mountEditor({
      modelValue: 'def add(a, b):\n    # 求和\n    return a + 1\nprint("ok")',
      label: "代码编写题作答",
      variant: "editor",
      inputClass: "exercise-code-editor",
    });
    const lineNumbers = wrapper
      .findAll(".code-editor__lineno")
      .map((node) => node.text());
    expect(lineNumbers).toEqual(["1", "2", "3", "4"]);
    expect(wrapper.findAll(".code-editor__line")).toHaveLength(4);
    expect(
      wrapper.findAll(".code-editor__token--keyword").map((node) => node.text()),
    ).toEqual(["def", "return"]);
    expect(
      wrapper.findAll(".code-editor__token--comment").map((node) => node.text()),
    ).toEqual(["# 求和"]);
    expect(
      wrapper.findAll(".code-editor__token--number").map((node) => node.text()),
    ).toEqual(["1"]);
    expect(
      wrapper.findAll(".code-editor__token--builtin").map((node) => node.text()),
    ).toEqual(["print"]);
    expect(
      wrapper.findAll(".code-editor__token--string").map((node) => node.text()),
    ).toEqual(['"ok"']);

    const textarea = wrapper.find("textarea");
    expect(textarea.classes()).toContain("exercise-code-editor");
    expect(textarea.attributes("aria-label")).toBe("代码编写题作答");
    expect(textarea.attributes("spellcheck")).toBe("false");
    expect(wrapper.classes()).toContain("code-editor--editor");
  });

  it("Tab 在光标处插入四个空格，Shift+Tab 按行反缩进", async () => {
    const wrapper = mountEditor({ modelValue: "a = 1" });
    const textarea = wrapper.find("textarea");
    const element = textarea.element as HTMLTextAreaElement;
    element.setSelectionRange(2, 2);
    await textarea.trigger("keydown", { key: "Tab" });
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual(["a     = 1"]);

    const indented = mountEditor({ modelValue: "    x = 1" });
    const indentedArea = indented.find("textarea");
    (indentedArea.element as HTMLTextAreaElement).setSelectionRange(6, 6);
    await indentedArea.trigger("keydown", { key: "Tab", shiftKey: true });
    expect(indented.emitted("update:modelValue")?.at(-1)).toEqual(["x = 1"]);
  });

  it("选中多行时 Tab 逐行缩进、Shift+Tab 逐行反缩进", async () => {
    const wrapper = mountEditor({ modelValue: "a = 1\nb = 2" });
    const textarea = wrapper.find("textarea");
    const element = textarea.element as HTMLTextAreaElement;
    element.setSelectionRange(0, element.value.length);
    await textarea.trigger("keydown", { key: "Tab" });
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual([
      "    a = 1\n    b = 2",
    ]);

    const dedent = mountEditor({ modelValue: "    a = 1\n  b = 2" });
    const dedentArea = dedent.find("textarea");
    const dedentElement = dedentArea.element as HTMLTextAreaElement;
    dedentElement.setSelectionRange(0, dedentElement.value.length);
    await dedentArea.trigger("keydown", { key: "Tab", shiftKey: true });
    expect(dedent.emitted("update:modelValue")?.at(-1)).toEqual(["a = 1\nb = 2"]);
  });

  it("输入事件向上同步，禁用时不响应 Tab 与输入", async () => {
    const wrapper = mountEditor({ modelValue: "" });
    const textarea = wrapper.find("textarea");
    expect(wrapper.find(".code-editor__placeholder").exists()).toBe(false);
    await textarea.setValue("x = 1");
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual(["x = 1"]);

    const disabled = mountEditor({
      modelValue: "x = 1",
      disabled: true,
      placeholder: "在这里编写代码",
    });
    expect(disabled.find("textarea").attributes("disabled")).toBeDefined();
    expect(disabled.classes()).toContain("is-disabled");
    await disabled.find("textarea").trigger("keydown", { key: "Tab" });
    expect(disabled.emitted("update:modelValue")).toBeUndefined();

    const empty = mountEditor({ modelValue: "", placeholder: "在这里编写代码" });
    expect(empty.find(".code-editor__placeholder").text()).toBe("在这里编写代码");
  });

  it("行号宽度随位数扩展，滚动时同步偏移代码高亮与行号", async () => {
    const wrapper = mountEditor({ modelValue: "x" });
    expect(wrapper.find(".code-editor__gutter").attributes("style")).toContain(
      "40px",
    );
    const longCode = Array.from({ length: 100 }, (_, index) => `x${index}`).join("\n");
    await wrapper.setProps({ modelValue: longCode });
    expect(wrapper.findAll(".code-editor__lineno")).toHaveLength(100);
    expect(wrapper.find(".code-editor__gutter").attributes("style")).toContain(
      "48px",
    );
    const textarea = wrapper.find("textarea");
    Object.defineProperty(textarea.element, "scrollTop", {
      value: 44,
      configurable: true,
    });
    Object.defineProperty(textarea.element, "scrollLeft", {
      value: 12,
      configurable: true,
    });
    await textarea.trigger("scroll");
    expect(wrapper.find(".code-editor__code").attributes("style")).toContain(
      "translate(-12px, -44px)",
    );
    expect(
      wrapper.find(".code-editor__gutter-inner").attributes("style"),
    ).toContain("translateY(-44px)");
  });
});
