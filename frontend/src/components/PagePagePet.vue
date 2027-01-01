<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { getLearningReport } from "@/api/mastery";
import { todayReviews } from "@/api/wrongReview";
import { useOptionalPetStore, type PetEvent } from "@/stores/pagePet";
import { useOptionalUserSettings } from "@/stores/userSettings";
import { beijingDateKey, beijingHour } from "@/utils/beijingTime";
import {
  PET_ACTION_META,
  PET_AMBIENT_MAX_MS,
  PET_AMBIENT_MIN_MS,
  PET_ANGRY_DELAY_MS,
  PET_ANGRY_SPEECHES,
  PET_ANGRY_VISIBLE_MS,
  PET_AVATAR_SRC,
  PET_BALL_COOLDOWN_MS,
  PET_BALL_VISIBLE_MS,
  PET_BUBBLE_WIDTH,
  PET_CLICK_SPEECHES,
  PET_DIZZY_SPEECHES,
  PET_DRAG_SPEECHES,
  PET_EVENT_VISIBLE_MS,
  PET_FRAME_HEIGHT,
  PET_FRAME_WIDTH,
  PET_HEIGHT,
  PET_IGNORED_ANGRY_THRESHOLD,
  PET_INITIAL_SPEECH_DELAY_MS,
  PET_LONELY_LINES,
  PET_POMODORO_BREAK_MS,
  PET_POMODORO_BUBBLE_MS,
  PET_POMODORO_FOCUS_MS,
  PET_PROP_META,
  PET_REACTION_VISIBLE_MS,
  PET_REVIEW_REMINDER_DELAY_MS,
  PET_SHY_SPEECHES,
  PET_SPEECH_GAP_MAX_MS,
  PET_SPEECH_GAP_MIN_MS,
  PET_SPEECH_KIND_LABELS,
  PET_SPEECH_VISIBLE_MS,
  PET_STICKERS,
  PET_STORAGE_CHAT_PAUSED,
  PET_STORAGE_ENABLED,
  PET_STORAGE_POMODORO,
  PET_STORAGE_POSITION,
  PET_STORAGE_REVIEW_REMINDER,
  PET_STORAGE_SEASONAL,
  PET_STORAGE_STICKERS,
  PET_STORAGE_VISIT,
  PET_WIDTH,
  advancePetVisit,
  appendStickerNote,
  buildAnswerReaction,
  buildPetSpeechPool,
  buildReviewReaction,
  buildReviewReminderSpeech,
  buildSubmitReaction,
  clampPetPosition,
  computeBallPlacement,
  computeBubblePlacement,
  earnPetSticker,
  formatPomodoroClock,
  isPetSuppressedAt,
  isSpeechHoldAction,
  needsFadeOut,
  pickFrom,
  pickPetSpeech,
  pomodoroPillText,
  readPetPomodoro,
  readPetStickers,
  readPetVisit,
  remainingPomodoroMs,
  seasonalPropFor,
  stickersForAnswer,
  stickersForReview,
  stickersForSubmit,
  type PetAction,
  type PetPomodoroPhase,
  type PetPomodoroState,
  type PetPropId,
  type PetPropMeta,
  type PetSpeech,
  type PetStickerId,
  type PetStickerState,
} from "@/utils/pagePagePet";

const props = defineProps<{
  random?: () => number;
  path?: string;
  navigate?: (to: string) => void;
}>();

type SpeechSource = "auto" | "restore" | "click" | "drag" | "angry" | "event";

const petStore = useOptionalPetStore();
const userSettings = useOptionalUserSettings();

const MARGIN = 12;
const DRAG_THRESHOLD = 4;
const CLICK_SUPPRESS_MS = 400;
const DIZZY_DRAG_DISTANCE = 720;
const PAT_CHAIN_MS = 1_800;
const FADE_OUT_MS = 130;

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

function isGenerateRoute(path: string): boolean {
  return /^\/generate(?:\/|$)/.test(path);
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

  if (isGenerateRoute(path)) {
    const actionBar = domRect(".result-action-bar");
    if (actionBar) {
      return clampPosition(width - PET_WIDTH - 30, actionBar.top - PET_HEIGHT - 8);
    }
  }

  return clampPosition(width - PET_WIDTH - 30, height - PET_HEIGHT - 26);
}

function defaultAnchorReady(): boolean {
  const path = currentPath();
  if (isAssistantRoute(path)) return domRect(".assistant-sidebar") !== null;
  if (isExerciseRoute(path)) return domRect(".exercise-controls--sticky") !== null;
  if (isGenerateRoute(path)) return domRect(".result-action-bar") !== null;
  return true;
}

function initialSuppressed(): boolean {
  return isPetSuppressedAt(viewportWidth.value, currentPath());
}

const enabled = ref(storageGet(PET_STORAGE_ENABLED) !== "0");
const suppressed = ref(initialSuppressed());
const reducedMotion = ref(prefersReducedMotion());
const chatPaused = ref(storageGet(PET_STORAGE_CHAT_PAUSED) === "1");

const persistedPomodoro = readPetPomodoro(storageGet(PET_STORAGE_POMODORO));
const initialPomodoro =
  persistedPomodoro && remainingPomodoroMs(persistedPomodoro, Date.now()) > 0
    ? persistedPomodoro
    : null;
