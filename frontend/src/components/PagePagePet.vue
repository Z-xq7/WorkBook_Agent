<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { beijingHour } from "@/utils/beijingTime";
import {
  PET_ACTION_META,
  PET_AMBIENT_MAX_MS,
  PET_AMBIENT_MIN_MS,
  PET_ANGRY_DELAY_MS,
  PET_ANGRY_SPEECHES,
  PET_ANGRY_VISIBLE_MS,
  PET_AVATAR_SRC,
  PET_CLICK_SPEECHES,
  PET_DRAG_SPEECHES,
  PET_FX_CONFETTI,
  PET_FX_SPARKLES,
  PET_HEIGHT,
  PET_IGNORED_ANGRY_THRESHOLD,
  PET_INITIAL_SPEECH_DELAY_MS,
  PET_LONELY_LINES,
  PET_REACTION_VISIBLE_MS,
  PET_SPEECH_GAP_MAX_MS,
  PET_SPEECH_GAP_MIN_MS,
  PET_SPEECH_KIND_LABELS,
  PET_SPEECH_VISIBLE_MS,
  PET_STORAGE_ENABLED,
  PET_STORAGE_POSITION,
  PET_WIDTH,
  buildPetSpeechPool,
  isSpeechHoldAction,
  pickFrom,
  pickPetSpeech,
  type PetAction,
  type PetSpeech,
} from "@/utils/pagePagePet";

const props = defineProps<{ random?: () => number; path?: string }>();

type SpeechSource = "auto" | "restore" | "click" | "drag" | "angry";

const MARGIN = 12;
const DRAG_THRESHOLD = 4;

function rand(): number {
  const value = (props.random ?? Math.random)();
  if (!Number.isFinite(value)) return 0;
  return Math.min(Math.max(value, 0), 0.999999);
}

function randomBetween(min: number, max: number): number {
  return Math.round(min + rand() * (max - min));
}

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

