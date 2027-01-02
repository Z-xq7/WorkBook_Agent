<script setup lang="ts">
import { computed, nextTick, ref } from "vue";

interface Props {
  modelValue: string;
  label: string;
  disabled?: boolean;
  variant?: "editor" | "inline";
  inputClass?: string;
  placeholder?: string;
}

const props = withDefaults(defineProps<Props>(), {
  disabled: false,
  variant: "editor",
  inputClass: "",
  placeholder: "",
});

const emit = defineEmits<{
  "update:modelValue": [value: string];
}>();

type TokenKind =
  | "plain"
  | "keyword"
  | "string"
  | "comment"
  | "number"
  | "builtin"
  | "constant";

interface Token {
  text: string;
  kind: TokenKind;
}

const KEYWORDS = new Set([
  "False",
  "None",
  "True",
  "and",
  "as",
  "assert",
  "async",
  "await",
  "break",
  "class",
  "continue",
  "def",
  "del",
  "elif",
  "else",
  "except",
  "finally",
  "for",
  "from",
  "global",
  "if",
  "import",
  "in",
  "is",
  "lambda",
  "nonlocal",
  "not",
  "or",
  "pass",
  "raise",
  "return",
  "try",
  "while",
  "with",
  "yield",
]);
const CONSTANTS = new Set(["True", "False", "None"]);
const BUILTINS = new Set([
  "abs",
  "all",
  "any",
  "bool",
  "dict",
  "enumerate",
  "float",
  "input",
  "int",
  "len",
  "list",
  "map",
  "max",
  "min",
  "open",
  "print",
  "range",
  "reversed",
  "round",
  "set",
  "sorted",
  "str",
  "sum",
  "tuple",
  "zip",
]);

const textareaRef = ref<HTMLTextAreaElement | null>(null);
const scrollTop = ref(0);
const scrollLeft = ref(0);
const focused = ref(false);

function expandTabs(line: string): string {
  if (!line.includes("\t")) return line;
  let output = "";
  for (const character of line) {
    if (character === "\t") {
      output += " ".repeat(4 - (output.length % 4));
    } else {
      output += character;
    }
  }
  return output;
}