if (persistedPomodoro && !initialPomodoro) storageRemove(PET_STORAGE_POMODORO);

const hasCustomPosition = ref(false);
const storedPosition = readStoredPosition();
const initialPosition = storedPosition
  ? clampPosition(storedPosition.x, storedPosition.y)
  : defaultPosition();
if (storedPosition) hasCustomPosition.value = true;
const x = ref(initialPosition.x);
const y = ref(initialPosition.y);

const transientAction = ref<PetAction | null>(null);
const fading = ref(false);
const dragging = ref(false);
const bubble = ref<PetSpeech | null>(null);
const bubbleSource = ref<SpeechSource | null>(null);
const liveAnnouncement = ref("");
const failedActions = ref<Set<PetAction>>(new Set());
const menuOpen = ref(false);
const moverRef = ref<HTMLButtonElement | null>(null);
const restoreRef = ref<HTMLButtonElement | null>(null);
const menuRef = ref<HTMLElement | null>(null);

const stickers = ref<PetStickerState>(readPetStickers(storageGet(PET_STORAGE_STICKERS)));
const visitStreak = ref<number>(readPetVisit(storageGet(PET_STORAGE_VISIT))?.streak ?? 0);
const bookOpen = ref(false);
const bookCloseRef = ref<HTMLButtonElement | null>(null);
const earnedStickerCount = computed(() => Object.keys(stickers.value).length);

const seasonalOn = ref(storageGet(PET_STORAGE_SEASONAL) !== "0");
const seasonalPropId = ref<PetPropId | null>(seasonalPropFor(new Date()));
const seasonalMeta = computed<PetPropMeta | null>(() =>
  seasonalOn.value && seasonalPropId.value ? PET_PROP_META[seasonalPropId.value] : null,
);

const pomodoro = ref<PetPomodoroState | null>(initialPomodoro);
const pomodoroNow = ref(Date.now());
const pomodoroPhase = computed<PetPomodoroPhase | null>(() => pomodoro.value?.phase ?? null);
const pomodoroActive = computed(() => pomodoro.value !== null);
const pomodoroRemaining = computed(() =>
  pomodoro.value ? remainingPomodoroMs(pomodoro.value, pomodoroNow.value) : 0,
);
const pomodoroPill = computed(() =>
  pomodoro.value ? pomodoroPillText(pomodoro.value, pomodoroNow.value) : "",
);
const pomodoroMenuLabel = computed(() => {
  if (!pomodoro.value) return `开始 ${PET_POMODORO_FOCUS_MS / 60_000} 分钟专注`;
  const clock = formatPomodoroClock(pomodoroRemaining.value);
  return pomodoro.value.phase === "focus" ? `结束专注（剩 ${clock}）` : `结束休息（剩 ${clock}）`;
});

const todayAnswered = computed<number | null>(() => petStore?.todayAnswered ?? null);
const todayReviewCount = computed<number | null>(() => petStore?.todayReviewCount ?? null);
const dailyGoal = computed(() =>
  userSettings?.loaded ? userSettings.preferences.daily_goal : null,
);
const signLineOne = computed(() => {
  if (todayAnswered.value === null) return "";
  const goal = dailyGoal.value;
  return goal && goal > 0 ? `今日 ${todayAnswered.value}/${goal}` : `今日 ${todayAnswered.value} 题`;
});
const signLineTwo = computed(() => {
  const due = todayReviewCount.value;
  return due !== null && due > 0 ? `待复习 ${due}` : "";
});
const signVisible = computed(() => signLineOne.value !== "" || signLineTwo.value !== "");
const signLabel = computed(() => {
  const parts: string[] = [];
  if (todayAnswered.value !== null) parts.push(`今日已答 ${todayAnswered.value} 题`);
  if (todayReviewCount.value !== null && todayReviewCount.value > 0) {
    parts.push(`待复习 ${todayReviewCount.value} 道`);
  }
  return `${parts.join("，") || "暂未记录"}；点击打开今日任务`;
});
const signStyle = computed<Record<string, string>>(() => {
  const meta = PET_PROP_META.blank_sign;
  // 牌面略宽于美术建议宽度以便读清数字，并下移到角色下半身，避免挡住点击摸头的中心点。
  return {
    left: `${(meta.anchor.x / PET_FRAME_WIDTH) * 100}%`,
    top: `${(308 / PET_FRAME_HEIGHT) * 100}%`,
    width: `${(160 / PET_FRAME_WIDTH) * 100}%`,
  };
});

const ball = ref<{ left: number; top: number; id: number } | null>(null);

const examQuiet = computed(() => petStore?.examQuiet ?? false);

const speechMood = computed<PetAction | null>(() => {
  if (!bubble.value) return null;
  return isSpeechHoldAction(bubble.value.action) ? bubble.value.action : null;
});

const restingAction = computed<PetAction | null>(() => {
  if (pomodoroPhase.value === "focus") return "read";
  if (examQuiet.value) return "focus";
  return null;
});

const displayAction = computed<PetAction>(() => {
  if (dragging.value) return "drag";
  if (transientAction.value) return transientAction.value;
  if (speechMood.value) return speechMood.value;
  if (restingAction.value) return restingAction.value;
  return "idle";
});

