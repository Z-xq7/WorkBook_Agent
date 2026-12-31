<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { buildHomeWhispers } from "@/utils/homeWhisper";

const props = defineProps<{ now: Date }>();

const ROTATE_INTERVAL_MS = 14_000;

const messages = computed(() => buildHomeWhispers(props.now));
const index = ref(0);
const open = ref(true);
const current = computed(() => messages.value[index.value % messages.value.length] ?? "");

let rotateTimer: number | undefined;

function nextWhisper(): void {
  if (messages.value.length === 0) return;
  index.value = (index.value + 1) % messages.value.length;
}

function close(): void {
  open.value = false;
}

function reopen(): void {
  open.value = true;
}

watch(messages, () => {
  // 跨时段后回到当前时段的彩蛋，而不是继续轮转旧列表。
  index.value = 0;
});

onMounted(() => {
  rotateTimer = window.setInterval(() => {
    if (open.value) nextWhisper();
  }, ROTATE_INTERVAL_MS);
});

onBeforeUnmount(() => {
  if (rotateTimer !== undefined) {
    window.clearInterval(rotateTimer);
  }
});
</script>

<template>
  <aside
    class="home-whisper"
    :class="{ 'home-whisper--closed': !open }"
    aria-label="学习小纸条"
  >
    <template v-if="open">
      <div class="home-whisper__head">
        <span class="home-whisper__icon" aria-hidden="true">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.7"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M6.5 4.5h8.2l3.8 3.8v11.2h-12z" />
            <path d="M14.7 4.5v3.8h3.8" />
            <path d="M9.2 12.2h5.6M9.2 15.4h3.8" />
          </svg>
        </span>
        <strong>学习小纸条</strong>
        <button
          class="home-whisper__close"
          type="button"
          aria-label="收起学习小纸条"
          @click="close"
        >
          ×
        </button>
      </div>
      <p :key="index" class="home-whisper__text">{{ current }}</p>
      <div class="home-whisper__actions">
        <button class="home-whisper__next" type="button" @click="nextWhisper">
          换一句
        </button>
      </div>
    </template>
    <button
      v-else
      class="home-whisper__reopen"
      type="button"
      aria-label="展开学习小纸条"
      @click="reopen"
    >
      学习小纸条
    </button>
  </aside>
</template>
