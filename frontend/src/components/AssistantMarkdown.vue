<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";

import { copyText } from "@/utils/clipboard";
import { renderMarkdown } from "@/utils/markdown";

const props = defineProps<{ content: string }>();

const html = computed(() => renderMarkdown(props.content));
const root = ref<HTMLElement | null>(null);
const copyTimers = new Map<HTMLElement, number>();

onBeforeUnmount(() => {
  for (const timer of copyTimers.values()) window.clearTimeout(timer);
  copyTimers.clear();
});

async function onClick(event: MouseEvent): Promise<void> {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;
  const button = target.closest<HTMLButtonElement>("[data-copy-code]");
  if (!button) return;
  const block = button.closest(".md-code-block");
  const code = block?.querySelector("pre code");
  if (!code) return;
  const ok = await copyText(code.textContent ?? "");
  if (!ok) return;
  button.textContent = "已复制";
  const existing = copyTimers.get(button);
  if (existing) window.clearTimeout(existing);
  copyTimers.set(
    button,
    window.setTimeout(() => {
      button.textContent = "复制代码";
      copyTimers.delete(button);
    }, 1500),
  );
}
</script>

<template>
  <div ref="root" class="assistant-md" @click="onClick" v-html="html"></div>
</template>