const actionMeta = computed(() => PET_ACTION_META[displayAction.value]);
const bubbleKindLabel = computed(() =>
  bubble.value ? PET_SPEECH_KIND_LABELS[bubble.value.kind] : "",
);
const spriteFailed = computed(() => failedActions.value.has(displayAction.value));

/** 自动闲聊与随机小动作的静默条件：手动暂停、考试进行中、番茄钟专注阶段。 */
const quietChat = computed(
  () => chatPaused.value || examQuiet.value || pomodoroPhase.value === "focus",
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
let rafId: number | undefined;
let frameAcc = 0;
let lastFrameTs = 0;
let transientTimer: number | undefined;
let fadeTimer: number | undefined;
let speechHideTimer: number | undefined;
let speechNextTimer: number | undefined;
let angryTimer: number | undefined;
let ambientTimer: number | undefined;
let motionQuery: MediaQueryList | undefined;
let defaultAnchorObserver: MutationObserver | null = null;
let defaultAnchorStopTimer: number | undefined;
let pomodoroTimer: number | undefined;
let reminderTimer: number | undefined;
let ballTimer: number | undefined;
let ballCooldownUntil = 0;
let ballSeq = 0;

let bubbleAwaiting = false;
let interactedSinceShow = true;
let ignoredStreak = 0;
let lastAutoSpeechText: string | null = null;
let suppressClickUntil = 0;
let bubbleDurationMs = PET_SPEECH_VISIBLE_MS;
let bubbleHovered = false;
let bubbleFocused = false;
let pageHidden = false;
let patCount = 0;
let lastPatAt = 0;

let dragCandidate = false;
let dragPointerId: number | null = null;
let dragStart = { x: 0, y: 0, originX: 0, originY: 0 };
let dragCaptureTarget: Element | null = null;
let dragDistance = 0;
let lastDragPoint = { x: 0, y: 0 };

let handledEventSeq = petStore?.eventSeq ?? 0;

const requestedPreloads = new Set<PetAction>();

function focusElement(element: HTMLElement | null): void {
  if (!element) return;
  try {
    element.focus({ preventScroll: true });
  } catch {
    element.focus();
  }
}

function navigateTo(to: string): void {
  props.navigate?.(to);
}

function propStyle(meta: PetPropMeta): Record<string, string> {
  return {
    left: `${(meta.anchor.x / PET_FRAME_WIDTH) * 100}%`,
    top: `${(meta.anchor.y / PET_FRAME_HEIGHT) * 100}%`,
    width: `${(meta.displayWidth / PET_FRAME_WIDTH) * 100}%`,
  };
}

/* ---------- 帧动画：requestAnimationFrame 累加 dt 按 frameMs 切帧 ---------- */

function stopFrameLoop(): void {
  if (rafId !== undefined && typeof cancelAnimationFrame === "function") {
    cancelAnimationFrame(rafId);
  }
  rafId = undefined;
  frameAcc = 0;
  lastFrameTs = 0;
}

function canAnimate(): boolean {
  if (typeof window === "undefined" || typeof requestAnimationFrame !== "function") {
    return false;
  }
  if (!enabled.value || suppressed.value || pageHidden || reducedMotion.value) {
    return false;
  }
  const meta = actionMeta.value;
  if (meta.frames <= 1) return false;
  if (!meta.loop && frameIndex.value >= meta.frames - 1) return false;
  return true;
}

function stepFrame(timestamp: number): void {
  rafId = undefined;
  if (!canAnimate()) return;
  const meta = actionMeta.value;
  const ts = typeof timestamp === "number" && Number.isFinite(timestamp) ? timestamp : lastFrameTs;
  if (lastFrameTs === 0) lastFrameTs = ts;
  const delta = Math.min(Math.max(ts - lastFrameTs, 0), 120);
  lastFrameTs = ts;
  frameAcc += delta;
  let next = frameIndex.value;
  let advanced = 0;
  while (frameAcc >= meta.frameMs && advanced < 5) {
    frameAcc -= meta.frameMs;
    advanced += 1;
    next = meta.loop ? (next + 1) % meta.frames : Math.min(next + 1, meta.frames - 1);
  }
  if (next !== frameIndex.value) frameIndex.value = next;
  // 循环动作持续排帧；单次动作播到末帧后停住，由 transient 计时结束并淡出。
  if (meta.loop || frameIndex.value < meta.frames - 1) {
    rafId = requestAnimationFrame(stepFrame);
  }
}

function scheduleFrame(): void {
  stopFrameLoop();
  if (!canAnimate()) return;
  rafId = requestAnimationFrame(stepFrame);
}

/* ---------- 短暂动作与淡出 ---------- */

function clearFadeTimer(): void {
  if (fadeTimer !== undefined) {
    window.clearTimeout(fadeTimer);
    fadeTimer = undefined;
  }
  fading.value = false;
}

function clearTransientTimer(): void {
  if (transientTimer !== undefined) {
    window.clearTimeout(transientTimer);
    transientTimer = undefined;
  }
  clearFadeTimer();
}

function stopTransient(): void {
  clearTransientTimer();
  transientAction.value = null;
}

function playTransient(action: PetAction, durationMs?: number): void {
  stopTransient();
  if (!enabled.value || suppressed.value || pageHidden) return;
  const meta = PET_ACTION_META[action];
  const total = durationMs ?? meta.durationMs;
  transientAction.value = action;
  if (needsFadeOut(action)) {
    const fadeIn = Math.max(0, total - FADE_OUT_MS);
    if (fadeIn > 0) {
      fadeTimer = window.setTimeout(() => {
        fadeTimer = undefined;
        if (transientAction.value === action) fading.value = true;
      }, fadeIn);
    } else {
      fading.value = true;
    }
  }
  transientTimer = window.setTimeout(() => {
    transientTimer = undefined;
    if (transientAction.value === action) transientAction.value = null;
    clearFadeTimer();
  }, total);
}

/* ---------- 气泡与自动话语 ---------- */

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

function dismissBubble(): void {
  clearSpeechHideTimer();
  stopTransient();
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
}

function onBubbleCta(): void {
  const cta = bubble.value?.cta;
  if (!cta) return;
  dismissBubble();
  navigateTo(cta.to);
  scheduleNextSpeech(1_500);
}

function scheduleNextSpeech(delayMs?: number): void {
  clearSpeechNextTimer();
  if (
    !enabled.value ||
    suppressed.value ||
    pageHidden ||
    quietChat.value ||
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
  if (!enabled.value || suppressed.value || pageHidden || quietChat.value) return;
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
    quietChat.value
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
    quietChat.value ||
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
    quietChat.value ||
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
    } else if (roll < 0.28) {
      playTransient("play", PET_ACTION_META.play.durationMs + 250);
      maybeSpawnBall();
    } else if (roll < 0.42) {
      playTransient("sip", PET_ACTION_META.sip.durationMs + 200);
    } else if (roll < 0.62) {
      playTransient("bored", 4_200);
    } else if (roll < 0.82) {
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
    quietChat.value
  ) {
    return;
  }
  const delay = delayMs ?? randomBetween(PET_AMBIENT_MIN_MS, PET_AMBIENT_MAX_MS);
  ambientTimer = window.setTimeout(() => {
    ambientTimer = undefined;
    runAmbient();
  }, delay);
}

/* ---------- 点击、拖动、害羞与眩晕 ---------- */

function pat(): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  if (Date.now() < suppressClickUntil) return;
  interactedSinceShow = true;
  ignoredStreak = 0;
  clearAngryTimer();
  const now = Date.now();
  patCount = now - lastPatAt <= PAT_CHAIN_MS ? patCount + 1 : 1;
  lastPatAt = now;
  if (patCount >= 3) {
    patCount = 0;
    const shy = pickFrom(PET_SHY_SPEECHES, rand);
    if (shy) {
      showSpeech(shy, {
        source: "click",
        awaiting: false,
        durationMs: PET_REACTION_VISIBLE_MS,
        announce: true,
      });
      return;
    }
  }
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

/* ---------- 默认落位 ---------- */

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
  // 智能出题任务可能生成几十秒，结果区吸底操作条出现的时间晚于 6 秒。
  defaultAnchorStopTimer = window.setTimeout(
    clearDefaultAnchorWatch,
    isGenerateRoute(currentPath()) ? 120_000 : 6_000,
  );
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

/* ---------- 右键菜单 ---------- */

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
    !quietChat.value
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
  } else if (enabled.value && !suppressed.value && !pageHidden && !quietChat.value) {
    scheduleInitialSpeech(500);
    scheduleAmbient();
    maybeScheduleReviewReminder();
  }
}