function storageGet(key: string): string | null {
  try {
    if (typeof localStorage === "undefined") return null;
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function storageSet(key: string, value: string): void {
  try {
    if (typeof localStorage !== "undefined") localStorage.setItem(key, value);
  } catch {
    // 本地存储不可用时仅放弃持久化，不影响桌宠运行。
  }
}

function readStoredPosition(): { x: number; y: number } | null {
  const raw = storageGet(PET_STORAGE_POSITION);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as { x?: unknown; y?: unknown };
    if (typeof parsed.x !== "number" || typeof parsed.y !== "number") return null;
    if (!Number.isFinite(parsed.x) || !Number.isFinite(parsed.y)) return null;
    return { x: parsed.x, y: parsed.y };
  } catch {
    return null;
  }
}

function viewportSize(): { width: number; height: number } {
  if (typeof window === "undefined") return { width: 1280, height: 800 };
  return { width: window.innerWidth || 1280, height: window.innerHeight || 800 };
}

function clampPosition(nextX: number, nextY: number): { x: number; y: number } {
  const { width, height } = viewportSize();
  const maxX = Math.max(MARGIN, width - PET_WIDTH - MARGIN);
  const maxY = Math.max(MARGIN, height - PET_HEIGHT - MARGIN);
  return {
    x: Math.min(Math.max(nextX, MARGIN), maxX),
    y: Math.min(Math.max(nextY, MARGIN), maxY),
  };
}

function currentPath(): string {
  if (typeof props.path === "string" && props.path) return props.path;
  return typeof window !== "undefined" ? window.location.pathname : "";
}

function isAssistantRoute(path: string): boolean {
  return /^\/assistant(?:\/|$)/.test(path);
}

function isExerciseRoute(path: string): boolean {
  return /^\/exercises\/[^/]+$/.test(path);
}

function domRect(selector: string): DOMRect | null {
  if (typeof document === "undefined") return null;
  const element = document.querySelector<HTMLElement>(selector);
  if (!element || typeof element.getBoundingClientRect !== "function") return null;
  const rect = element.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0 ? rect : null;
}

/**
 * 学习助手与作答页有全屏输入区或底部吸底操作栏，默认落点会盖住模型选择、发送或提交按钮。
 * 未手动拖动过桌宠时，让它默认停在这两页右侧栏的留白里；手动拖动后始终尊重用户位置。
 */
function defaultPosition(): { x: number; y: number } {
  const { width, height } = viewportSize();
  const path = currentPath();

  if (isAssistantRoute(path)) {
    const sidebar = domRect(".assistant-sidebar");
    if (sidebar) {
      return clampPosition(
        sidebar.right - PET_WIDTH - 10,
        Math.min(sidebar.bottom, height) - PET_HEIGHT - 26,
      );
    }
  }

  if (isExerciseRoute(path)) {
    const controls = domRect(".exercise-controls--sticky");
    if (controls) {
      const side = domRect(".exercise-side");
      const rightEdge = side ? side.right : width - 24;
      return clampPosition(
        rightEdge - PET_WIDTH - 6,
        controls.top - PET_HEIGHT - 8,
      );
    }
  }

  return clampPosition(width - PET_WIDTH - 30, height - PET_HEIGHT - 26);
}

function defaultAnchorReady(): boolean {
  const path = currentPath();
  if (isAssistantRoute(path)) return domRect(".assistant-sidebar") !== null;
  if (isExerciseRoute(path)) return domRect(".exercise-controls--sticky") !== null;
  return true;
}

const enabled = ref(storageGet(PET_STORAGE_ENABLED) !== "0");
const reducedMotion = ref(prefersReducedMotion());

let hasCustomPosition = false;
const storedPosition = readStoredPosition();
const initialPosition = storedPosition
  ? clampPosition(storedPosition.x, storedPosition.y)
  : defaultPosition();
if (storedPosition) hasCustomPosition = true;
const x = ref(initialPosition.x);
const y = ref(initialPosition.y);

const transientAction = ref<PetAction | null>(null);
const dragging = ref(false);
const bubble = ref<PetSpeech | null>(null);
const bubbleSource = ref<SpeechSource | null>(null);

const speechMood = computed<PetAction | null>(() => {
  if (!bubble.value) return null;
  return isSpeechHoldAction(bubble.value.action) ? bubble.value.action : null;
});

const displayAction = computed<PetAction>(() => {
  if (dragging.value) return "drag";
  if (transientAction.value) return transientAction.value;
  if (speechMood.value) return speechMood.value;
  return "idle";
});

const actionMeta = computed(() => PET_ACTION_META[displayAction.value]);
const bubbleKindLabel = computed(() =>
  bubble.value ? PET_SPEECH_KIND_LABELS[bubble.value.kind] : "",
);

const frameIndex = ref(0);
const currentFrame = computed(() =>
  reducedMotion.value ? 0 : frameIndex.value % actionMeta.value.frames,
);
const spriteStyle = computed(() => {
  const meta = actionMeta.value;
  const position =
    meta.frames > 1 ? (currentFrame.value / (meta.frames - 1)) * 100 : 0;
  return {
    backgroundImage: `url(${meta.src})`,
    backgroundSize: `${meta.frames * 100}% 100%`,
    backgroundPosition: `${position}% 0%`,
  };
});

const showSparkles = computed(
  () => displayAction.value === "think" || displayAction.value === "encourage",
);
const showConfetti = computed(() => displayAction.value === "celebrate");
const showSleepFx = computed(() => displayAction.value === "sleep");
const showAngerFx = computed(() => displayAction.value === "angry");
const showBoredFx = computed(() => displayAction.value === "bored");
const showLonelyFx = computed(() => displayAction.value === "lonely");

const rootStyle = computed(() => ({
  left: `${x.value}px`,
  top: `${y.value}px`,
  width: `${PET_WIDTH}px`,
  height: `${PET_HEIGHT}px`,
}));

const bubbleBelow = computed(() => y.value < 210);
const bubbleAlignLeft = computed(() => x.value < 300);

// 计时器与交互内部状态。
let frameTimer: number | undefined;
let transientTimer: number | undefined;
let speechHideTimer: number | undefined;
let speechNextTimer: number | undefined;
let angryTimer: number | undefined;
let ambientTimer: number | undefined;
let preloadTimer: number | undefined;
let clearClickSuppressionTimer: number | undefined;
let motionQuery: MediaQueryList | undefined;
let defaultAnchorObserver: MutationObserver | null = null;
let defaultAnchorStopTimer: number | undefined;

let bubbleAwaiting = false;
let interactedSinceShow = true;
let ignoredStreak = 0;
let lastAutoSpeechText: string | null = null;
let suppressClick = false;

let dragCandidate = false;
let dragPointerId: number | null = null;
let dragStart = { x: 0, y: 0, originX: 0, originY: 0 };

function stopFrameTimer(): void {
  if (frameTimer !== undefined) {
    window.clearTimeout(frameTimer);
    frameTimer = undefined;
  }
}

function scheduleFrame(): void {
  stopFrameTimer();
  if (typeof window === "undefined" || !enabled.value || reducedMotion.value) return;
  const meta = actionMeta.value;
  if (meta.frames <= 1) return;
  frameTimer = window.setTimeout(() => {
    frameTimer = undefined;
    const activeMeta = PET_ACTION_META[displayAction.value];
    if (!activeMeta.loop && frameIndex.value >= activeMeta.frames - 1) return;
    frameIndex.value = (frameIndex.value + 1) % activeMeta.frames;
    scheduleFrame();
  }, meta.frameMs);
}

function clearTransientTimer(): void {
  if (transientTimer !== undefined) {
    window.clearTimeout(transientTimer);
    transientTimer = undefined;
  }
}

function stopTransient(): void {
  clearTransientTimer();
  transientAction.value = null;
}

function playTransient(action: PetAction, durationMs?: number): void {
  stopTransient();
  if (!enabled.value) return;
  const meta = PET_ACTION_META[action];
  transientAction.value = action;
  transientTimer = window.setTimeout(() => {
    transientTimer = undefined;
    if (transientAction.value === action) transientAction.value = null;
  }, durationMs ?? meta.durationMs);
}

function clearSpeechHideTimer(): void {
  if (speechHideTimer !== undefined) {
    window.clearTimeout(speechHideTimer);
    speechHideTimer = undefined;
  }
}

function clearSpeechNextTimer(): void {
  if (speechNextTimer !== undefined) {
    window.clearTimeout(speechNextTimer);
    speechNextTimer = undefined;
  }
}

function clearAngryTimer(): void {
  if (angryTimer !== undefined) {
    window.clearTimeout(angryTimer);
    angryTimer = undefined;
  }
}

function clearAmbientTimer(): void {
  if (ambientTimer !== undefined) {
    window.clearTimeout(ambientTimer);
    ambientTimer = undefined;
  }
}

interface ShowSpeechOptions {
  source: SpeechSource;
  awaiting: boolean;
  durationMs?: number;
}

function showSpeech(entry: PetSpeech, options: ShowSpeechOptions): void {
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  stopTransient();
  bubble.value = entry;
  bubbleSource.value = options.source;
  bubbleAwaiting = options.awaiting;
  interactedSinceShow = false;
  if (!isSpeechHoldAction(entry.action)) {
    playTransient(entry.action);
  }
  const duration = options.durationMs ?? PET_SPEECH_VISIBLE_MS;
  speechHideTimer = window.setTimeout(() => {
    speechHideTimer = undefined;
    onSpeechTimeout();
  }, duration);
}

function onSpeechTimeout(): void {
  const ignored = bubbleAwaiting && !interactedSinceShow;
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  if (ignored) {
    ignoredStreak += 1;
    if (ignoredStreak >= PET_IGNORED_ANGRY_THRESHOLD) {
      ignoredStreak = 0;
      scheduleAngry();
      return;
    }
  }
  scheduleNextSpeech();
}

function scheduleNextSpeech(delayMs?: number): void {
  clearSpeechNextTimer();
  if (!enabled.value) return;
  const delay =
    delayMs ?? randomBetween(PET_SPEECH_GAP_MIN_MS, PET_SPEECH_GAP_MAX_MS);
  speechNextTimer = window.setTimeout(() => {
    speechNextTimer = undefined;
    if (!enabled.value) return;
    if (bubble.value) {
      scheduleNextSpeech();
      return;
    }
    showAutoSpeech();
  }, delay);
}

function showAutoSpeech(initial = false, source: "auto" | "restore" = "auto"): void {
  if (!enabled.value) return;
  const pool = buildPetSpeechPool(new Date());
  if (pool.length === 0) return;
  const entry = initial
    ? pool[0]
    : pickPetSpeech(pool, lastAutoSpeechText, rand);
  if (!entry) return;
  lastAutoSpeechText = entry.text;
  showSpeech(entry, {
    source: initial ? source : "auto",
    awaiting: true,
    durationMs: PET_SPEECH_VISIBLE_MS,
  });
}

function scheduleInitialSpeech(delay = PET_INITIAL_SPEECH_DELAY_MS, source: "auto" | "restore" = "auto"): void {
  clearSpeechNextTimer();
  if (!enabled.value) return;
  speechNextTimer = window.setTimeout(() => {
    speechNextTimer = undefined;
    if (!enabled.value) return;
    if (bubble.value) {
      scheduleNextSpeech();
      return;
    }
    showAutoSpeech(true, source);
  }, delay);
}

function scheduleAngry(): void {
  clearAngryTimer();
  if (!enabled.value) return;
  angryTimer = window.setTimeout(() => {
    angryTimer = undefined;
    if (!enabled.value) return;
    if (bubble.value) {
      scheduleNextSpeech();
      return;
    }
    const entry = pickFrom(PET_ANGRY_SPEECHES, rand);
    if (!entry) {
      scheduleNextSpeech();
      return;
    }
    showSpeech(entry, {
      source: "angry",
      awaiting: false,
      durationMs: PET_ANGRY_VISIBLE_MS,
    });
  }, PET_ANGRY_DELAY_MS);
}

function runLonelyMoment(): void {
  const line = pickFrom(PET_LONELY_LINES, rand);
  if (!line) return;
  showSpeech(
    { text: line, kind: "chat", action: "lonely" },
    { source: "auto", awaiting: true, durationMs: PET_SPEECH_VISIBLE_MS },
  );
}

function runAmbient(): void {
  if (!enabled.value || typeof window === "undefined") return;
  if (
    !reducedMotion.value &&
    !dragging.value &&
    !transientAction.value &&
    !bubble.value
  ) {
    const hour = beijingHour(new Date());
    const roll = rand();
    if ((hour < 5 || hour >= 22) && roll < 0.45) {
      playTransient("sleep", 5_600);
    } else if (roll < 0.3) {
      playTransient("play", PET_ACTION_META.play.durationMs + 250);
    } else if (roll < 0.58) {
      playTransient("bored", 4_200);
    } else if (roll < 0.78) {
      runLonelyMoment();
    } else {
      playTransient("encourage", 2_800);
    }
  }
  scheduleAmbient();
}

function scheduleAmbient(delayMs?: number): void {
  clearAmbientTimer();
  if (typeof window === "undefined" || !enabled.value || reducedMotion.value) return;
  const delay = delayMs ?? randomBetween(PET_AMBIENT_MIN_MS, PET_AMBIENT_MAX_MS);
  ambientTimer = window.setTimeout(() => {
    ambientTimer = undefined;
    runAmbient();
  }, delay);
}

function pat(): void {
  if (!enabled.value) return;
  if (suppressClick) {
    suppressClick = false;
    return;
  }
  interactedSinceShow = true;
  ignoredStreak = 0;
  clearAngryTimer();
  const entry = pickFrom(PET_CLICK_SPEECHES, rand);
  if (!entry) return;
  showSpeech(entry, {
    source: "click",
    awaiting: false,
    durationMs: PET_REACTION_VISIBLE_MS,
  });
}

function persistPosition(): void {
  storageSet(
    PET_STORAGE_POSITION,
    JSON.stringify({ x: Math.round(x.value), y: Math.round(y.value) }),
  );
}

function clearDefaultAnchorWatch(): void {
  if (defaultAnchorObserver) {
    defaultAnchorObserver.disconnect();
    defaultAnchorObserver = null;
  }
  if (defaultAnchorStopTimer !== undefined) {
    window.clearTimeout(defaultAnchorStopTimer);
    defaultAnchorStopTimer = undefined;
  }
}

function applyDefaultPosition(): void {
  if (hasCustomPosition) return;
  const next = defaultPosition();
  x.value = next.x;
  y.value = next.y;
}

/** 路由切换后按目标页的留白重新落位；目标页异步渲染时等锚点元素出现再落位。 */
function syncDefaultPosition(): void {
  clearDefaultAnchorWatch();
  if (hasCustomPosition || !enabled.value) return;
  applyDefaultPosition();
  if (defaultAnchorReady() || typeof window === "undefined") return;
  const anchorRoot =
    (typeof document !== "undefined" &&
      (document.querySelector<HTMLElement>(".app-main") ?? document.body)) ||
    null;
  if (!anchorRoot || typeof MutationObserver === "undefined") return;
  defaultAnchorObserver = new MutationObserver(() => {
    if (hasCustomPosition || !enabled.value) {
      clearDefaultAnchorWatch();
      return;
    }
    if (!defaultAnchorReady()) return;
    clearDefaultAnchorWatch();
    applyDefaultPosition();
  });
  defaultAnchorObserver.observe(anchorRoot, { childList: true, subtree: true });
  defaultAnchorStopTimer = window.setTimeout(clearDefaultAnchorWatch, 6_000);
}

function onResize(): void {
  const next = hasCustomPosition
    ? clampPosition(x.value, y.value)
    : defaultPosition();
  x.value = next.x;
  y.value = next.y;
}

function removeDragListeners(): void {
  if (typeof window === "undefined") return;
  window.removeEventListener("pointermove", onPointerMove);
  window.removeEventListener("pointerup", onPointerUp);
  window.removeEventListener("pointercancel", onPointerCancel);
}

function onPointerDown(event: PointerEvent): void {
  if (!enabled.value) return;
  if (typeof event.button === "number" && event.button !== 0) return;
  dragCandidate = true;
  dragPointerId = typeof event.pointerId === "number" ? event.pointerId : null;
  dragStart = {
    x: Number.isFinite(event.clientX) ? event.clientX : 0,
    y: Number.isFinite(event.clientY) ? event.clientY : 0,
    originX: x.value,
    originY: y.value,
  };
  window.addEventListener("pointermove", onPointerMove, { passive: false });
  window.addEventListener("pointerup", onPointerUp);
  window.addEventListener("pointercancel", onPointerCancel);
}

function onPointerMove(event: PointerEvent): void {
  if (!dragCandidate) return;
  if (
    dragPointerId !== null &&
    typeof event.pointerId === "number" &&
    event.pointerId !== dragPointerId
  ) {
    return;
  }
  const clientX = Number.isFinite(event.clientX) ? event.clientX : 0;
  const clientY = Number.isFinite(event.clientY) ? event.clientY : 0;
  const dx = clientX - dragStart.x;
  const dy = clientY - dragStart.y;
  if (!dragging.value) {
    if (Math.hypot(dx, dy) < DRAG_THRESHOLD) return;
    dragging.value = true;
    hasCustomPosition = true;
    clearDefaultAnchorWatch();
    interactedSinceShow = true;
    ignoredStreak = 0;
    clearAngryTimer();
    clearSpeechHideTimer();
    clearSpeechNextTimer();
    stopTransient();
    bubble.value = null;
    bubbleSource.value = null;
    bubbleAwaiting = false;
  }
  event.preventDefault();
  const next = clampPosition(dragStart.originX + dx, dragStart.originY + dy);
  x.value = next.x;
  y.value = next.y;
}

function endDrag(cancelled: boolean): void {
  removeDragListeners();
  const wasDragging = dragging.value;
  dragCandidate = false;
  dragPointerId = null;
  if (!wasDragging) return;
  dragging.value = false;
  persistPosition();
  suppressClick = true;
  if (clearClickSuppressionTimer !== undefined) {
    window.clearTimeout(clearClickSuppressionTimer);
  }
  clearClickSuppressionTimer = window.setTimeout(() => {
    clearClickSuppressionTimer = undefined;
    suppressClick = false;
  }, 0);
  if (cancelled) return;
  const entry = pickFrom(PET_DRAG_SPEECHES, rand);
  if (!entry) return;
  showSpeech(entry, {
    source: "drag",
    awaiting: false,
    durationMs: PET_REACTION_VISIBLE_MS,
  });
}

function onPointerUp(): void {
  endDrag(false);
}

function onPointerCancel(): void {
  endDrag(true);
}

function closePet(): void {
  enabled.value = false;
  storageSet(PET_STORAGE_ENABLED, "0");
  clearDefaultAnchorWatch();
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  clearAngryTimer();
  clearAmbientTimer();
  stopTransient();
  removeDragListeners();
  dragging.value = false;
  dragCandidate = false;
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  ignoredStreak = 0;
  interactedSinceShow = true;
}

function restorePet(): void {
  if (enabled.value) return;
  enabled.value = true;
  storageSet(PET_STORAGE_ENABLED, "1");
  const next = hasCustomPosition
    ? clampPosition(x.value, y.value)
    : defaultPosition();
  x.value = next.x;
  y.value = next.y;
  if (!hasCustomPosition) syncDefaultPosition();
  scheduleInitialSpeech(380, "restore");
  scheduleAmbient();
}

function preloadAssets(): void {
  if (typeof Image === "undefined") return;
  const sources = new Set<string>([
    PET_AVATAR_SRC,
    PET_FX_SPARKLES,
    PET_FX_CONFETTI,
  ]);
  for (const meta of Object.values(PET_ACTION_META)) {
    sources.add(meta.src);
  }
  for (const src of sources) {
    const image = new Image();
    image.src = src;
  }
}

function onMotionPreferenceChange(event: MediaQueryListEvent): void {
  reducedMotion.value = event.matches;
}

watch(
  [displayAction, reducedMotion, enabled],
  () => {
    frameIndex.value = 0;
    scheduleFrame();
  },
  { immediate: true },
);

watch(
  () => props.path,
  () => {
    if (!enabled.value || hasCustomPosition) return;
    syncDefaultPosition();
  },
  { flush: "post" },
);

watch(reducedMotion, (reduced) => {
  if (reduced) {
    clearAmbientTimer();
  } else if (enabled.value) {
    scheduleAmbient();
  }
});

onMounted(() => {
  if (typeof window === "undefined") return;
  window.addEventListener("resize", onResize);
  syncDefaultPosition();
  if (typeof window.matchMedia === "function") {
    motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    reducedMotion.value = motionQuery.matches;
    motionQuery.addEventListener?.("change", onMotionPreferenceChange);
  }
  if (enabled.value) {
    scheduleInitialSpeech();
    scheduleAmbient();
  }
  preloadTimer = window.setTimeout(() => {
    preloadTimer = undefined;
    preloadAssets();
  }, 700);
});

onBeforeUnmount(() => {
  if (typeof window === "undefined") return;
  window.removeEventListener("resize", onResize);
  clearDefaultAnchorWatch();
  removeDragListeners();
  stopFrameTimer();
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  clearAngryTimer();
  clearAmbientTimer();
  clearTransientTimer();
  if (preloadTimer !== undefined) window.clearTimeout(preloadTimer);
  if (clearClickSuppressionTimer !== undefined) {
    window.clearTimeout(clearClickSuppressionTimer);
  }
  motionQuery?.removeEventListener?.("change", onMotionPreferenceChange);
});
</script>

<template>
  <aside
    v-if="enabled"
    class="page-page-pet"
    :class="{
      'page-page-pet--dragging': dragging,
      'page-page-pet--bubble-below': bubbleBelow,
      'page-page-pet--bubble-left': bubbleAlignLeft,
    }"
    :style="rootStyle"
    :data-action="displayAction"
    :data-bubble-source="bubbleSource ?? undefined"
    aria-label="桌面宠物页页"
  >
    <div class="page-page-pet__shadow" aria-hidden="true"></div>
    <button
      class="page-page-pet__mover"
      type="button"
      aria-label="页页桌宠：点击互动，按住拖动"
      @pointerdown="onPointerDown"
      @click="pat"
      @dragstart.prevent
    >
      <span class="page-page-pet__sprite-wrap" aria-hidden="true">
        <img
          v-if="showConfetti"
          class="page-page-pet__fx page-page-pet__fx--confetti"
          :src="PET_FX_CONFETTI"
          alt=""
          width="512"
          height="512"
          draggable="false"
        />
        <img
          v-else-if="showSparkles"
          class="page-page-pet__fx page-page-pet__fx--sparkles"
          :src="PET_FX_SPARKLES"
          alt=""
          width="512"
          height="512"
          draggable="false"
        />
        <span
          v-else-if="showSleepFx"
          class="page-page-pet__fx page-page-pet__fx--zzz"
        >
          <i>z</i><i>z</i><i>Z</i>
        </span>
        <svg
          v-else-if="showAngerFx"
          class="page-page-pet__fx page-page-pet__fx--anger"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2.4"
          stroke-linecap="round"
        >
          <path d="M4.5 4.5 9 9M19.5 4.5 15 9M4.5 19.5 9 15M19.5 19.5 15 15" />
        </svg>
        <span
          v-else-if="showBoredFx"
          class="page-page-pet__fx page-page-pet__fx--dots"
        >
          <i></i><i></i><i></i>
        </span>
        <svg
          v-else-if="showLonelyFx"
          class="page-page-pet__fx page-page-pet__fx--heart"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.9"
          stroke-linejoin="round"
        >
          <path d="M12 20s-7-4.4-7-9.3A4.2 4.2 0 0 1 12 7a4.2 4.2 0 0 1 7 3.7C19 15.6 12 20 12 20z" />
        </svg>
        <span
          class="page-page-pet__sprite"
          :style="spriteStyle"
          :data-frame="currentFrame"
        ></span>
      </span>
    </button>

    <div
      v-if="bubble"
      class="page-page-pet__bubble"
      :class="{
        'page-page-pet__bubble--align-left': bubbleAlignLeft,
        'page-page-pet__bubble--below': bubbleBelow,
      }"
      :data-kind="bubble.kind"
    >
      <div class="page-page-pet__bubble-head">
        <img
          class="page-page-pet__avatar"
          :src="PET_AVATAR_SRC"
          alt=""
          width="22"
          height="22"
          draggable="false"
        />
        <span class="page-page-pet__name">页页</span>
        <span class="page-page-pet__kind">{{ bubbleKindLabel }}</span>
        <button
          class="page-page-pet__close"
          type="button"
          aria-label="关掉页页"
          title="关掉页页"
          @click="closePet"
        >
          ×
        </button>
      </div>
      <p :key="bubble.text" class="page-page-pet__text" aria-live="polite">
        {{ bubble.text }}
      </p>
    </div>
  </aside>

  <button
    v-else
    class="page-page-pet__restore"
    type="button"
    aria-label="唤回页页桌宠"
    title="唤回页页"
    @click="restorePet"
  >
    <img
      class="page-page-pet__restore-avatar"
      :src="PET_AVATAR_SRC"
      alt=""
      width="36"
      height="36"
      draggable="false"
    />
    <span>页页</span>
  </button>
</template>