function tokenizeLine(line: string): Token[] {
  const tokens: Token[] = [];
  const push = (text: string, kind: TokenKind): void => {
    if (text.length > 0) tokens.push({ text, kind });
  };
  let index = 0;
  while (index < line.length) {
    const character = line[index]!;
    if (character === "#") {
      push(line.slice(index), "comment");
      break;
    }
    if (character === '"' || character === "'") {
      const triple = line.slice(index, index + 3) === character.repeat(3);
      const quote = triple ? character.repeat(3) : character;
      let end = index + quote.length;
      while (end < line.length) {
        if (line[end] === "\\") {
          end += 2;
          continue;
        }
        if (line.startsWith(quote, end)) {
          end += quote.length;
          break;
        }
        end += 1;
      }
      const clipped = Math.min(end, line.length);
      push(line.slice(index, clipped), "string");
      index = clipped;
      continue;
    }
    if (/[0-9]/.test(character)) {
      let end = index + 1;
      while (end < line.length && /[0-9A-Za-z_.]/.test(line[end]!)) {
        end += 1;
      }
      push(line.slice(index, end), "number");
      index = end;
      continue;
    }
    if (/[A-Za-z_]/.test(character)) {
      let end = index + 1;
      while (end < line.length && /[A-Za-z0-9_]/.test(line[end]!)) {
        end += 1;
      }
      const word = line.slice(index, end);
      let kind: TokenKind = "plain";
      if (CONSTANTS.has(word)) kind = "constant";
      else if (KEYWORDS.has(word)) kind = "keyword";
      else if (BUILTINS.has(word)) kind = "builtin";
      push(word, kind);
      index = end;
      continue;
    }
    let end = index + 1;
    while (end < line.length && /[^A-Za-z0-9_'"#]/.test(line[end]!)) {
      if (line[end] === '"' || line[end] === "'" || line[end] === "#") break;
      if (/[0-9]/.test(line[end]!)) break;
      if (/[A-Za-z_]/.test(line[end]!)) break;
      end += 1;
    }
    push(line.slice(index, end), "plain");
    index = end;
  }
  return tokens;
}

const lines = computed<Token[][]>(() =>
  props.modelValue.split("\n").map((line) => tokenizeLine(expandTabs(line))),
);
const lineCount = computed(() => lines.value.length);
const gutterStyle = computed(() => ({
  width: `${Math.max(2, String(lineCount.value).length) * 8 + 24}px`,
}));
const highlightStyle = computed(() => ({
  transform: `translate(${-scrollLeft.value}px, ${-scrollTop.value}px)`,
}));
const gutterInnerStyle = computed(() => ({
  transform: `translateY(${-scrollTop.value}px)`,
}));

function onScroll(): void {
  const element = textareaRef.value;
  if (!element) return;
  scrollTop.value = element.scrollTop;
  scrollLeft.value = element.scrollLeft;
}

function onInput(event: Event): void {
  emit("update:modelValue", (event.target as HTMLTextAreaElement).value);
}

function onFocus(): void {
  focused.value = true;
}

function onBlur(): void {
  focused.value = false;
}

function onRootClick(event: MouseEvent): void {
  if (props.disabled) return;
  const target = event.target as HTMLElement | null;
  if (target === textareaRef.value) return;
  textareaRef.value?.focus();
}

function applyValue(next: string, selectionStart: number, selectionEnd: number): void {
  const element = textareaRef.value;
  if (!element) return;
  element.value = next;
  emit("update:modelValue", next);
  void nextTick(() => {
    const target = textareaRef.value;
    if (!target) return;
    target.focus();
    target.setSelectionRange(selectionStart, selectionEnd);
  });
}

const INDENT = "    ";

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== "Tab" || props.disabled) return;
  event.preventDefault();
  const element = textareaRef.value;
  if (!element) return;
  const value = element.value;
  const start = element.selectionStart;
  const end = element.selectionEnd;
  const lineStart = value.lastIndexOf("\n", Math.max(0, start - 1)) + 1;
  if (!event.shiftKey) {
    if (start === end) {
      const next = value.slice(0, start) + INDENT + value.slice(end);
      applyValue(next, start + INDENT.length, start + INDENT.length);
      return;
    }
    const block = value.slice(lineStart, end);
    const lineCountInBlock = block.split("\n").length;
    const shifted = block.replace(/^/gm, INDENT);
    const next = value.slice(0, lineStart) + shifted + value.slice(end);
    applyValue(
      next,
      start + INDENT.length,
      end + INDENT.length * lineCountInBlock,
    );
    return;
  }
  const block = value.slice(lineStart, end);
  let removedFirst = 0;
  let removedTotal = 0;
  const dedented = block
    .split("\n")
    .map((line, index) => {
      const match = /^ {1,4}/.exec(line);
      const removed = match ? match[0].length : 0;
      if (index === 0) removedFirst = removed;
      removedTotal += removed;
      return line.slice(removed);
    })
    .join("\n");
  if (removedTotal === 0) return;
  const next = value.slice(0, lineStart) + dedented + value.slice(end);
  const nextStart = Math.max(lineStart, start - removedFirst);
  const nextEnd = Math.max(nextStart, end - removedTotal);
  applyValue(next, nextStart, nextEnd);
}
</script>

<template>
  <div
    class="code-editor"
    :class="[
      `code-editor--${variant}`,
      { 'is-focused': focused, 'is-disabled': disabled },
    ]"
    @click="onRootClick"
  >
    <div class="code-editor__gutter" :style="gutterStyle" aria-hidden="true">
      <div class="code-editor__gutter-inner" :style="gutterInnerStyle">
        <span v-for="lineNumber in lineCount" :key="lineNumber" class="code-editor__lineno">{{ lineNumber }}</span>
      </div>
    </div>
    <div class="code-editor__surface">
      <pre class="code-editor__highlight" aria-hidden="true"><code class="code-editor__code" :style="highlightStyle"><div v-for="(line, index) in lines" :key="index" class="code-editor__line"><span v-for="(token, tokenIndex) in line" :key="tokenIndex" :class="`code-editor__token code-editor__token--${token.kind}`">{{ token.text }}</span></div></code></pre>
      <textarea
        ref="textareaRef"
        class="code-editor__input"
        :class="inputClass"
        :value="modelValue"
        :aria-label="label"
        :disabled="disabled"
        spellcheck="false"
        autocapitalize="off"
        autocomplete="off"
        wrap="off"
        @input="onInput"
        @scroll="onScroll"
        @keydown="onKeydown"
        @focus="onFocus"
        @blur="onBlur"
      ></textarea>
      <span
        v-if="placeholder && modelValue === ''"
        class="code-editor__placeholder"
        aria-hidden="true"
      >
        {{ placeholder }}
      </span>
    </div>
  </div>
</template>