function goToday(): void {
  closeMenu({ resume: false });
  navigateTo("/");
  scheduleNextSpeech(1_500);
}

function toggleSeasonal(): void {
  seasonalOn.value = !seasonalOn.value;
  storageSet(PET_STORAGE_SEASONAL, seasonalOn.value ? "1" : "0");
  seasonalPropId.value = seasonalPropFor(new Date());
  closeMenu();
}

/* ---------- 书签收集册 ---------- */

function grantStickers(ids: readonly PetStickerId[]): string[] {
  const titles: string[] = [];
  let state = stickers.value;
  let changed = false;
  for (const id of ids) {
    const result = earnPetSticker(state, id, new Date());
    if (result.earned && result.sticker) {
      state = result.state;
      changed = true;
      titles.push(result.sticker.title);
    }
  }
  if (changed) {
    stickers.value = state;
    storageSet(PET_STORAGE_STICKERS, JSON.stringify(state));
  }
  return titles;
}

function formatStickerDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return beijingDateKey(date);
}

function onBookKeyDown(event: KeyboardEvent): void {
  if (event.key === "Escape") {
    event.preventDefault();
    closeBook();
  }
}

function openBook(): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  closeMenu({ resume: false });
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  bookOpen.value = true;
  if (typeof document !== "undefined") {
    document.addEventListener("keydown", onBookKeyDown);
  }
  void nextTick(() => focusElement(bookCloseRef.value));
}

function closeBook(): void {
  if (!bookOpen.value) return;
  bookOpen.value = false;
  if (typeof document !== "undefined") {
    document.removeEventListener("keydown", onBookKeyDown);
  }
  focusElement(moverRef.value);
  scheduleNextSpeech(800);
}

