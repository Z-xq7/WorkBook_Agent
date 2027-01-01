<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import {
  HOME_WHISPER_KIND_LABELS,
  buildHomeWhispers,
  classifyHomeWhisper,
  homeWhisperMood,
  type HomeWhisperKind,
  type HomeWhisperMood,
} from "@/utils/homeWhisper";

const props = defineProps<{ now: Date }>();

const ROTATE_INTERVAL_MS = 14_000;
const ASSET_ROOT = "/assistant";

interface SpriteFrame {
  readonly src: string;
  readonly duration: number;
}

function asset(name: string): string {
  return `${ASSET_ROOT}/${name}.webp`;
}

const AVATAR_SRC = asset("avatar");
const FX_SPARKLES = asset("fx_sparkles");
const FX_CONFETTI = asset("fx_confetti");

const MOOD_FRAMES: Record<HomeWhisperMood, readonly SpriteFrame[]> = {
  greet: [
    { src: asset("idle"), duration: 210 },
    { src: asset("greet_02"), duration: 220 },
    { src: asset("idle"), duration: 180 },
    { src: asset("greet_03"), duration: 260 },
  ],
  think: [
    { src: asset("think_01"), duration: 640 },
    { src: asset("think_02"), duration: 640 },
  ],
  celebrate: [
    { src: asset("celebrate_01"), duration: 170 },
    { src: asset("celebrate_02"), duration: 180 },
    { src: asset("celebrate_02"), duration: 170 },
    { src: asset("celebrate_03"), duration: 360 },
  ],
  encourage: [
    { src: asset("encourage_01"), duration: 760 },
    { src: asset("encourage_02"), duration: 820 },
  ],
};

const PRELOAD_SOURCES = Array.from(
  new Set([
    ...Object.values(MOOD_FRAMES).flatMap((frames) => frames.map((frame) => frame.src)),
    AVATAR_SRC,
    FX_SPARKLES,
    FX_CONFETTI,
  ]),
);

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

const messages = computed(() => buildHomeWhispers(props.now));
const index = ref(0);
const open = ref(true);
const current = computed(
  () => messages.value[index.value % messages.value.length] ?? "",
);
const kind = computed<HomeWhisperKind>(() => classifyHomeWhisper(current.value));
const kindLabel = computed(() => HOME_WHISPER_KIND_LABELS[kind.value]);
const mood = computed<HomeWhisperMood>(() => homeWhisperMood(current.value));
const frames = computed<readonly SpriteFrame[]>(
  () => MOOD_FRAMES[mood.value] ?? MOOD_FRAMES.greet,
);
const reducedMotion = ref(prefersReducedMotion());
const frameIndex = ref(0);
const spriteSrc = computed(() => {
  const list = frames.value;
  if (reducedMotion.value) return (list[0] ?? MOOD_FRAMES.greet[0]).src;
  return (list[frameIndex.value % list.length] ?? list[0]).src;
});

let rotateTimer: number | undefined;
let frameTimer: number | undefined;
let motionQuery: MediaQueryList | undefined;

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

function stopFrameTimer(): void {
  if (frameTimer !== undefined) {
    window.clearTimeout(frameTimer);
    frameTimer = undefined;
  }
}

function scheduleFrame(duration?: number): void {
  stopFrameTimer();
  if (!open.value || reducedMotion.value) return;
  const list = frames.value;
  if (list.length <= 1) return;
  const active = list[frameIndex.value % list.length] ?? list[0];
  frameTimer = window.setTimeout(() => {
    const nextList = frames.value;
    frameIndex.value = (frameIndex.value + 1) % nextList.length;
    const nextFrame = nextList[frameIndex.value % nextList.length] ?? nextList[0];
    scheduleFrame(nextFrame.duration);
  }, duration ?? active.duration);
}

function preloadSprites(): void {
  if (typeof Image === "undefined") return;
  for (const src of PRELOAD_SOURCES) {
    const image = new Image();
    image.src = src;
  }
}

function onMotionPreferenceChange(event: MediaQueryListEvent): void {
  reducedMotion.value = event.matches;
}

watch(messages, () => {
  // 跨时段后回到当前时段的彩蛋，而不是继续轮转旧列表。
  index.value = 0;
});

watch([current, open, reducedMotion], () => {
  frameIndex.value = 0;
  stopFrameTimer();
  if (open.value && !reducedMotion.value) {
    scheduleFrame(frames.value[0]?.duration ?? 300);
  }
}, { immediate: true });

onMounted(() => {
  preloadSprites();
  if (typeof window.matchMedia === "function") {
    motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    reducedMotion.value = motionQuery.matches;
    motionQuery.addEventListener?.("change", onMotionPreferenceChange);
  }
  rotateTimer = window.setInterval(() => {
    if (open.value) nextWhisper();
  }, ROTATE_INTERVAL_MS);
});

onBeforeUnmount(() => {
  if (rotateTimer !== undefined) {
    window.clearInterval(rotateTimer);
  }
  stopFrameTimer();
  motionQuery?.removeEventListener?.("change", onMotionPreferenceChange);
});
</script>

<template>
  <aside
    class="home-whisper"
    :class="{
      'home-whisper--closed': !open,
      [`home-whisper--${mood}`]: open,
    }"
    :data-kind="kind"
    :data-mood="mood"
    aria-label="学习小纸条"
  >
    <template v-if="open">
      <div class="home-whisper__mascot" aria-hidden="true">
        <img
          v-if="mood === 'celebrate'"
          class="home-whisper__fx home-whisper__fx--confetti"
          :src="FX_CONFETTI"
          alt=""
          width="512"
          height="512"
          draggable="false"
        />
        <img
          v-else-if="mood === 'think' || mood === 'encourage'"
          class="home-whisper__fx home-whisper__fx--sparkles"
          :src="FX_SPARKLES"
          alt=""
          width="512"
          height="512"
          draggable="false"
        />
        <img
          class="home-whisper__sprite"
          :src="spriteSrc"
          alt=""
          width="640"
          height="800"
          draggable="false"
        />
      </div>
      <div class="home-whisper__bubble">
        <svg class="home-whisper__tail" viewBox="0 0 12 18" aria-hidden="true">
          <path class="home-whisper__tail-fill" d="M12 0 1 9l11 9z" />
          <path class="home-whisper__tail-line" d="M10 1 2 9l8 8" />
        </svg>
        <div class="home-whisper__head">
          <span class="home-whisper__name">页页</span>
          <strong>学习小纸条</strong>
          <span class="home-whisper__kind">{{ kindLabel }}</span>
          <button
            class="home-whisper__close"
            type="button"
            aria-label="收起学习小纸条"
            @click="close"
          >
            ×
          </button>
        </div>
        <p :key="`${index}:${current}`" class="home-whisper__text">{{ current }}</p>
        <div class="home-whisper__actions">
          <span class="home-whisper__auto">14 秒自动换一句</span>
          <button class="home-whisper__next" type="button" @click="nextWhisper">
            换一句
          </button>
        </div>
      </div>
    </template>
    <button
      v-else
      class="home-whisper__reopen"
      type="button"
      aria-label="展开学习小纸条"
      @click="reopen"
    >
      <img
        class="home-whisper__reopen-avatar"
        :src="AVATAR_SRC"
        alt=""
        width="512"
        height="512"
        draggable="false"
        aria-hidden="true"
      />
      <span>学习小纸条</span>
    </button>
  </aside>
</template>
