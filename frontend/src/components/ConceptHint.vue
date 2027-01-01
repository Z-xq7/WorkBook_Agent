<script setup lang="ts">
import { ref } from "vue";

const props = defineProps<{ name: string; text: string }>();

const STORAGE_PREFIX = "workbook.concept.";

function readDismissed(): boolean {
  try {
    return window.localStorage.getItem(STORAGE_PREFIX + props.name) === "1";
  } catch {
    return false;
  }
}

const dismissed = ref(readDismissed());

function dismiss(): void {
  dismissed.value = true;
  try {
    window.localStorage.setItem(STORAGE_PREFIX + props.name, "1");
  } catch {
    // 本地存储不可用时仅在当前页面隐藏
  }
}
</script>

<template>
  <p v-if="!dismissed" class="concept-hint" :data-concept="name" role="note">
    <span class="concept-hint__text">{{ text }}</span>
    <button
      class="concept-hint__close"
      type="button"
      :aria-label="`知道了：${name}`"
      @click="dismiss"
    >
      知道了
    </button>
  </p>
</template>