/* ---------- 番茄钟 ---------- */

function stopPomodoroTimer(): void {
  if (pomodoroTimer !== undefined) {
    window.clearInterval(pomodoroTimer);
    pomodoroTimer = undefined;
  }
}

function persistPomodoro(): void {
  if (pomodoro.value) {
    storageSet(PET_STORAGE_POMODORO, JSON.stringify(pomodoro.value));
  } else {
    storageRemove(PET_STORAGE_POMODORO);
  }
}

function startPomodoroTimer(): void {
  stopPomodoroTimer();
  if (typeof window === "undefined" || !pomodoro.value || !enabled.value || pageHidden) {
    return;
  }
  pomodoroTimer = window.setInterval(syncPomodoroTick, 1_000);
}

function beginPomodoroPhase(
  phase: PetPomodoroPhase,
  options: { announce?: boolean; durationMs?: number } = {},
): void {
  const duration =
    options.durationMs ??
    (phase === "focus" ? PET_POMODORO_FOCUS_MS : PET_POMODORO_BREAK_MS);
  pomodoroNow.value = Date.now();
  pomodoro.value = { phase, endsAt: pomodoroNow.value + duration };
  persistPomodoro();
  startPomodoroTimer();
  if (options.announce) {
    const entry: PetSpeech =
      phase === "focus"
        ? {
            text: `开始 ${Math.round(PET_POMODORO_FOCUS_MS / 60_000)} 分钟专注，我会安静陪着你。`,
            kind: "care",
            action: "read",
          }
        : {
            text: `休息 ${Math.round(PET_POMODORO_BREAK_MS / 60_000)} 分钟，起来走两步吧。`,
            kind: "care",
            action: "stretch",
          };
    showSpeech(entry, {
      source: "event",
      awaiting: false,
      durationMs: PET_POMODORO_BUBBLE_MS,
      announce: true,
    });
  }
}

function endPomodoro(): void {
  stopPomodoroTimer();
  pomodoro.value = null;
  persistPomodoro();
}

function completePomodoroPhase(): void {
  const phase = pomodoro.value?.phase;
  if (!phase) return;
  if (phase === "focus") {
    const titles = grantStickers(["focus-25"]);
    const text = appendStickerNote(
      `${Math.round(PET_POMODORO_FOCUS_MS / 60_000)} 分钟专注完成，起来歇 ${Math.round(PET_POMODORO_BREAK_MS / 60_000)} 分钟吧。`,
      titles,
    );
    beginPomodoroPhase("break");
    showSpeech(
      { text, kind: "care", action: "stretch" },
      { source: "event", awaiting: false, durationMs: PET_POMODORO_BUBBLE_MS, announce: true },
    );
    return;
  }
  endPomodoro();
  showSpeech(
    { text: "休息结束，准备好就再来一轮。", kind: "care", action: "greet" },
    { source: "event", awaiting: false, durationMs: PET_POMODORO_BUBBLE_MS, announce: true },
  );
}

function syncPomodoroTick(): void {
  const state = pomodoro.value;
  if (!state) {
    stopPomodoroTimer();
    return;
  }
  pomodoroNow.value = Date.now();
  if (remainingPomodoroMs(state, pomodoroNow.value) <= 0) {
    completePomodoroPhase();
  }
}

function resumePomodoroRuntime(): void {
  if (!pomodoro.value || !enabled.value || pageHidden) return;
  pomodoroNow.value = Date.now();
  if (remainingPomodoroMs(pomodoro.value, pomodoroNow.value) <= 0) {
    completePomodoroPhase();
    if (pomodoro.value) startPomodoroTimer();
    return;
  }
  startPomodoroTimer();
}

function togglePomodoro(): void {
  closeMenu({ resume: false });
  if (pomodoro.value) {
    const phase = pomodoro.value.phase;
    endPomodoro();
    showSpeech(
      {
        text: phase === "focus" ? "好，专注先到这儿。" : "好，休息先到这儿。",
        kind: "chat",
        action: "nod",
      },
      { source: "click", awaiting: false, durationMs: PET_REACTION_VISIBLE_MS, announce: true },
    );
    return;
  }
  beginPomodoroPhase("focus", { announce: true });
}

/* ---------- 接纸团 ---------- */

function clearBall(): void {
  if (ballTimer !== undefined) {
    window.clearTimeout(ballTimer);
    ballTimer = undefined;
  }
  ball.value = null;
}

function maybeSpawnBall(): void {
  if (quietChat.value || pageHidden || ball.value) return;
  if (Date.now() < ballCooldownUntil) return;
  const side: -1 | 1 = rand() < 0.5 ? -1 : 1;
  const reach = 44 + Math.round(rand() * 40);
  const lift = Math.round(rand() * 40);
  const position = computeBallPlacement({
    x: x.value,
    y: y.value,
    side,
    reach,
    lift,
    viewportWidth: viewportWidth.value,
    viewportHeight: viewportHeight.value,
  });
  ballSeq += 1;
  ball.value = { ...position, id: ballSeq };
  ballTimer = window.setTimeout(() => {
    ballTimer = undefined;
    ball.value = null;
    ballCooldownUntil = Date.now() + PET_BALL_COOLDOWN_MS / 2;
  }, PET_BALL_VISIBLE_MS);
}

