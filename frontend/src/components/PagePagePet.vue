<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { beijingHour } from "@/utils/beijingTime";
import {
  PET_ACTION_META,
  PET_AMBIENT_MAX_MS,
  PET_AMBIENT_MIN_MS,
  PET_ANGRY_DELAY_MS,
  PET_ANGRY_SPEECHES,
  PET_ANGRY_VISIBLE_MS,
  PET_AVATAR_SRC,
  PET_BUBBLE_WIDTH,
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
  PET_STORAGE_CHAT_PAUSED,
  PET_STORAGE_ENABLED,
  PET_STORAGE_POSITION,
  PET_WIDTH,
  buildPetSpeechPool,
  clampPetPosition,
  computeBubblePlacement,
  isPetSuppressedAt,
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
const CLICK_SUPPRESS_MS = 400;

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

function storageRemove(key: string): void {
  try {
    if (typeof localStorage !== "undefined") localStorage.removeItem(key);
  } catch {
    // 忽略本地存储不可用。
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

const viewportWidth = ref(viewportSize().width);
const viewportHeight = ref(viewportSize().height);

function clampPosition(nextX: number, nextY: number): { x: number; y: number } {
  return clampPetPosition(nextX, nextY, {
    width: viewportWidth.value,
    height: viewportHeight.value,
  }, MARGIN);
}

/**
 * 学习助手与作答页有全屏输入区或底部吸底操作栏，默认落点会盖住模型选择、发送或提交按钮。
 * 未手动拖动过桌宠时，让它默认停在这两页右侧栏的留白里；手动拖动后始终尊重用户位置。
 */
function defaultPosition(): { x: number; y: number } {
  const width = viewportWidth.value;
  const height = viewportHeight.value;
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

function initialSuppressed(): boolean {
  return isPetSuppressedAt(viewportWidth.value, currentPath());
}

const enabled = ref(storageGet(PET_STORAGE_ENABLED) !== "0");
const suppressed = ref(initialSuppressed());
const reducedMotion = ref(prefersReducedMotion());
const chatPaused = ref(storageGet(PET_STORAGE_CHAT_PAUSED) === "1");

const hasCustomPosition = ref(false);
const storedPosition = readStoredPosition();
const initialPosition = storedPosition
  ? clampPosition(storedPosition.x, storedPosition.y)
  : defaultPosition();
if (storedPosition) hasCustomPosition.value = true;
const x = ref(initialPosition.x);
const y = ref(initialPosition.y);

const transientAction = ref<PetAction | null>(null);
const dragging = ref(false);
const bubble = ref<PetSpeech | null>(null);
const bubbleSource = ref<SpeechSource | null>(null);
const liveAnnouncement = ref("");
const failedActions = ref<Set<PetAction>>(new Set());
const menuOpen = ref(false);
const moverRef = ref<HTMLButtonElement | null>(null);
const restoreRef = ref<HTMLButtonElement | null>(null);
const menuRef = ref<HTMLElement | null>(null);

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
const spriteFailed = computed(() => failedActions.value.has(displayAction.value));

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

const rootStyle = computed<Record<string, string>>(() => ({
  left: `${x.value}px`,
  top: `${y.value}px`,
  width: `${PET_WIDTH}px`,
  height: `${PET_HEIGHT}px`,
  "--pet-width": `${PET_WIDTH}px`,
  "--pet-height": `${PET_HEIGHT}px`,
  "--pet-bubble-width": `${PET_BUBBLE_WIDTH}px`,
}));

const placement = computed(() =>
  computeBubblePlacement({
    x: x.value,
    y: y.value,
    text: bubble.value?.text ?? "",
    viewportWidth: viewportWidth.value,
    viewportHeight: viewportHeight.value,
  }),
);
const bubbleBelow = computed(() => placement.value.below);
const bubbleAlignLeft = computed(() => placement.value.alignLeft);
const menuBelow = computed(() => y.value < 200);

// 计时器与交互内部状态。
let frameTimer: number | undefined;
let transientTimer: number | undefined;
let speechHideTimer: number | undefined;
let speechNextTimer: number | undefined;
let angryTimer: number | undefined;
let ambientTimer: number | undefined;
let motionQuery: MediaQueryList | undefined;
let defaultAnchorObserver: MutationObserver | null = null;
let defaultAnchorStopTimer: number | undefined;

let bubbleAwaiting = false;
let interactedSinceShow = true;
let ignoredStreak = 0;
let lastAutoSpeechText: string | null = null;
let suppressClickUntil = 0;
let bubbleDurationMs = PET_SPEECH_VISIBLE_MS;
let bubbleHovered = false;
let bubbleFocused = false;
let pageHidden = false;

let dragCandidate = false;
let dragPointerId: number | null = null;
let dragStart = { x: 0, y: 0, originX: 0, originY: 0 };
let dragCaptureTarget: Element | null = null;

const requestedPreloads = new Set<PetAction>();

function focusElement(element: HTMLElement | null): void {
  if (!element) return;
  try {
    element.focus({ preventScroll: true });
  } catch {
    element.focus();
  }
}

function stopFrameTimer(): void {
  if (frameTimer !== undefined) {
    window.clearTimeout(frameTimer);
    frameTimer = undefined;
  }
}

function scheduleFrame(): void {
  stopFrameTimer();
  if (
    typeof window === "undefined" ||
    !enabled.value ||
    suppressed.value ||
    pageHidden ||
    reducedMotion.value
  ) {
    return;
  }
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
  if (!enabled.value || suppressed.value || pageHidden) return;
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

function startSpeechHideTimer(durationMs: number): void {
  clearSpeechHideTimer();
  speechHideTimer = window.setTimeout(() => {
    speechHideTimer = undefined;
    onSpeechTimeout();
  }, durationMs);
}

function pauseSpeechHide(): void {
  if (speechHideTimer !== undefined) clearSpeechHideTimer();
}

function resumeSpeechHide(): void {
  if (
    !enabled.value ||
    suppressed.value ||
    pageHidden ||
    !bubble.value ||
    speechHideTimer !== undefined ||
    bubbleHovered ||
    bubbleFocused
  ) {
    return;
  }
  startSpeechHideTimer(bubbleDurationMs);
}

function onBubbleEnter(): void {
  bubbleHovered = true;
  pauseSpeechHide();
}

function onBubbleLeave(): void {
  bubbleHovered = false;
  resumeSpeechHide();
}

function onBubbleFocusIn(): void {
  bubbleFocused = true;
  pauseSpeechHide();
}

function onBubbleFocusOut(event: FocusEvent): void {
  const current = event.currentTarget;
  if (
    current instanceof Node &&
    event.relatedTarget instanceof Node &&
    current.contains(event.relatedTarget)
  ) {
    return;
  }
  bubbleFocused = false;
  resumeSpeechHide();
}

interface ShowSpeechOptions {
  source: SpeechSource;
  awaiting: boolean;
  durationMs?: number;
  announce?: boolean;
}

function showSpeech(entry: PetSpeech, options: ShowSpeechOptions): void {
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  stopTransient();
  bubble.value = entry;
  bubbleSource.value = options.source;
  bubbleAwaiting = options.awaiting;
  bubbleHovered = false;
  bubbleFocused = false;
  interactedSinceShow = false;
  bubbleDurationMs = options.durationMs ?? PET_SPEECH_VISIBLE_MS;
  if (options.announce) {
    liveAnnouncement.value = "";
    void nextTick(() => {
      liveAnnouncement.value = entry.text;
    });
  } else {
    liveAnnouncement.value = "";
  }
  if (!isSpeechHoldAction(entry.action)) {
    playTransient(entry.action);
  }
  startSpeechHideTimer(bubbleDurationMs);
}

function onSpeechTimeout(): void {
  const ignored = bubbleAwaiting && !interactedSinceShow;
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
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
  if (
    !enabled.value ||
    suppressed.value ||
    pageHidden ||
    chatPaused.value ||
    reducedMotion.value
  ) {
    return;
  }
  const delay =
    delayMs ?? randomBetween(PET_SPEECH_GAP_MIN_MS, PET_SPEECH_GAP_MAX_MS);
  speechNextTimer = window.setTimeout(() => {
    speechNextTimer = undefined;
    if (!enabled.value || suppressed.value || pageHidden) return;
    if (bubble.value) {
      scheduleNextSpeech();
      return;
    }
    showAutoSpeech();
  }, delay);
}

function showAutoSpeech(initial = false, source: "auto" | "restore" = "auto"): void {
  if (!enabled.value || suppressed.value || pageHidden || chatPaused.value) return;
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
    announce: initial,
  });
}

function scheduleInitialSpeech(
  delay = PET_INITIAL_SPEECH_DELAY_MS,
  source: "auto" | "restore" = "auto",
): void {
  clearSpeechNextTimer();
  if (
    !enabled.value ||
    suppressed.value ||
    pageHidden ||
    chatPaused.value
  ) {
    return;
  }
  speechNextTimer = window.setTimeout(() => {
    speechNextTimer = undefined;
    if (!enabled.value || suppressed.value || pageHidden) return;
    if (bubble.value) {
      scheduleNextSpeech();
      return;
    }
    showAutoSpeech(true, source);
  }, delay);
}

function scheduleAngry(): void {
  clearAngryTimer();
  if (
    !enabled.value ||
    suppressed.value ||
    pageHidden ||
    chatPaused.value ||
    reducedMotion.value
  ) {
    return;
  }
  angryTimer = window.setTimeout(() => {
    angryTimer = undefined;
    if (!enabled.value || suppressed.value || pageHidden) return;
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
      announce: true,
    });
  }, PET_ANGRY_DELAY_MS);
}

function runLonelyMoment(): void {
  const line = pickFrom(PET_LONELY_LINES, rand);
  if (!line) return;
  showSpeech(
    { text: line, kind: "chat", action: "lonely" },
    {
      source: "auto",
      awaiting: true,
      durationMs: PET_SPEECH_VISIBLE_MS,
      announce: false,
    },
  );
}

function runAmbient(): void {
  if (
    !enabled.value ||
    suppressed.value ||
    pageHidden ||
    chatPaused.value ||
    typeof window === "undefined"
  ) {
    return;
  }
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
  if (
    typeof window === "undefined" ||
    !enabled.value ||
    suppressed.value ||
    pageHidden ||
    reducedMotion.value ||
    chatPaused.value
  ) {
    return;
  }
  const delay = delayMs ?? randomBetween(PET_AMBIENT_MIN_MS, PET_AMBIENT_MAX_MS);
  ambientTimer = window.setTimeout(() => {
    ambientTimer = undefined;
    runAmbient();
  }, delay);
}

function pat(): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  if (Date.now() < suppressClickUntil) return;
  interactedSinceShow = true;
  ignoredStreak = 0;
  clearAngryTimer();
  const entry = pickFrom(PET_CLICK_SPEECHES, rand);
  if (!entry) return;
  showSpeech(entry, {
    source: "click",
    awaiting: false,
    durationMs: PET_REACTION_VISIBLE_MS,
    announce: true,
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
  if (hasCustomPosition.value || suppressed.value) return;
  const next = defaultPosition();
  x.value = next.x;
  y.value = next.y;
}

/** 路由切换后按目标页的留白重新落位；目标页异步渲染时等锚点元素出现再落位。 */
function syncDefaultPosition(): void {
  clearDefaultAnchorWatch();
  if (hasCustomPosition.value || !enabled.value || suppressed.value) return;
  applyDefaultPosition();
  if (defaultAnchorReady() || typeof window === "undefined") return;
  const anchorRoot =
    (typeof document !== "undefined" &&
      (document.querySelector<HTMLElement>(".app-main") ?? document.body)) ||
    null;
  if (!anchorRoot || typeof MutationObserver === "undefined") return;
  defaultAnchorObserver = new MutationObserver(() => {
    if (hasCustomPosition.value || !enabled.value || suppressed.value) {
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

function updateViewport(): void {
  const size = viewportSize();
  viewportWidth.value = size.width;
  viewportHeight.value = size.height;
}

function preloadAction(action: PetAction): void {
  if (
    typeof Image === "undefined" ||
    !enabled.value ||
    suppressed.value ||
    pageHidden
  ) {
    return;
  }
  if (requestedPreloads.has(action)) return;
  requestedPreloads.add(action);
  const image = new Image();
  image.onerror = () => {
    failedActions.value = new Set([...failedActions.value, action]);
  };
  image.src = PET_ACTION_META[action].src;
}

function hideBrokenImage(event: Event): void {
  const target = event.target;
  if (target instanceof HTMLElement) {
    target.style.visibility = "hidden";
  }
}

function removeMenuListeners(): void {
  if (typeof document === "undefined") return;
  document.removeEventListener("pointerdown", onMenuPointerDown, true);
  document.removeEventListener("keydown", onMenuKeyDown);
}

function closeMenu(options: { resume?: boolean } = {}): void {
  if (!menuOpen.value) return;
  menuOpen.value = false;
  removeMenuListeners();
  const { resume = true } = options;
  if (
    resume &&
    enabled.value &&
    !suppressed.value &&
    !pageHidden &&
    !bubble.value &&
    !chatPaused.value
  ) {
    scheduleNextSpeech();
  }
}

function dismissMenu(focusMover = false): void {
  closeMenu();
  if (focusMover) focusElement(moverRef.value);
}

function onMenuPointerDown(event: PointerEvent): void {
  const target = event.target;
  if (target instanceof Node && menuRef.value?.contains(target)) return;
  dismissMenu();
}

function onMenuKeyDown(event: KeyboardEvent): void {
  if (event.key === "Escape") {
    event.preventDefault();
    dismissMenu(true);
  }
}

function openMenu(event: Event): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  event.preventDefault();
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  stopTransient();
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
  menuOpen.value = true;
  if (typeof document !== "undefined") {
    document.addEventListener("pointerdown", onMenuPointerDown, true);
    document.addEventListener("keydown", onMenuKeyDown);
  }
  void nextTick(() => {
    const first = menuRef.value?.querySelector<HTMLButtonElement>(
      "button:not(:disabled)",
    );
    focusElement(first ?? null);
  });
}

function resetPosition(): void {
  hasCustomPosition.value = false;
  storageRemove(PET_STORAGE_POSITION);
  if (!suppressed.value) {
    const next = defaultPosition();
    x.value = next.x;
    y.value = next.y;
  }
  dismissMenu();
}

function toggleChatPause(): void {
  chatPaused.value = !chatPaused.value;
  storageSet(PET_STORAGE_CHAT_PAUSED, chatPaused.value ? "1" : "0");
  closeMenu({ resume: false });
  if (chatPaused.value) {
    clearSpeechHideTimer();
    clearSpeechNextTimer();
    clearAngryTimer();
    clearAmbientTimer();
    stopTransient();
    bubble.value = null;
    bubbleSource.value = null;
    bubbleAwaiting = false;
    bubbleHovered = false;
    bubbleFocused = false;
    liveAnnouncement.value = "";
  } else if (enabled.value && !suppressed.value && !pageHidden) {
    scheduleInitialSpeech(500);
    scheduleAmbient();
  }
}

function closePetFromMenu(): void {
  dismissMenu();
  closePet();
}

function captureDragPointer(event: PointerEvent): void {
  const target = event.currentTarget;
  if (
    !(target instanceof Element) ||
    dragPointerId === null ||
    typeof (target as Element & { setPointerCapture?: unknown }).setPointerCapture !==
      "function"
  ) {
    return;
  }
  try {
    (target as Element & { setPointerCapture: (pointerId: number) => void }).setPointerCapture(
      dragPointerId,
    );
    dragCaptureTarget = target;
  } catch {
    dragCaptureTarget = null;
  }
}

function releaseDragPointer(): void {
  if (dragCaptureTarget && dragPointerId !== null) {
    try {
      (
        dragCaptureTarget as Element & {
          releasePointerCapture?: (pointerId: number) => void;
        }
      ).releasePointerCapture?.(dragPointerId);
    } catch {
      // 忽略指针捕获释放失败。
    }
  }
  dragCaptureTarget = null;
}

function matchesDragPointer(event: PointerEvent): boolean {
  return (
    dragPointerId === null ||
    typeof event.pointerId !== "number" ||
    event.pointerId === dragPointerId
  );
}

function onResize(): void {
  updateViewport();
  syncSuppression();
  if (suppressed.value) return;
  const next = hasCustomPosition.value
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
  if (!enabled.value || suppressed.value || pageHidden) return;
  if (typeof event.button === "number" && event.button !== 0) return;
  if (menuOpen.value) closeMenu();
  dragCandidate = true;
  dragPointerId = typeof event.pointerId === "number" ? event.pointerId : null;
  dragStart = {
    x: Number.isFinite(event.clientX) ? event.clientX : 0,
    y: Number.isFinite(event.clientY) ? event.clientY : 0,
    originX: x.value,
    originY: y.value,
  };
  captureDragPointer(event);
  window.addEventListener("pointermove", onPointerMove, { passive: false });
  window.addEventListener("pointerup", onPointerUp);
  window.addEventListener("pointercancel", onPointerCancel);
}

function onPointerMove(event: PointerEvent): void {
  if (!dragCandidate) return;
  if (!matchesDragPointer(event)) return;
  const clientX = Number.isFinite(event.clientX) ? event.clientX : 0;
  const clientY = Number.isFinite(event.clientY) ? event.clientY : 0;
  const dx = clientX - dragStart.x;
  const dy = clientY - dragStart.y;
  if (!dragging.value) {
    if (Math.hypot(dx, dy) < DRAG_THRESHOLD) return;
    dragging.value = true;
    hasCustomPosition.value = true;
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
    bubbleHovered = false;
    bubbleFocused = false;
  }
  event.preventDefault();
  const next = clampPosition(dragStart.originX + dx, dragStart.originY + dy);
  x.value = next.x;
  y.value = next.y;
}

function endDrag(cancelled: boolean): void {
  removeDragListeners();
  releaseDragPointer();
  const wasDragging = dragging.value;
  dragCandidate = false;
  dragPointerId = null;
  if (!wasDragging) return;
  dragging.value = false;
  persistPosition();
  suppressClickUntil = Date.now() + CLICK_SUPPRESS_MS;
  if (cancelled) {
    scheduleNextSpeech(PET_SPEECH_GAP_MIN_MS);
    return;
  }
  const entry = pickFrom(PET_DRAG_SPEECHES, rand);
  if (!entry) return;
  showSpeech(entry, {
    source: "drag",
    awaiting: false,
    durationMs: PET_REACTION_VISIBLE_MS,
    announce: true,
  });
}

function onPointerUp(event: PointerEvent): void {
  if (!matchesDragPointer(event)) return;
  endDrag(false);
}

function onPointerCancel(event: PointerEvent): void {
  if (!matchesDragPointer(event)) return;
  endDrag(true);
}

function pauseForVisibility(): void {
  stopFrameTimer();
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  clearAngryTimer();
  clearAmbientTimer();
  clearTransientTimer();
  if (transientAction.value) transientAction.value = null;
  bubbleHovered = false;
  bubbleFocused = false;
}

function resumeFromVisibility(): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  scheduleFrame();
  scheduleAmbient();
  if (bubble.value) {
    resumeSpeechHide();
    return;
  }
  scheduleNextSpeech(1_200);
}

function onVisibilityChange(): void {
  if (typeof document === "undefined") return;
  const hidden = document.hidden;
  if (hidden === pageHidden) return;
  pageHidden = hidden;
  if (hidden) {
    pauseForVisibility();
  } else {
    resumeFromVisibility();
  }
}

function haltPetRuntime(): void {
  stopFrameTimer();
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  clearAngryTimer();
  clearAmbientTimer();
  stopTransient();
  removeDragListeners();
  releaseDragPointer();
  dragCandidate = false;
  dragPointerId = null;
  dragging.value = false;
  closeMenu({ resume: false });
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
  liveAnnouncement.value = "";
  suppressClickUntil = 0;
}

function syncSuppression(): void {
  const next = isPetSuppressedAt(viewportWidth.value, currentPath());
  if (next === suppressed.value) return;
  suppressed.value = next;
  if (next) {
    haltPetRuntime();
    return;
  }
  if (enabled.value && !pageHidden) {
    syncDefaultPosition();
    scheduleInitialSpeech(600);
    scheduleAmbient();
    preloadAction(displayAction.value);
  }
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
  releaseDragPointer();
  closeMenu({ resume: false });
  dragging.value = false;
  dragCandidate = false;
  dragPointerId = null;
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
  liveAnnouncement.value = "";
  ignoredStreak = 0;
  interactedSinceShow = true;
  suppressClickUntil = 0;
  void nextTick(() => focusElement(restoreRef.value));
}

function restorePet(): void {
  if (enabled.value || suppressed.value) return;
  enabled.value = true;
  storageSet(PET_STORAGE_ENABLED, "1");
  const next = hasCustomPosition.value
    ? clampPosition(x.value, y.value)
    : defaultPosition();
  x.value = next.x;
  y.value = next.y;
  if (!hasCustomPosition.value) syncDefaultPosition();
  if (!pageHidden) {
    scheduleInitialSpeech(380, "restore");
    scheduleAmbient();
  }
  preloadAction(displayAction.value);
  void nextTick(() => focusElement(moverRef.value));
}

function onMotionPreferenceChange(event: MediaQueryListEvent): void {
  reducedMotion.value = event.matches;
}

watch(
  [displayAction, reducedMotion, enabled],
  () => {
    frameIndex.value = 0;
    scheduleFrame();
    if (enabled.value && !suppressed.value && !pageHidden) {
      preloadAction(displayAction.value);
    }
  },
  { immediate: true },
);

watch(
  () => props.path,
  () => {
    syncSuppression();
    if (!enabled.value || suppressed.value || hasCustomPosition.value) return;
    syncDefaultPosition();
  },
  { flush: "post" },
);

watch(reducedMotion, (reduced) => {
  if (reduced) {
    clearAmbientTimer();
    clearSpeechNextTimer();
    clearAngryTimer();
  } else if (enabled.value && !suppressed.value && !pageHidden && !chatPaused.value) {
    scheduleAmbient();
    scheduleNextSpeech(1_200);
  }
});

onMounted(() => {
  if (typeof window === "undefined") return;
  updateViewport();
  const nextSuppressed = isPetSuppressedAt(viewportWidth.value, currentPath());
  if (nextSuppressed !== suppressed.value) {
    suppressed.value = nextSuppressed;
    if (nextSuppressed) haltPetRuntime();
  }
  if (typeof document !== "undefined") {
    pageHidden = document.hidden;
    document.addEventListener("visibilitychange", onVisibilityChange);
    if (pageHidden) pauseForVisibility();
  }
  window.addEventListener("resize", onResize);
  syncDefaultPosition();
  if (typeof window.matchMedia === "function") {
    motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    reducedMotion.value = motionQuery.matches;
    motionQuery.addEventListener?.("change", onMotionPreferenceChange);
  }
  if (enabled.value && !suppressed.value && !pageHidden) {
    scheduleInitialSpeech();
    scheduleAmbient();
    preloadAction(displayAction.value);
  }
});

onBeforeUnmount(() => {
  if (typeof window === "undefined") return;
  window.removeEventListener("resize", onResize);
  if (typeof document !== "undefined") {
    document.removeEventListener("visibilitychange", onVisibilityChange);
  }
  removeMenuListeners();
  clearDefaultAnchorWatch();
  removeDragListeners();
  releaseDragPointer();
  stopFrameTimer();
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  clearAngryTimer();
  clearAmbientTimer();
  clearTransientTimer();
  motionQuery?.removeEventListener?.("change", onMotionPreferenceChange);
});
</script>

<template>
  <aside
    v-if="enabled && !suppressed"
    class="page-page-pet"
    :class="{
      'page-page-pet--dragging': dragging,
      'page-page-pet--bubble-below': bubbleBelow,
      'page-page-pet--bubble-left': bubbleAlignLeft,
      'page-page-pet--menu-below': menuBelow,
    }"
    :style="rootStyle"
    :data-action="displayAction"
    :data-bubble-source="bubbleSource ?? undefined"
    aria-label="桌面宠物页页"
  >
    <div class="page-page-pet__shadow" aria-hidden="true"></div>
    <button
      ref="moverRef"
      class="page-page-pet__mover"
      type="button"
      aria-label="页页桌宠：点击互动，按住拖动，右键打开菜单"
      @pointerdown="onPointerDown"
      @click="pat"
      @contextmenu.prevent="openMenu"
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
          @error="hideBrokenImage"
        />
        <img
          v-else-if="showSparkles"
          class="page-page-pet__fx page-page-pet__fx--sparkles"
          :src="PET_FX_SPARKLES"
          alt=""
          width="512"
          height="512"
          draggable="false"
          @error="hideBrokenImage"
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
        <img
          v-if="spriteFailed"
          class="page-page-pet__fallback"
          :src="PET_AVATAR_SRC"
          alt=""
          width="152"
          height="190"
          draggable="false"
          @error="hideBrokenImage"
        />
        <span
          v-else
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
      @mouseenter="onBubbleEnter"
      @mouseleave="onBubbleLeave"
      @focusin="onBubbleFocusIn"
      @focusout="onBubbleFocusOut"
    >
      <div class="page-page-pet__bubble-head">
        <img
          class="page-page-pet__avatar"
          :src="PET_AVATAR_SRC"
          alt=""
          width="22"
          height="22"
          draggable="false"
          @error="hideBrokenImage"
        />
        <span class="page-page-pet__name">页页</span>
        <span class="page-page-pet__kind">{{ bubbleKindLabel }}</span>
        <button
          class="page-page-pet__close"
          type="button"
          aria-label="关闭桌宠页页（可从右下角重新唤回）"
          title="关闭桌宠（可在右下角重新唤回）"
          @click="closePet"
        >
          ×
        </button>
      </div>
      <p :key="bubble.text" class="page-page-pet__text">
        {{ bubble.text }}
      </p>
    </div>

    <div
      v-if="menuOpen"
      ref="menuRef"
      class="page-page-pet__menu"
      role="menu"
      aria-label="页页菜单"
    >
      <button
        type="button"
        role="menuitem"
        :disabled="!hasCustomPosition"
        @click="resetPosition"
      >
        回到默认位置
      </button>
      <button type="button" role="menuitem" @click="toggleChatPause">
        {{ chatPaused ? "继续搭话" : "暂停搭话" }}
      </button>
      <button
        class="page-page-pet__menu-danger"
        type="button"
        role="menuitem"
        @click="closePetFromMenu"
      >
        关闭桌宠
      </button>
    </div>

    <div class="visually-hidden" role="status" aria-live="polite" aria-atomic="true">
      {{ liveAnnouncement }}
    </div>
  </aside>

  <button
    v-else-if="!suppressed"
    ref="restoreRef"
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
      @error="hideBrokenImage"
    />
    <span>页页</span>
  </button>
</template>