function catchBall(): void {
  if (!ball.value) return;
  clearBall();
  ballCooldownUntil = Date.now() + PET_BALL_COOLDOWN_MS;
  interactedSinceShow = true;
  const titles = grantStickers(["ball-catch"]);
  showSpeech(
    { text: appendStickerNote("接住啦！身手不错。", titles), kind: "chat", action: "nod" },
    { source: "click", awaiting: false, durationMs: PET_REACTION_VISIBLE_MS, announce: true },
  );
}

/* ---------- 今日数据（真实接口）与到期复习提醒 ---------- */

/**
 * 今日数据平时由首页加载后写入共享状态；只有在交卷 / 复习等改变数据的动作后，
 * 桌宠才主动刷新一次，避免每个页面挂载都重复请求。
 */
async function refreshTodayStats(): Promise<void> {
  if (!petStore) return;
  const [reportResult, reviewResult] = await Promise.allSettled([
    getLearningReport(7),
    todayReviews(),
  ]);
  const payload: { answered?: number | null; reviewDue?: number | null } = {};
  if (reportResult.status === "fulfilled") {
    payload.answered = reportResult.value.summary.today_answered;
  }
  if (reviewResult.status === "fulfilled") {
    payload.reviewDue = reviewResult.value.items.length;
  }
  if (Object.keys(payload).length > 0) petStore.setTodayStats(payload);
}

function clearReminderTimer(): void {
  if (reminderTimer !== undefined) {
    window.clearTimeout(reminderTimer);
    reminderTimer = undefined;
  }
}

function maybeScheduleReviewReminder(): void {
  clearReminderTimer();
  const due = todayReviewCount.value;
  if (due === null || due <= 0) return;
  if (!enabled.value || suppressed.value || pageHidden || quietChat.value || reducedMotion.value) {
    return;
  }
  const today = beijingDateKey(new Date());
  if (storageGet(PET_STORAGE_REVIEW_REMINDER) === today) return;
  const schedule = (delay: number): void => {
    clearReminderTimer();
    reminderTimer = window.setTimeout(() => {
      reminderTimer = undefined;
      if (!enabled.value || suppressed.value || pageHidden || quietChat.value) return;
      const count = todayReviewCount.value;
      if (count === null || count <= 0) return;
      if (bubble.value) {
        schedule(2_500);
        return;
      }
      storageSet(PET_STORAGE_REVIEW_REMINDER, today);
      showSpeech(buildReviewReminderSpeech(count), {
        source: "event",
        awaiting: false,
        durationMs: PET_SPEECH_VISIBLE_MS,
        announce: true,
      });
    }, delay);
  };
  schedule(PET_REVIEW_REMINDER_DELAY_MS);
}

function onSignClick(): void {
  const due = todayReviewCount.value;
  navigateTo(due !== null && due > 0 ? "/wrong?tab=today" : "/");
  scheduleNextSpeech(1_500);
}

/* ---------- 学习事件反应 ---------- */

function showEventSpeech(speech: PetSpeech, titles: readonly string[]): void {
  const entry = titles.length
    ? { ...speech, text: appendStickerNote(speech.text, titles) }
    : speech;
  showSpeech(entry, {
    source: "event",
    awaiting: false,
    durationMs: PET_EVENT_VISIBLE_MS,
    announce: true,
  });
}

function reactToEvent(event: PetEvent): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  if (event.type === "answer") {
    const speech = buildAnswerReaction(event.correct, event.streak);
    const titles = event.correct
      ? grantStickers(stickersForAnswer(event.correct, event.streak))
      : [];
    showEventSpeech(speech, titles);
    return;
  }
  if (event.type === "exercise-submitted") {
    const speech = buildSubmitReaction(event.correct, event.total, event.masteryUps);
    const titles = grantStickers(
      stickersForSubmit(event.correct, event.total, event.masteryUps),
    );
    showEventSpeech(speech, titles);
    void refreshTodayStats();
    return;
  }
  const speech = buildReviewReaction(event.correct, event.mastered, event.masteryUps);
  const titles = grantStickers(
    stickersForReview(event.correct, event.mastered, event.masteryUps),
  );
  showEventSpeech(speech, titles);
  void refreshTodayStats();
}

function recordVisit(): void {
  const previous = readPetVisit(storageGet(PET_STORAGE_VISIT));
  const result = advancePetVisit(previous, new Date());
  if (result.changed) {
    storageSet(PET_STORAGE_VISIT, JSON.stringify(result.record));
  }
  visitStreak.value = result.streak;
  if (result.streak >= 3) grantStickers(["visit-3"]);
  if (beijingHour(new Date()) < 5) grantStickers(["night-owl"]);
}

/* ---------- 拖动与指针 ---------- */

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
  clearBall();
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
  const startX = Number.isFinite(event.clientX) ? event.clientX : 0;
  const startY = Number.isFinite(event.clientY) ? event.clientY : 0;
  dragStart = { x: startX, y: startY, originX: x.value, originY: y.value };
  lastDragPoint = { x: startX, y: startY };
  dragDistance = 0;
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
  dragDistance += Math.hypot(clientX - lastDragPoint.x, clientY - lastDragPoint.y);
  lastDragPoint = { x: clientX, y: clientY };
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
  const travelled = dragDistance;
  dragCandidate = false;
  dragPointerId = null;
  dragDistance = 0;
  if (!wasDragging) return;
  dragging.value = false;
  persistPosition();
  suppressClickUntil = Date.now() + CLICK_SUPPRESS_MS;
  if (cancelled) {
    scheduleNextSpeech(PET_SPEECH_GAP_MIN_MS);
    return;
  }
  const dizzy = travelled >= DIZZY_DRAG_DISTANCE;
  const entry = dizzy
    ? pickFrom(PET_DIZZY_SPEECHES, rand)
    : pickFrom(PET_DRAG_SPEECHES, rand);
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

/* ---------- 可见性、抑制与关闭/唤回 ---------- */

function pauseForVisibility(): void {
  stopFrameLoop();
  stopPomodoroTimer();
  clearBall();
  clearReminderTimer();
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
  seasonRefresh();
  scheduleFrame();
  resumePomodoroRuntime();
  maybeScheduleReviewReminder();
  if (!quietChat.value) {
    scheduleAmbient();
  }
  if (bubble.value) {
    resumeSpeechHide();
    return;
  }
  if (!quietChat.value) scheduleNextSpeech(1_200);
}

function seasonRefresh(): void {
  seasonalPropId.value = seasonalPropFor(new Date());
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
  stopFrameLoop();
  stopPomodoroTimer();
  clearBall();
  clearReminderTimer();
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  clearAngryTimer();
  clearAmbientTimer();
  stopTransient();
  removeDragListeners();
  releaseDragPointer();
  dragCandidate = false;
  dragPointerId = null;
  dragDistance = 0;
  dragging.value = false;
  closeMenu({ resume: false });
  if (bookOpen.value) closeBook();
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
    resumePomodoroRuntime();
    scheduleInitialSpeech(600);
    scheduleAmbient();
    preloadAction(displayAction.value);
    maybeScheduleReviewReminder();
  }
}

function closePet(): void {
  enabled.value = false;
  storageSet(PET_STORAGE_ENABLED, "0");
  endPomodoro();
  clearBall();
  clearReminderTimer();
  if (bookOpen.value) {
    bookOpen.value = false;
    if (typeof document !== "undefined") {
      document.removeEventListener("keydown", onBookKeyDown);
    }
  }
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
  dragDistance = 0;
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
  seasonRefresh();
  const next = hasCustomPosition.value
    ? clampPosition(x.value, y.value)
    : defaultPosition();
  x.value = next.x;
  y.value = next.y;
  if (!hasCustomPosition.value) syncDefaultPosition();
  if (!pageHidden) {
    scheduleInitialSpeech(380, "restore");
    scheduleAmbient();
    maybeScheduleReviewReminder();
  }
  preloadAction(displayAction.value);
  void nextTick(() => focusElement(moverRef.value));
}

function closePetFromMenu(): void {
  dismissMenu();
  closePet();
}

function onMotionPreferenceChange(event: MediaQueryListEvent): void {
  reducedMotion.value = event.matches;
}

/* ---------- 侦听与生命周期 ---------- */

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
    clearBall();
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
  } else if (enabled.value && !suppressed.value && !pageHidden && !quietChat.value) {
    scheduleAmbient();
    scheduleNextSpeech(1_200);
  }
});

watch(quietChat, (quiet) => {
  if (quiet) {
    clearSpeechNextTimer();
    clearAmbientTimer();
    clearAngryTimer();
    clearReminderTimer();
    return;
  }
  if (enabled.value && !suppressed.value && !pageHidden && !reducedMotion.value) {
    // 由“继续搭话”等方法自行排定气泡时，不覆盖更早的定时器。
    if (speechNextTimer === undefined) scheduleNextSpeech(1_200);
    if (ambientTimer === undefined) scheduleAmbient();
    maybeScheduleReviewReminder();
  }
});

watch(examQuiet, (quiet) => {
  if (!quiet) return;
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  clearAmbientTimer();
  clearAngryTimer();
  clearReminderTimer();
  stopTransient();
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
});

watch(todayReviewCount, (due) => {
  if (due !== null && due > 0) {
    maybeScheduleReviewReminder();
  } else {
    clearReminderTimer();
  }
});

watch(
  () => petStore?.eventSeq ?? 0,
  (seq) => {
    if (!petStore || seq === handledEventSeq) return;
    handledEventSeq = seq;
    const event = petStore.lastEvent;
    if (event) reactToEvent(event);
  },
);

onMounted(() => {
  if (typeof window === "undefined") return;
  updateViewport();
  handledEventSeq = petStore?.eventSeq ?? 0;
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
  if (enabled.value) recordVisit();
  if (enabled.value && !suppressed.value && !pageHidden) {
    startPomodoroTimer();
    scheduleInitialSpeech();
    scheduleAmbient();
    preloadAction(displayAction.value);
    maybeScheduleReviewReminder();
  }
});

onBeforeUnmount(() => {
  if (typeof window === "undefined") return;
  window.removeEventListener("resize", onResize);
  if (typeof document !== "undefined") {
    document.removeEventListener("visibilitychange", onVisibilityChange);
    document.removeEventListener("keydown", onBookKeyDown);
  }
  removeMenuListeners();
  clearDefaultAnchorWatch();
  removeDragListeners();
  releaseDragPointer();
  stopFrameLoop();
  stopPomodoroTimer();
  clearBall();
  clearReminderTimer();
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
      'page-page-pet--fading': fading,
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

    <span class="page-page-pet__prop-layer" aria-hidden="true">
      <img
        v-if="seasonalMeta"
        class="page-page-pet__prop page-page-pet__prop--seasonal"
        :src="seasonalMeta.src"
        :alt="seasonalMeta.label"
        :style="propStyle(seasonalMeta)"
        draggable="false"
        @error="hideBrokenImage"
      />
    </span>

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
        <span
          v-if="showSleepFx"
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

    <button
      v-if="ball"
      :key="ball.id"
      class="page-page-pet__ball"
      type="button"
      :style="{ left: `${ball.left}px`, top: `${ball.top}px` }"
      aria-label="接住页页抛出的纸团"
      title="接住纸团"
      @click.stop="catchBall"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path
          d="M4.6 8.4l4-3 3.2 2.3 3.4-2.1 4.2 3.1-2.1 3.4 2 3.1-3.2 4-3.5-1.9-3.2 2.3-4-3.2 1.9-3.3z"
          fill="#fffdf8"
          stroke="#2d3a52"
          stroke-width="1.4"
          stroke-linejoin="round"
        />
        <path
          d="M8.6 5.4l2.8 5.2m1.6-2.9.4 5.6m2.8-4.6-1.4 5.4"
          fill="none"
          stroke="#8a91a0"
          stroke-width="1.1"
          stroke-linecap="round"
        />
      </svg>
    </button>

    <button
      v-if="signVisible"
      class="page-page-pet__sign"
      type="button"
      :style="signStyle"
      :aria-label="signLabel"
      :title="signLabel"
      @click.stop="onSignClick"
    >
      <img
        class="page-page-pet__sign-prop"
        :src="PET_PROP_META.blank_sign.src"
        alt=""
        draggable="false"
        @error="hideBrokenImage"
      />
      <span class="page-page-pet__sign-text" aria-hidden="true">
        <span v-if="signLineOne">{{ signLineOne }}</span>
        <span v-if="signLineTwo">{{ signLineTwo }}</span>
      </span>
    </button>

    <div
      v-if="pomodoroActive"
      class="page-page-pet__timer"
      role="timer"
      :aria-label="pomodoroPill"
    >
      {{ pomodoroPill }}
    </div>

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
      <button
        v-if="bubble.cta"
        class="page-page-pet__cta"
        type="button"
        @click="onBubbleCta"
      >
        {{ bubble.cta.label }} →
      </button>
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
        type="button"
        role="menuitem"
        :data-pomodoro="pomodoroPhase ?? undefined"
        @click="togglePomodoro"
      >
        {{ pomodoroMenuLabel }}
      </button>
      <button type="button" role="menuitem" @click="goToday">
        查看今日任务
      </button>
      <button type="button" role="menuitem" @click="openBook">
        书签收集册（{{ earnedStickerCount }}/{{ PET_STICKERS.length }}）
      </button>
      <button
        type="button"
        role="menuitem"
        :aria-pressed="seasonalOn"
        @click="toggleSeasonal"
      >
        季节挂件：{{ seasonalOn ? "开" : "关" }}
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

  <template v-if="bookOpen && enabled && !suppressed">
    <div class="page-page-pet__book-backdrop" aria-hidden="true" @click="closeBook"></div>
    <section
      class="page-page-pet__book"
      role="dialog"
      aria-modal="true"
      aria-labelledby="page-pet-book-title"
    >
      <header class="page-page-pet__book-head">
        <div class="page-page-pet__book-title">
          <strong id="page-pet-book-title">书签收集册</strong>
          <span>{{ earnedStickerCount }} / {{ PET_STICKERS.length }}</span>
        </div>
        <button
          ref="bookCloseRef"
          class="page-page-pet__book-close"
          type="button"
          aria-label="关闭书签收集册"
          @click="closeBook"
        >
          ×
        </button>
      </header>
      <p class="page-page-pet__book-hint">
        书签只在真实的学习与互动里解锁，不设积分和抽奖。<template v-if="visitStreak > 1">已连续陪伴 {{ visitStreak }} 天。</template>
      </p>
      <ul class="page-page-pet__book-grid">
        <li
          v-for="sticker in PET_STICKERS"
          :key="sticker.id"
          class="pet-sticker"
          :class="{ 'pet-sticker--locked': !stickers[sticker.id] }"
        >
          <span class="pet-sticker__icon" aria-hidden="true">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path v-for="(d, index) in sticker.iconPaths" :key="index" :d="d" />
            </svg>
          </span>
          <strong>{{ sticker.title }}</strong>
          <span class="pet-sticker__desc">{{ sticker.description }}</span>
          <time v-if="stickers[sticker.id]" class="pet-sticker__date">
            {{ formatStickerDate(stickers[sticker.id]!) }}
          </time>
          <span v-else class="pet-sticker__locked">未解锁</span>
        </li>
      </ul>
    </section>
  </template>
</template>
