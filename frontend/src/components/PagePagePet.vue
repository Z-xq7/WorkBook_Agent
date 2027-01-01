<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import PetBookmark from "@/components/PetBookmark.vue";
import { useOptionalPetStore, type PetEvent } from "@/stores/pagePet";
import { useOptionalTodayPlanStore } from "@/stores/todayPlan";
import { useOptionalUserSettings } from "@/stores/userSettings";
import { beijingDateKey, beijingHour } from "@/utils/beijingTime";
import {
  PET_ACTION_META,
  PET_AMBIENT_MAX_MS,
  PET_AMBIENT_MIN_MS,
  PET_AVATAR_SRC,
  PET_BALL_COOLDOWN_MS,
  PET_BALL_VISIBLE_MS,
  PET_BUBBLE_WIDTH,
  PET_CADENCE,
  PET_CLICK_SPEECHES,
  PET_DIZZY_SPEECHES,
  PET_DOCKED_BUBBLE_WIDTH,
  PET_DRAG_SPEECHES,
  PET_EVENT_VISIBLE_MS,
  PET_HEIGHT,
  PET_IGNORED_REST_THRESHOLD,
  PET_INITIAL_SPEECH_DELAY_MS,
  PET_LONELY_LINES,
  PET_POMODORO_BREAK_MS,
  PET_POMODORO_BUBBLE_MS,
  PET_POMODORO_PRESETS,
  PET_PROP_META,
  PET_REACTION_VISIBLE_MS,
  PET_REST_DURATION_MS,
  PET_REVIEW_REMINDER_DELAY_MS,
  PET_SHY_SPEECHES,
  PET_SPEECH_KIND_LABELS,
  PET_SPEECH_VISIBLE_MS,
  PET_STICKER_BUBBLE_MS,
  PET_STICKERS,
  PET_WIDTH,
  advancePetStudyDay,
  appendStickerNote,
  buildAnswerReaction,
  buildPetSpeechPool,
  buildReviewReaction,
  buildReviewReminderSpeech,
  buildSubmitReaction,
  clampPetPosition,
  computeBallPlacement,
  computeBubblePlacement,
  computeSidebarDock,
  earnPetSticker,
  formatPomodoroClock,
  isPetSuppressedAt,
  isPetSuppressedByScope,
  isSpeechHoldAction,
  needsFadeOut,
  pausePomodoro,
  pickFrom,
  pickPetSpeech,
  pomodoroPillText,
  readPetPomodoro,
  readPetStorage,
  readPetStickers,
  readPetStudyDay,
  remainingPomodoroMs,
  removePetStorage,
  resumePomodoro,
  seasonalPropFor,
  startBreakPomodoro,
  startFocusPomodoro,
  stickersForAnswer,
  stickersForReview,
  stickersForSubmit,
  writePetStorage,
  type PetAction,
  type PetPomodoroPhase,
  type PetPomodoroPreset,
  type PetPomodoroState,
  type PetPropId,
  type PetPropMeta,
  type PetSpeech,
  type PetStickerDef,
  type PetStickerId,
  type PetStickerState,
  type PetStorageKey,
  type PetTemperament,
  DEFAULT_PET_SETTINGS,
  normalizePetSettings,
  type PetCompanionSettings,
} from "@/utils/pagePagePet";
import { PET_ASK_PLAIN_LABEL } from "@/utils/petAsk";

const props = defineProps<{
  random?: () => number;
  path?: string;
  navigate?: (to: string) => void;
}>();

type SpeechSource = "auto" | "restore" | "click" | "drag" | "angry" | "event";
type NotificationState = "unsupported" | "default" | "granted" | "denied";
type PopoverFocusTarget = "mover" | "more" | "timer" | null;

const petStore = useOptionalPetStore();
const todayPlan = useOptionalTodayPlanStore();
const userSettings = useOptionalUserSettings();

const MARGIN = 12;
const DRAG_THRESHOLD = 4;
const CLICK_SUPPRESS_MS = 400;
const DIZZY_DRAG_DISTANCE = 720;
const PAT_CHAIN_MS = 1_800;
const FADE_OUT_MS = 130;
const SIGN_WIDTH_DOCKED = 92;
const SIGN_WIDTH_FREE = 96;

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

function viewportSize(): { width: number; height: number } {
  if (typeof window === "undefined") return { width: 1280, height: 800 };
  return { width: window.innerWidth || 1280, height: window.innerHeight || 800 };
}

function domRect(selector: string): DOMRect | null {
  if (typeof document === "undefined") return null;
  const element = document.querySelector<HTMLElement>(selector);
  if (!element || typeof element.getBoundingClientRect !== "function") return null;
  const rect = element.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0 ? rect : null;
}

function lastNavLinkBottom(): number | null {
  if (typeof document === "undefined") return null;
  const links = document.querySelectorAll<HTMLElement>(".sidebar-nav a");
  if (links.length === 0) return null;
  const rect = links[links.length - 1]!.getBoundingClientRect();
  return rect.height > 0 ? rect.bottom : null;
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

const pathValue = computed(() => {
  if (typeof props.path === "string" && props.path) return props.path;
  return typeof window !== "undefined" ? window.location.pathname : "";
});
const onExercise = computed(() => isExerciseRoute(pathValue.value));
const onAssistant = computed(() => isAssistantRoute(pathValue.value));
const onGenerate = computed(() => isGenerateRoute(pathValue.value));

/* ---------- 学习伙伴设置与按用户隔离的本地存储 ---------- */

const localSettings = ref<PetCompanionSettings>({ ...DEFAULT_PET_SETTINGS });
const settings = computed<PetCompanionSettings>(
  () => petStore?.settings ?? localSettings.value,
);
const enabled = computed(() => settings.value.enabled);
const seasonalOn = computed(() => settings.value.seasonal);
const temperament = computed<PetTemperament>(() => settings.value.temperament);
const cadence = computed(() => PET_CADENCE[temperament.value]);
const userId = computed(() => petStore?.userId ?? "local");

function updateSettings(patch: Partial<PetCompanionSettings>): void {
  if (petStore) {
    petStore.updateSettings(patch);
    return;
  }
  localSettings.value = normalizePetSettings({ ...localSettings.value, ...patch });
}

function readStored<T extends PetStorageKey>(key: T): string | null {
  return readPetStorage(userId.value, key);
}

function writeStored(key: PetStorageKey, value: string): void {
  writePetStorage(userId.value, key, value);
}

function removeStored(key: PetStorageKey): void {
  removePetStorage(userId.value, key);
}

function readStoredPosition(): { x: number; y: number } | null {
  const raw = readStored("position");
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

const chatPaused = ref(readStored("chatPaused") === "1");
const stickers = ref<PetStickerState>(readPetStickers(readStored("stickers")));
const studyStreak = ref<number>(readPetStudyDay(readStored("studyDays"))?.streak ?? 0);

function resolveInitialWorn(): string {
  const raw = readStored("bookmarkWear");
  if (!raw) return "";
  return stickers.value[raw] && PET_STICKERS.some((item) => item.id === raw) ? raw : "";
}
const wornId = ref<string>(resolveInitialWorn());

const persistedPomodoro = readPetPomodoro(readStored("pomodoro"));
const initialPomodoro =
  persistedPomodoro && remainingPomodoroMs(persistedPomodoro, Date.now()) > 0
    ? persistedPomodoro
    : null;
if (persistedPomodoro && !initialPomodoro) removeStored("pomodoro");

/* ---------- 位置与吸附侧栏 ---------- */

const viewportWidth = ref(viewportSize().width);
const viewportHeight = ref(viewportSize().height);

function clampPosition(nextX: number, nextY: number): { x: number; y: number } {
  return clampPetPosition(
    nextX,
    nextY,
    { width: viewportWidth.value, height: viewportHeight.value },
    MARGIN,
  );
}

interface PetSpot {
  x: number;
  y: number;
  docked: boolean;
}

function sidebarDockSpot(): { x: number; y: number } | null {
  const sidebar = domRect(".app-sidebar");
  const account = domRect(".account.sidebar-user");
  const navBottom = lastNavLinkBottom();
  if (!sidebar || !account || navBottom === null) return null;
  return computeSidebarDock({
    sidebarLeft: sidebar.left,
    sidebarWidth: sidebar.width,
    navBottom,
    accountTop: account.top,
  });
}

/**
 * 默认落位：
 * 1. 学习助手 / 作答页 / 出题结果吸底条使用页面专属留白；
 * 2. 普通页面优先吸附左侧导航栏空白区（导航与账号卡之间），不遮挡正文内容；
 * 3. 侧栏空间不足时，错题复习页回退正文左下角（避免压住卡片右下角的「提交复习」），其余页面回退右下角。
 */
function defaultSpot(): PetSpot {
  const width = viewportWidth.value;
  const height = viewportHeight.value;
  const path = pathValue.value;

  if (isAssistantRoute(path)) {
    const sidebar = domRect(".assistant-sidebar");
    if (sidebar) {
      const point = clampPosition(
        sidebar.right - PET_WIDTH - 10,
        Math.min(sidebar.bottom, height) - PET_HEIGHT - 26,
      );
      return { ...point, docked: false };
    }
  }

  if (isExerciseRoute(path)) {
    const controls = domRect(".exercise-controls--sticky");
    if (controls) {
      const side = domRect(".exercise-side");
      const rightEdge = side ? side.right : width - 24;
      const point = clampPosition(rightEdge - PET_WIDTH - 6, controls.top - PET_HEIGHT - 8);
      return { ...point, docked: false };
    }
  }

  if (isGenerateRoute(path)) {
    const actionBar = domRect(".result-action-bar");
    if (actionBar) {
      const point = clampPosition(width - PET_WIDTH - 30, actionBar.top - PET_HEIGHT - 8);
      return { ...point, docked: false };
    }
  }

  const dock = sidebarDockSpot();
  if (dock) {
    const point = clampPosition(dock.x, dock.y);
    return { ...point, docked: true };
  }

  if (/^\/wrong(?:\/|$)/.test(path)) {
    const main = domRect(".app-main");
    if (main) {
      const point = clampPosition(main.left + 24, height - PET_HEIGHT - 26);
      return { ...point, docked: false };
    }
  }

  const point = clampPosition(width - PET_WIDTH - 30, height - PET_HEIGHT - 26);
  return { ...point, docked: false };
}

function defaultAnchorReady(): boolean {
  const path = pathValue.value;
  if (isAssistantRoute(path)) return domRect(".assistant-sidebar") !== null;
  if (isExerciseRoute(path)) return domRect(".exercise-controls--sticky") !== null;
  if (isGenerateRoute(path)) return domRect(".result-action-bar") !== null;
  return true;
}

function initialSuppressed(): boolean {
  return (
    isPetSuppressedAt(viewportWidth.value, pathValue.value) ||
    isPetSuppressedByScope(settings.value.scope, pathValue.value)
  );
}

const hasCustomPosition = ref(false);
const storedPosition = readStoredPosition();
const initialSpot: PetSpot = storedPosition
  ? { ...clampPosition(storedPosition.x, storedPosition.y), docked: false }
  : defaultSpot();
if (storedPosition) hasCustomPosition.value = true;
const x = ref(initialSpot.x);
const y = ref(initialSpot.y);
const docked = ref(initialSpot.docked);

const suppressed = ref(initialSuppressed());
const reducedMotion = ref(prefersReducedMotion());

/* ---------- 展示状态 ---------- */

const transientAction = ref<PetAction | null>(null);
const fading = ref(false);
const dragging = ref(false);
const bubble = ref<PetSpeech | null>(null);
const bubbleSource = ref<SpeechSource | null>(null);
const liveAnnouncement = ref("");
const failedActions = ref<Set<PetAction>>(new Set());
const menuOpen = ref(false);
const menuMoreOpen = ref(false);
const timerPanelOpen = ref(false);
const moverRef = ref<HTMLButtonElement | null>(null);
const restoreRef = ref<HTMLButtonElement | null>(null);
const menuRef = ref<HTMLElement | null>(null);
const timerPanelRef = ref<HTMLElement | null>(null);
const timerRef = ref<HTMLButtonElement | null>(null);
const moreBtnRef = ref<HTMLButtonElement | null>(null);
const bookOpen = ref(false);
const bookRef = ref<HTMLElement | null>(null);
const bookCloseRef = ref<HTMLButtonElement | null>(null);
const earnedStickerCount = computed(() => Object.keys(stickers.value).length);

const seasonalPropId = ref<PetPropId | null>(seasonalPropFor(new Date()));
const seasonalMeta = computed<PetPropMeta | null>(() =>
  seasonalOn.value && seasonalPropId.value ? PET_PROP_META[seasonalPropId.value] : null,
);

const wornSticker = computed<PetStickerDef | null>(() => {
  if (!wornId.value || !stickers.value[wornId.value]) return null;
  return PET_STICKERS.find((item) => item.id === wornId.value) ?? null;
});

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
const pomodoroPaused = computed(() => pomodoro.value?.paused === true);
const menuTimerLabel = computed(() => {
  const state = pomodoro.value;
  if (!state) return "开始专注";
  const clock = formatPomodoroClock(pomodoroRemaining.value);
  if (state.phase === "break") return `休息中（${clock}）`;
  return state.paused ? `专注已暂停（${clock}）` : `专注中（${clock}）`;
});

const notificationPermission = ref<NotificationState>(
  typeof window !== "undefined" && "Notification" in window
    ? (Notification.permission as NotificationState)
    : "unsupported",
);

const todayAnswered = computed<number | null>(
  () => todayPlan?.plan?.today_answered ?? petStore?.todayAnswered ?? null,
);
const todayReviewCount = computed<number | null>(
  () => todayPlan?.plan?.due_review_count ?? petStore?.todayReviewCount ?? null,
);
const dailyGoal = computed<number | null>(() => {
  const fromPlan = todayPlan?.plan?.daily_goal;
  if (typeof fromPlan === "number" && fromPlan > 0) return fromPlan;
  return userSettings?.loaded ? userSettings.preferences.daily_goal : null;
});

/** 挂牌只显示一条核心信息：有待复习先显示待复习，否则显示今日进度。 */
const signText = computed(() => {
  const due = todayReviewCount.value;
  if (due !== null && due > 0) return `待复习 ${due}`;
  const answered = todayAnswered.value;
  if (answered === null) return "";
  const goal = dailyGoal.value;
  return goal && goal > 0 ? `今日 ${answered}/${goal}` : `今日 ${answered} 题`;
});
const signVisible = computed(() => signText.value !== "");
const signLabel = computed(() => {
  const parts: string[] = [];
  if (todayAnswered.value !== null) {
    const goal = dailyGoal.value;
    parts.push(
      goal && goal > 0
        ? `今日已答 ${todayAnswered.value} 题，目标 ${goal} 题`
        : `今日已答 ${todayAnswered.value} 题`,
    );
  }
  if (todayReviewCount.value !== null && todayReviewCount.value > 0) {
    parts.push(`待复习 ${todayReviewCount.value} 道`);
  }
  return `${parts.join("，") || "暂未记录"}；点击打开今日任务`;
});
const signStyle = computed<Record<string, string>>(() => {
  if (docked.value) {
    return {
      left: "50%",
      top: "-72px",
      width: `${SIGN_WIDTH_DOCKED}px`,
      transform: "translateX(-50%)",
    };
  }
  // 普通页面挂在页页左上角、与头平齐，不遮挡桌宠身体。
  return {
    left: `${-SIGN_WIDTH_FREE + 20}px`,
    top: "8px",
    width: `${SIGN_WIDTH_FREE}px`,
    transform: "none",
  };
});

const ball = ref<{ left: number; top: number; id: number } | null>(null);

const askContext = computed(() => petStore?.askContext ?? null);
const askLabel = computed(() => askContext.value?.label ?? PET_ASK_PLAIN_LABEL);

const examQuiet = computed(() => petStore?.examQuiet ?? false);

const speechMood = computed<PetAction | null>(() => {
  if (!bubble.value) return null;
  return isSpeechHoldAction(bubble.value.action) ? bubble.value.action : null;
});

const restingAction = computed<PetAction | null>(() => {
  if (pomodoroPhase.value === "focus" && !pomodoroPaused.value) return "read";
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

/** 自动闲聊与环境动作的静默条件：暂停搭话、考试中、番茄钟专注、只打开弹层/面板。 */
const autoQuiet = computed(
  () =>
    chatPaused.value ||
    examQuiet.value ||
    pomodoroPhase.value === "focus" ||
    bookOpen.value ||
    menuOpen.value ||
    timerPanelOpen.value,
);

const bubbleWidth = computed(() =>
  docked.value ? PET_DOCKED_BUBBLE_WIDTH : PET_BUBBLE_WIDTH,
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
  "--pet-bubble-width": `${bubbleWidth.value}px`,
}));

const placement = computed(() =>
  computeBubblePlacement({
    x: x.value,
    y: y.value,
    text: bubble.value?.text ?? "",
    viewportWidth: viewportWidth.value,
    viewportHeight: viewportHeight.value,
    bubbleWidth: bubbleWidth.value,
  }),
);
const bubbleBelow = computed(() => placement.value.below);
const bubbleAlignLeft = computed(() => placement.value.alignLeft);
const menuBelow = computed(() => y.value < 200);

/* ---------- 计时器与交互内部状态 ---------- */

let rafId: number | undefined;
let frameAcc = 0;
let lastFrameTs = 0;
let transientTimer: number | undefined;
let fadeTimer: number | undefined;
let speechHideTimer: number | undefined;
let speechNextTimer: number | undefined;
let ambientTimer: number | undefined;
let motionQuery: MediaQueryList | undefined;
let defaultAnchorObserver: MutationObserver | null = null;
let defaultAnchorStopTimer: number | undefined;
let layoutObserver: ResizeObserver | null = null;
let pomodoroDisplayTimer: number | undefined;
let pomodoroCompletionTimer: number | undefined;
let reminderTimer: number | undefined;
let ballTimer: number | undefined;
let ballCooldownUntil = 0;
let ballSeq = 0;

let bubbleAwaiting = false;
let interactedSinceShow = true;
let ignoredStreak = 0;
let restUntil = 0;
let lastAutoSpeechText: string | null = null;
let suppressClickUntil = 0;
let bubbleDurationMs = PET_SPEECH_VISIBLE_MS;
let bubbleHovered = false;
let bubbleFocused = false;
let pageHidden = false;
let patCount = 0;
let lastPatAt = 0;
let pendingNotice: { text: string; action: PetAction } | null = null;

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
  const frameWidth = 340;
  const frameHeight = 425;
  return {
    left: `${(meta.anchor.x / frameWidth) * 100}%`,
    top: `${(meta.anchor.y / frameHeight) * 100}%`,
    width: `${(meta.displayWidth / frameWidth) * 100}%`,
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
  if (!enabled.value || suppressed.value || pageHidden || reducedMotion.value || bookOpen.value) {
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
  bubbleDurationMs = options.durationMs ?? cadence.value.bubbleVisibleMs;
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
    if (ignoredStreak >= PET_IGNORED_REST_THRESHOLD) {
      ignoredStreak = 0;
      enterRest();
      return;
    }
  }
  scheduleNextSpeech();
}

/** 连续被忽略后减少活动、安静睡一会儿，而不是生气催促。 */
function enterRest(): void {
  restUntil = Date.now() + PET_REST_DURATION_MS;
  clearSpeechNextTimer();
  clearAmbientTimer();
  if (enabled.value && !suppressed.value && !pageHidden) {
    playTransient("sleep", 8_000);
  }
  scheduleAmbient();
  scheduleNextSpeech();
}

function clearRest(): void {
  restUntil = 0;
}

function dismissBubble(options: { keepQuiet?: boolean } = {}): void {
  const { keepQuiet = false } = options;
  clearSpeechHideTimer();
  stopTransient();
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
  if (!keepQuiet) scheduleNextSpeech();
}

function onBubbleClose(event?: MouseEvent): void {
  const trigger = event?.currentTarget;
  const shouldRestoreFocus =
    trigger instanceof HTMLElement && document.activeElement === trigger;
  dismissBubble();
  if (shouldRestoreFocus) focusElement(moverRef.value);
}

function onBubbleCta(): void {
  const cta = bubble.value?.cta;
  if (!cta) return;
  const prompt = cta.ask ? askContext.value?.prompt ?? null : null;
  dismissBubble({ keepQuiet: true });
  if (cta.ask && prompt) petStore?.requestAssistant(prompt);
  navigateTo(cta.to);
  scheduleNextSpeech(1_500);
}

function speechRange(): readonly [number, number] | null {
  const current = cadence.value;
  if (current.speechGapMinMs === null || current.speechGapMaxMs === null) return null;
  return [current.speechGapMinMs, current.speechGapMaxMs] as const;
}

function canAutoSpeak(): boolean {
  return (
    enabled.value &&
    !suppressed.value &&
    !pageHidden &&
    !reducedMotion.value &&
    !autoQuiet.value &&
    !onExercise.value &&
    speechRange() !== null
  );
}

function scheduleNextSpeech(delayMs?: number): void {
  clearSpeechNextTimer();
  if (!canAutoSpeak()) return;
  const range = speechRange()!;
  const restLeft = restUntil - Date.now();
  const delay =
    delayMs ?? randomBetween(range[0], range[1]) + (restLeft > 0 ? restLeft : 0);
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
  if (!enabled.value || suppressed.value || pageHidden || autoQuiet.value) return;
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
    durationMs: cadence.value.bubbleVisibleMs,
    announce: initial,
  });
}

function scheduleInitialSpeech(
  delay = PET_INITIAL_SPEECH_DELAY_MS,
  source: "auto" | "restore" = "auto",
): void {
  clearSpeechNextTimer();
  if (!canAutoSpeak()) return;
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

function runLonelyMoment(): void {
  const line = pickFrom(PET_LONELY_LINES, rand);
  if (!line) return;
  showSpeech(
    { text: line, kind: "chat", action: "lonely" },
    {
      source: "auto",
      awaiting: true,
      durationMs: cadence.value.bubbleVisibleMs,
      announce: false,
    },
  );
}

function runAmbient(): void {
  if (
    !enabled.value ||
    suppressed.value ||
    pageHidden ||
    autoQuiet.value ||
    typeof window === "undefined"
  ) {
    return;
  }
  const hour = beijingHour(new Date());
  if (Date.now() < restUntil) {
    if (!reducedMotion.value && !dragging.value && !transientAction.value && !bubble.value) {
      playTransient("sleep", 6_000);
    }
    scheduleAmbient();
    return;
  }
  if (
    !reducedMotion.value &&
    !dragging.value &&
    !transientAction.value &&
    !bubble.value
  ) {
    const roll = rand();
    if (onExercise.value) {
      // 练习作答中只保留低频率的安静动作，不随机弹文字、不抛纸团。
      if ((hour < 5 || hour >= 22) && roll < 0.5) playTransient("sleep", 5_000);
      else if (roll < 0.3) playTransient("sip", PET_ACTION_META.sip.durationMs + 200);
      else if (roll < 0.62) playTransient("read", 3_600);
      else if (roll < 0.86) playTransient("encourage", 2_800);
      else playTransient("bored", 3_600);
    } else if ((hour < 5 || hour >= 22) && roll < 0.45) {
      playTransient("sleep", 5_600);
    } else if (roll < 0.28) {
      playTransient("play", PET_ACTION_META.play.durationMs + 250);
      maybeSpawnBall();
    } else if (roll < 0.42) {
      playTransient("sip", PET_ACTION_META.sip.durationMs + 200);
    } else if (roll < 0.62) {
      playTransient("bored", 4_200);
    } else if (roll < 0.82) {
      if (speechRange() === null) playTransient("lonely", 3_200);
      else runLonelyMoment();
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
    autoQuiet.value
  ) {
    return;
  }
  const current = cadence.value;
  const min = onExercise.value ? current.exerciseAmbientMinMs : current.ambientMinMs;
  const max = onExercise.value ? current.exerciseAmbientMaxMs : current.ambientMaxMs;
  const delay = delayMs ?? randomBetween(min || PET_AMBIENT_MIN_MS, max || PET_AMBIENT_MAX_MS);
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
  clearRest();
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
  writeStored(
    "position",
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
  const spot = defaultSpot();
  x.value = spot.x;
  y.value = spot.y;
  docked.value = spot.docked;
}

/** 路由切换后按目标页的留白重新落位；目标页异步渲染时等锚点元素出现再落位。 */
function syncDefaultPosition(): void {
  clearDefaultAnchorWatch();
  if (hasCustomPosition.value || !enabled.value || suppressed.value) return;
  applyDefaultPosition();
  observeLayout();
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
    observeLayout();
  });
  defaultAnchorObserver.observe(anchorRoot, { childList: true, subtree: true });
  // 智能出题任务可能生成几十秒，结果区吸底操作条出现的时间晚于 6 秒。
  defaultAnchorStopTimer = window.setTimeout(
    clearDefaultAnchorWatch,
    onGenerate.value ? 120_000 : 6_000,
  );
}

/**
 * 内容高度变化（例如作答结果展开或切题）会改变底部操作栏位置；
 * 未手动拖动时重新计算默认落位，避免桌宠与挂牌压在操作按钮上。
 */
function observeLayout(): void {
  if (typeof ResizeObserver === "undefined" || typeof document === "undefined") return;
  layoutObserver?.disconnect();
  layoutObserver = null;
  const targets: HTMLElement[] = [];
  for (const selector of [".app-main", ".app-sidebar", ".exercise-controls--sticky"]) {
    const element = document.querySelector<HTMLElement>(selector);
    if (element) targets.push(element);
  }
  if (targets.length === 0) return;
  layoutObserver = new ResizeObserver(() => {
    if (hasCustomPosition.value || suppressed.value || !enabled.value) return;
    applyDefaultPosition();
  });
  for (const element of targets) layoutObserver.observe(element);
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

/* ---------- 菜单、专注面板、书签册的开关与关闭 ---------- */

function closeMenu(focus: PopoverFocusTarget = null): void {
  if (!menuOpen.value) return;
  menuOpen.value = false;
  menuMoreOpen.value = false;
  if (focus === "more") focusElement(moreBtnRef.value);
  else if (focus === "mover") focusElement(moverRef.value);
}

function closeTimerPanel(focus: PopoverFocusTarget = null): void {
  if (!timerPanelOpen.value) return;
  timerPanelOpen.value = false;
  if (focus === "timer") focusElement(timerRef.value);
}

function openMenuAtPet(): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  closeTimerPanel(null);
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  stopTransient();
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
  menuMoreOpen.value = false;
  menuOpen.value = true;
  void nextTick(() => {
    const first = menuRef.value?.querySelector<HTMLButtonElement>("button:not(:disabled)");
    focusElement(first ?? null);
  });
}

function toggleMenuFromButton(): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  if (menuOpen.value) {
    closeMenu("more");
    return;
  }
  openMenuAtPet();
}

function onMoverContextMenu(event: MouseEvent): void {
  event.preventDefault();
  openMenuAtPet();
}

function openTimerPanel(): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  closeMenu(null);
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  stopTransient();
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
  notificationPermission.value = readNotificationPermission();
  timerPanelOpen.value = true;
  void nextTick(() => {
    const first = timerPanelRef.value?.querySelector<HTMLButtonElement>("button:not(:disabled)");
    focusElement(first ?? null);
  });
}

function toggleTimerPanel(): void {
  if (timerPanelOpen.value) {
    closeTimerPanel("timer");
    return;
  }
  openTimerPanel();
}

function onDocumentPointerDown(event: PointerEvent): void {
  const target = event.target;
  if (menuOpen.value && !(target instanceof Node && menuRef.value?.contains(target))) {
    closeMenu(null);
  }
  if (
    timerPanelOpen.value &&
    !(target instanceof Node && timerPanelRef.value?.contains(target))
  ) {
    closeTimerPanel(null);
  }
}

function bookFocusables(): HTMLElement[] {
  const dialog = bookRef.value;
  if (!dialog) return [];
  return Array.from(
    dialog.querySelectorAll<HTMLElement>(
      'button:not(:disabled), [href], input:not(:disabled), [tabindex]:not([tabindex="-1"])',
    ),
  ).filter((element) => !element.hidden);
}

function trapBookFocus(event: KeyboardEvent): void {
  const focusables = bookFocusables();
  if (focusables.length === 0) {
    event.preventDefault();
    return;
  }
  const first = focusables[0]!;
  const last = focusables[focusables.length - 1]!;
  const active = document.activeElement;
  if (event.shiftKey) {
    if (active === first || !dialogContains(active)) {
      event.preventDefault();
      focusElement(last);
    }
  } else if (active === last || !dialogContains(active)) {
    event.preventDefault();
    focusElement(first);
  }
}

function dialogContains(node: Element | null): boolean {
  return Boolean(node && bookRef.value && bookRef.value.contains(node));
}

function onDocumentKeyDown(event: KeyboardEvent): void {
  if (bookOpen.value) {
    if (event.key === "Escape") {
      event.preventDefault();
      closeBook();
      return;
    }
    if (event.key === "Tab") {
      trapBookFocus(event);
    }
    return;
  }
  if (event.key !== "Escape") return;
  if (menuOpen.value) {
    event.preventDefault();
    closeMenu("more");
  } else if (timerPanelOpen.value) {
    event.preventDefault();
    closeTimerPanel("timer");
  }
}

function onDocumentFocusIn(event: FocusEvent): void {
  if (!bookOpen.value) return;
  const target = event.target;
  if (target instanceof Node && bookRef.value?.contains(target)) return;
  focusElement(bookCloseRef.value ?? bookFocusables()[0] ?? null);
}

function resetPosition(): void {
  hasCustomPosition.value = false;
  removeStored("position");
  if (!suppressed.value) {
    const spot = defaultSpot();
    x.value = spot.x;
    y.value = spot.y;
    docked.value = spot.docked;
  }
  closeMenu("more");
}

function toggleChatPause(): void {
  chatPaused.value = !chatPaused.value;
  writeStored("chatPaused", chatPaused.value ? "1" : "0");
  closeMenu("more");
  if (chatPaused.value) {
    clearSpeechHideTimer();
    clearSpeechNextTimer();
    clearAmbientTimer();
    stopTransient();
    bubble.value = null;
    bubbleSource.value = null;
    bubbleAwaiting = false;
    bubbleHovered = false;
    bubbleFocused = false;
    liveAnnouncement.value = "";
  }
}

function goToday(): void {
  closeMenu(null);
  navigateTo("/");
  scheduleNextSpeech(1_500);
}

function toggleSeasonal(): void {
  updateSettings({ seasonal: !seasonalOn.value });
  seasonalPropId.value = seasonalPropFor(new Date());
  closeMenu("more");
}

function askPet(): void {
  closeMenu(null);
  const prompt = askContext.value?.prompt ?? null;
  if (prompt) petStore?.requestAssistant(prompt);
  navigateTo("/assistant");
  scheduleNextSpeech(1_500);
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
    writeStored("stickers", JSON.stringify(state));
  }
  return titles;
}

/** 静默解锁（今日达标 / 连续学习 / 提示后答对）时提示新书签：已有气泡就追加，否则短气泡。 */
function announceStickerTitles(titles: readonly string[]): void {
  if (titles.length === 0) return;
  if (!enabled.value || suppressed.value || pageHidden) return;
  const note = `新书签：${titles.map((title) => `「${title}」`).join("")}。`;
  if (bubble.value) {
    bubble.value = { ...bubble.value, text: `${bubble.value.text} ${note}` };
    startSpeechHideTimer(Math.max(bubbleDurationMs, PET_EVENT_VISIBLE_MS));
    return;
  }
  showSpeech(
    { text: `收集到${note}`, kind: "chat", action: "nod" },
    {
      source: "event",
      awaiting: false,
      durationMs: PET_STICKER_BUBBLE_MS,
      announce: true,
    },
  );
}

function formatStickerDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return beijingDateKey(date);
}

function toggleWear(id: PetStickerId): void {
  if (!stickers.value[id]) return;
  if (wornId.value === id) {
    wornId.value = "";
    removeStored("bookmarkWear");
  } else {
    wornId.value = id;
    writeStored("bookmarkWear", id);
  }
}

function openBook(): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  closeMenu(null);
  closeTimerPanel(null);
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  stopTransient();
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bookOpen.value = true;
  // 弹层打开期间暂停背后桌宠动画与计时刷新（番茄钟按结束时间在关闭后补算）。
  stopFrameLoop();
  stopPomodoroDisplayTicker();
  void nextTick(() => focusElement(bookCloseRef.value));
}

function closeBook(): void {
  if (!bookOpen.value) return;
  bookOpen.value = false;
  focusElement(moreBtnRef.value ?? moverRef.value);
  resumePomodoroRuntime();
  scheduleFrame();
  if (pendingNotice) flushPendingNotice();
  else scheduleNextSpeech(800);
}

/* ---------- 番茄钟 ---------- */

function stopPomodoroDisplayTicker(): void {
  if (pomodoroDisplayTimer !== undefined) {
    window.clearInterval(pomodoroDisplayTimer);
    pomodoroDisplayTimer = undefined;
  }
}

function clearPomodoroCompletionTimer(): void {
  if (pomodoroCompletionTimer !== undefined) {
    window.clearTimeout(pomodoroCompletionTimer);
    pomodoroCompletionTimer = undefined;
  }
}

function stopPomodoroTicker(): void {
  stopPomodoroDisplayTicker();
  clearPomodoroCompletionTimer();
}

function schedulePomodoroCompletion(): void {
  clearPomodoroCompletionTimer();
  const state = pomodoro.value;
  if (!state || state.paused || state.endsAt === null) return;
  const delay = Math.max(0, state.endsAt - Date.now());
  pomodoroCompletionTimer = window.setTimeout(() => {
    pomodoroCompletionTimer = undefined;
    syncPomodoroTick();
  }, delay);
}

function persistPomodoro(): void {
  if (pomodoro.value) {
    writeStored("pomodoro", JSON.stringify(pomodoro.value));
  } else {
    removeStored("pomodoro");
  }
}

/**
 * 计时分两种：到点完成定时器在后台 / 关闭形象时也照常排程（用于完成与通知），
 * 每秒刷新显示只在角色可见时运行。
 */
function refreshPomodoroTimers(): void {
  stopPomodoroDisplayTicker();
  schedulePomodoroCompletion();
  if (
    typeof window === "undefined" ||
    !pomodoro.value ||
    pomodoro.value.paused ||
    pageHidden ||
    bookOpen.value
  ) {
    return;
  }
  pomodoroDisplayTimer = window.setInterval(syncPomodoroTick, 1_000);
}

function syncPomodoroTick(): void {
  const state = pomodoro.value;
  if (!state || state.paused) {
    stopPomodoroTicker();
    return;
  }
  pomodoroNow.value = Date.now();
  if (remainingPomodoroMs(state, pomodoroNow.value) <= 0) {
    completePomodoroPhase();
  }
}

function resumePomodoroRuntime(): void {
  if (!pomodoro.value) {
    stopPomodoroTicker();
    return;
  }
  pomodoroNow.value = Date.now();
  if (!pomodoro.value.paused && remainingPomodoroMs(pomodoro.value, pomodoroNow.value) <= 0) {
    completePomodoroPhase();
  }
  refreshPomodoroTimers();
}

function sendCompletionNotification(title: string, body: string): void {
  if (typeof window === "undefined" || !("Notification" in window)) return;
  if (Notification.permission !== "granted" || !document.hidden) return;
  try {
    new Notification(title, { body });
  } catch {
    // 通知失败不影响计时结果。
  }
}

function readNotificationPermission(): NotificationState {
  if (typeof window === "undefined" || !("Notification" in window)) return "unsupported";
  return Notification.permission as NotificationState;
}

async function requestNotifyPermission(): Promise<void> {
  if (!("Notification" in window)) return;
  try {
    notificationPermission.value = (await Notification.requestPermission()) as NotificationState;
  } catch {
    notificationPermission.value = readNotificationPermission();
  }
}

function startFocus(minutes: PetPomodoroPreset): void {
  if (!enabled.value || suppressed.value || pageHidden) return;
  const baseline = todayAnswered.value;
  pomodoroNow.value = Date.now();
  pomodoro.value = startFocusPomodoro(minutes, pomodoroNow.value, baseline);
  persistPomodoro();
  closeTimerPanel("timer");
  refreshPomodoroTimers();
  showSpeech(
    {
      text: `开始 ${minutes} 分钟专注，我会安静陪着你。`,
      kind: "care",
      action: "read",
    },
    {
      source: "event",
      awaiting: false,
      durationMs: PET_POMODORO_BUBBLE_MS,
      announce: true,
    },
  );
}

function togglePomodoroPause(): void {
  const state = pomodoro.value;
  if (!state || state.phase !== "focus") return;
  pomodoroNow.value = Date.now();
  pomodoro.value = state.paused
    ? resumePomodoro(state, pomodoroNow.value)
    : pausePomodoro(state, pomodoroNow.value);
  persistPomodoro();
  refreshPomodoroTimers();
}

function endPomodoroState(): void {
  stopPomodoroTicker();
  pomodoro.value = null;
  persistPomodoro();
}

function endPomodoroFromPanel(): void {
  if (!pomodoro.value) return;
  const phase = pomodoro.value.phase;
  endPomodoroState();
  closeTimerPanel("timer");
  if (!enabled.value || suppressed.value || pageHidden) return;
  showSpeech(
    {
      text: phase === "focus" ? "好，专注先到这儿。" : "好，休息先到这儿。",
      kind: "chat",
      action: "nod",
    },
    {
      source: "click",
      awaiting: false,
      durationMs: PET_REACTION_VISIBLE_MS,
      announce: true,
    },
  );
}

function canShowSpeechNow(): boolean {
  return enabled.value && !suppressed.value && !pageHidden && !bookOpen.value;
}

function deliverSystemSpeech(text: string, action: PetAction, source: SpeechSource): void {
  if (canShowSpeechNow()) {
    showSpeech(
      { text, kind: "care", action },
      {
        source,
        awaiting: false,
        durationMs: PET_POMODORO_BUBBLE_MS,
        announce: true,
      },
    );
    return;
  }
  pendingNotice = { text, action };
}

function flushPendingNotice(delayMs = 0): void {
  if (!pendingNotice || !canShowSpeechNow()) return;
  const notice = pendingNotice;
  pendingNotice = null;
  const show = (): void => {
    if (!canShowSpeechNow()) {
      if (!pendingNotice) pendingNotice = notice;
      return;
    }
    showSpeech(
      { text: notice.text, kind: "care", action: notice.action },
      {
        source: "event",
        awaiting: false,
        durationMs: PET_POMODORO_BUBBLE_MS,
        announce: true,
      },
    );
  };
  if (delayMs > 0) window.setTimeout(show, delayMs);
  else show();
}

function completePomodoroPhase(): void {
  const state = pomodoro.value;
  if (!state) return;
  if (state.phase === "focus") {
    const minutes = state.focusMinutes;
    const baseline = state.startAnswered;
    const titles = grantStickers(["focus-25"]);
    pomodoroNow.value = Date.now();
    pomodoro.value = startBreakPomodoro(pomodoroNow.value, minutes, baseline);
    persistPomodoro();
    refreshPomodoroTimers();
    const settle = async (): Promise<void> => {
      let statSuffix = "";
      if (baseline !== null && todayPlan) {
        try {
          await todayPlan.load(true);
        } catch {
          // 统计失败不补造数字。
        }
        const latest = todayPlan.plan?.today_answered;
        if (typeof latest === "number" && latest > baseline) {
          statSuffix = `，这 ${minutes} 分钟完成了 ${latest - baseline} 道题`;
        }
      }
      const text = appendStickerNote(
        `${minutes} 分钟专注完成，起来歇 ${Math.round(PET_POMODORO_BREAK_MS / 60_000)} 分钟吧${statSuffix}。`,
        titles,
      );
      deliverSystemSpeech(text, "stretch", "event");
    };
    void settle();
    sendCompletionNotification("页页 · 专注完成", `${minutes} 分钟专注完成，休息一下吧。`);
    return;
  }
  endPomodoroState();
  deliverSystemSpeech("休息结束，准备好就再来一轮。", "greet", "event");
  sendCompletionNotification("页页 · 休息结束", "休息结束，准备好就再来一轮。");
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
  if (autoQuiet.value || pageHidden || ball.value || onExercise.value) return;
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
  clearRest();
  const titles = grantStickers(["ball-catch"]);
  showSpeech(
    { text: appendStickerNote("接住啦！身手不错。", titles), kind: "chat", action: "nod" },
    { source: "click", awaiting: false, durationMs: PET_REACTION_VISIBLE_MS, announce: true },
  );
}

/* ---------- 今日数据、到期提醒与学习日 ---------- */

function refreshTodayPlan(): void {
  if (!todayPlan) return;
  void todayPlan.load(true);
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
  if (
    !enabled.value ||
    suppressed.value ||
    pageHidden ||
    autoQuiet.value ||
    reducedMotion.value
  ) {
    return;
  }
  const today = beijingDateKey(new Date());
  if (readStored("reviewReminderDate") === today) return;
  const schedule = (delay: number): void => {
    clearReminderTimer();
    reminderTimer = window.setTimeout(() => {
      reminderTimer = undefined;
      if (!enabled.value || suppressed.value || pageHidden || autoQuiet.value) return;
      const count = todayReviewCount.value;
      if (count === null || count <= 0) return;
      if (bubble.value) {
        schedule(2_500);
        return;
      }
      writeStored("reviewReminderDate", today);
      showSpeech(buildReviewReminderSpeech(count), {
        source: "event",
        awaiting: false,
        durationMs: Math.max(cadence.value.bubbleVisibleMs, 6_000),
        announce: true,
      });
    }, delay);
  };
  schedule(PET_REVIEW_REMINDER_DELAY_MS);
}

function onSignClick(): void {
  // 完整今日已答、目标进度与待复习在今日任务卡中查看。
  navigateTo("/");
  scheduleNextSpeech(1_500);
}

function markStudyDay(): void {
  const previous = readPetStudyDay(readStored("studyDays"));
  const result = advancePetStudyDay(previous, new Date());
  if (!result.changed) return;
  writeStored("studyDays", JSON.stringify(result.record));
  studyStreak.value = result.streak;
  if (result.streak >= 3) {
    announceStickerTitles(grantStickers(["study-streak-3"]));
  }
}

/* ---------- 学习事件反应 ---------- */

function attachAskCta(speech: PetSpeech): PetSpeech {
  const context = askContext.value;
  if (!context) return speech;
  return {
    ...speech,
    cta: { label: context.label, to: "/assistant", ask: true },
  };
}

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
  clearRest();
  if (event.type === "answer") {
    if (event.correct) {
      const titleIds = stickersForAnswer(true, event.streak);
      if (event.hinted === true) titleIds.push("hint-solve");
      const titles = grantStickers(titleIds);
      const milestone = event.streak >= 3 && event.streak % 3 === 0;
      if (milestone) {
        showEventSpeech(buildAnswerReaction(true, event.streak), titles);
      } else {
        // 普通答对只播放短动作；有新书签时再补一条短提示。
        playTransient("nod");
        if (titles.length > 0) announceStickerTitles(titles);
      }
      return;
    }
    const speech = attachAskCta(buildAnswerReaction(false, 0));
    showEventSpeech(speech, []);
    return;
  }
  if (event.type === "exercise-submitted") {
    const ids = stickersForSubmit(event.correct, event.total, event.masteryUps);
    if (event.hintedSolved === true) ids.push("hint-solve");
    const titles = grantStickers(ids);
    showEventSpeech(
      buildSubmitReaction(event.correct, event.total, event.masteryUps),
      titles,
    );
    refreshTodayPlan();
    return;
  }
  const titles = grantStickers(
    stickersForReview(event.correct, event.mastered, event.masteryUps),
  );
  showEventSpeech(
    buildReviewReaction(event.correct, event.mastered, event.masteryUps),
    titles,
  );
  markStudyDay();
  refreshTodayPlan();
}

function recordDailyGoal(plan: { goal_reached?: boolean } | null): void {
  if (!plan?.goal_reached) return;
  announceStickerTitles(grantStickers(["daily-goal"]));
  markStudyDay();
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
  if (hasCustomPosition.value) {
    const next = clampPosition(x.value, y.value);
    x.value = next.x;
    y.value = next.y;
    return;
  }
  applyDefaultPosition();
  observeLayout();
  if (!enabled.value || hasCustomPosition.value) return;
  if (!defaultAnchorReady()) syncDefaultPosition();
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
  if (menuOpen.value) closeMenu(null);
  if (timerPanelOpen.value) closeTimerPanel(null);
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
    docked.value = false;
    clearDefaultAnchorWatch();
    interactedSinceShow = true;
    ignoredStreak = 0;
    clearRest();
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
    scheduleNextSpeech(30_000);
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
  stopPomodoroDisplayTicker();
  clearBall();
  clearReminderTimer();
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  clearAmbientTimer();
  clearTransientTimer();
  if (transientAction.value) transientAction.value = null;
  bubbleHovered = false;
  bubbleFocused = false;
}

function resumeFromVisibility(): void {
  seasonRefresh();
  resumePomodoroRuntime();
  if (!enabled.value || suppressed.value) return;
  scheduleFrame();
  maybeScheduleReviewReminder();
  if (!autoQuiet.value) {
    scheduleAmbient();
  }
  if (pendingNotice) {
    flushPendingNotice();
    return;
  }
  if (bubble.value) {
    resumeSpeechHide();
    return;
  }
  if (!autoQuiet.value) {
    scheduleNextSpeech();
  }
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
  clearBall();
  clearReminderTimer();
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  clearAmbientTimer();
  stopTransient();
  removeDragListeners();
  releaseDragPointer();
  dragCandidate = false;
  dragPointerId = null;
  dragDistance = 0;
  dragging.value = false;
  closeMenu(null);
  closeTimerPanel(null);
  if (bookOpen.value) {
    bookOpen.value = false;
  }
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
  liveAnnouncement.value = "";
  suppressClickUntil = 0;
}

function computeSuppressed(): boolean {
  return (
    isPetSuppressedAt(viewportWidth.value, pathValue.value) ||
    isPetSuppressedByScope(settings.value.scope, pathValue.value)
  );
}

function syncSuppression(): void {
  const next = computeSuppressed();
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
    maybeScheduleReviewReminder();
  }
  resumePomodoroRuntime();
}

function suspendForClosed(): void {
  haltPetRuntime();
  clearDefaultAnchorWatch();
  ignoredStreak = 0;
  interactedSinceShow = true;
  bubble.value = null;
}

function resumeForOpen(): void {
  seasonRefresh();
  const spot = hasCustomPosition.value
    ? { ...clampPosition(x.value, y.value), docked: false }
    : defaultSpot();
  x.value = spot.x;
  y.value = spot.y;
  docked.value = spot.docked;
  if (!hasCustomPosition.value) syncDefaultPosition();
  if (!pageHidden) {
    if (pendingNotice) flushPendingNotice(380);
    else scheduleInitialSpeech(380, "restore");
    scheduleAmbient();
    maybeScheduleReviewReminder();
  }
  preloadAction(displayAction.value);
  resumePomodoroRuntime();
}

function closePet(): void {
  updateSettings({ enabled: false });
}

function restorePet(): void {
  if (enabled.value || suppressed.value) return;
  updateSettings({ enabled: true });
}

function closePetFromMenu(): void {
  closeMenu(null);
  closePet();
}

function onMotionPreferenceChange(event: MediaQueryListEvent): void {
  reducedMotion.value = event.matches;
}

function onWindowScroll(): void {
  if (!bubble.value || bubbleHovered || bubbleFocused || bookOpen.value) return;
  dismissBubble({ keepQuiet: true });
  scheduleNextSpeech();
}

/* ---------- 侦听与生命周期 ---------- */

watch(
  [displayAction, reducedMotion, enabled, bookOpen],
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
  enabled,
  (nowEnabled) => {
    if (typeof window === "undefined") return;
    if (!nowEnabled) {
      suspendForClosed();
      void nextTick(() => focusElement(restoreRef.value));
      return;
    }
    resumeForOpen();
    void nextTick(() => focusElement(moverRef.value));
  },
);

watch(
  () => [settings.value.scope, pathValue.value] as const,
  () => {
    clearBall();
    syncSuppression();
    if (!enabled.value || suppressed.value || hasCustomPosition.value) return;
    syncDefaultPosition();
  },
  { flush: "post" },
);

watch(temperament, () => {
  clearSpeechNextTimer();
  clearAmbientTimer();
  if (!enabled.value || suppressed.value || pageHidden) return;
  if (!autoQuiet.value) {
    scheduleNextSpeech(1_000);
    scheduleAmbient();
  }
});

watch(reducedMotion, (reduced) => {
  if (reduced) {
    clearAmbientTimer();
    clearSpeechNextTimer();
  } else if (enabled.value && !suppressed.value && !pageHidden && !autoQuiet.value) {
    scheduleAmbient();
    scheduleNextSpeech(1_200);
  }
});

watch(autoQuiet, (quiet) => {
  if (quiet) {
    clearSpeechNextTimer();
    clearAmbientTimer();
    clearReminderTimer();
    return;
  }
  if (enabled.value && !suppressed.value && !pageHidden && !reducedMotion.value) {
    // 关闭面板或解除静默后仍按当前档位的正常间隔搭话，避免一关菜单就立刻弹出气泡。
    if (speechNextTimer === undefined) scheduleNextSpeech();
    if (ambientTimer === undefined) scheduleAmbient();
    maybeScheduleReviewReminder();
  }
});

watch(examQuiet, (quiet) => {
  if (!quiet) return;
  clearSpeechHideTimer();
  clearSpeechNextTimer();
  clearAmbientTimer();
  clearReminderTimer();
  stopTransient();
  bubble.value = null;
  bubbleSource.value = null;
  bubbleAwaiting = false;
  bubbleHovered = false;
  bubbleFocused = false;
});

watch(
  () => todayReviewCount.value,
  (due) => {
    if (due !== null && due > 0) {
      maybeScheduleReviewReminder();
    } else {
      clearReminderTimer();
    }
  },
);

watch(
  () => todayPlan?.plan ?? null,
  (plan) => {
    recordDailyGoal(plan);
  },
  { immediate: true },
);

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
  const nextSuppressed = computeSuppressed();
  if (nextSuppressed !== suppressed.value) {
    suppressed.value = nextSuppressed;
    if (nextSuppressed) haltPetRuntime();
  }
  if (typeof document !== "undefined") {
    pageHidden = document.hidden;
    document.addEventListener("visibilitychange", onVisibilityChange);
    document.addEventListener("pointerdown", onDocumentPointerDown, true);
    document.addEventListener("keydown", onDocumentKeyDown);
    document.addEventListener("focusin", onDocumentFocusIn);
    if (pageHidden) pauseForVisibility();
  }
  window.addEventListener("resize", onResize);
  window.addEventListener("scroll", onWindowScroll, { passive: true });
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
    maybeScheduleReviewReminder();
  }
  // 番茄钟独立于角色显隐：关闭桌宠或被抑制时也按时结束。
  resumePomodoroRuntime();
});

onBeforeUnmount(() => {
  if (typeof window === "undefined") return;
  window.removeEventListener("resize", onResize);
  window.removeEventListener("scroll", onWindowScroll);
  if (typeof document !== "undefined") {
    document.removeEventListener("visibilitychange", onVisibilityChange);
    document.removeEventListener("pointerdown", onDocumentPointerDown, true);
    document.removeEventListener("keydown", onDocumentKeyDown);
    document.removeEventListener("focusin", onDocumentFocusIn);
  }
  clearDefaultAnchorWatch();
  layoutObserver?.disconnect();
  layoutObserver = null;
  removeDragListeners();
  releaseDragPointer();
  stopFrameLoop();
  stopPomodoroTicker();
  clearBall();
  clearReminderTimer();
  clearSpeechHideTimer();
  clearSpeechNextTimer();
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
      'page-page-pet--docked': docked,
      'page-page-pet--menu-open': menuOpen || timerPanelOpen,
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
      aria-label="页页桌宠：点击互动，按住拖动，右键或点“⋯”打开操作"
      @pointerdown="onPointerDown"
      @click="pat"
      @contextmenu="onMoverContextMenu"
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

    <PetBookmark
      v-if="wornSticker"
      class="page-page-pet__wear"
      :sticker="wornSticker"
      :width="22"
      :height="33"
      :data-worn-id="wornSticker.id"
    />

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
      v-if="signVisible && !bubble"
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
        {{ signText }}
      </span>
    </button>

    <button
      ref="moreBtnRef"
      class="page-page-pet__more"
      type="button"
      aria-label="页页操作"
      aria-haspopup="true"
      :aria-expanded="menuOpen"
      title="页页操作"
      @pointerdown.stop
      @click.stop="toggleMenuFromButton"
    >
      ⋯
    </button>

    <button
      v-if="pomodoroActive"
      ref="timerRef"
      class="page-page-pet__timer"
      :class="{ 'page-page-pet__timer--paused': pomodoroPaused }"
      type="button"
      :aria-label="`${pomodoroPill}${pomodoroPaused ? '（已暂停）' : ''}，点击打开专注控制`"
      :aria-expanded="timerPanelOpen"
      @pointerdown.stop
      @click.stop="toggleTimerPanel"
    >
      {{ pomodoroPill }}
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
          aria-label="关闭这条提示"
          title="关闭这条提示"
          @click="onBubbleClose"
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
      v-if="timerPanelOpen"
      ref="timerPanelRef"
      class="page-page-pet__timer-panel"
      role="group"
      aria-label="专注计时"
    >
      <template v-if="!pomodoro">
        <span class="page-page-pet__timer-title">专注时长</span>
        <div class="page-page-pet__timer-presets">
          <button
            v-for="minutes in PET_POMODORO_PRESETS"
            :key="minutes"
            type="button"
            class="page-page-pet__timer-preset"
            @click="startFocus(minutes)"
          >
            {{ minutes }} 分钟
          </button>
        </div>
      </template>
      <template v-else>
        <strong class="page-page-pet__timer-status">
          {{ pomodoroPill }}<template v-if="pomodoro.paused">（已暂停）</template>
        </strong>
        <div class="page-page-pet__timer-actions">
          <button
            v-if="pomodoroPhase === 'focus'"
            type="button"
            class="page-page-pet__timer-action"
            @click="togglePomodoroPause"
          >
            {{ pomodoro.paused ? "继续" : "暂停" }}
          </button>
          <button
            type="button"
            class="page-page-pet__timer-action page-page-pet__timer-action--end"
            @click="endPomodoroFromPanel"
          >
            {{ pomodoroPhase === "focus" ? "结束专注" : "跳过休息" }}
          </button>
        </div>
      </template>
      <div v-if="notificationPermission !== 'unsupported'" class="page-page-pet__timer-notify">
        <button
          v-if="notificationPermission === 'default'"
          type="button"
          class="page-page-pet__timer-notify-btn"
          @click="requestNotifyPermission"
        >
          完成后通知我
        </button>
        <span v-else-if="notificationPermission === 'granted'" class="page-page-pet__timer-notify-state">
          页面在后台时会发送完成通知
        </span>
        <span v-else class="page-page-pet__timer-notify-state">
          浏览器已拒绝通知
        </span>
      </div>
    </div>

    <div
      v-if="menuOpen"
      ref="menuRef"
      class="page-page-pet__menu"
      role="group"
      aria-label="页页操作"
    >
      <button
        type="button"
        class="page-page-pet__menu-item page-page-pet__menu-item--primary"
        @click="goToday"
      >
        今日任务
      </button>
      <button
        type="button"
        class="page-page-pet__menu-item page-page-pet__menu-item--primary"
        @click="openTimerPanel"
      >
        {{ menuTimerLabel }}
      </button>
      <button
        type="button"
        class="page-page-pet__menu-item page-page-pet__menu-item--primary"
        @click="askPet"
      >
        {{ askLabel }}
      </button>
      <button
        type="button"
        class="page-page-pet__menu-item page-page-pet__menu-more-toggle"
        :aria-expanded="menuMoreOpen"
        aria-controls="page-page-pet-menu-more"
        @click="menuMoreOpen = !menuMoreOpen"
      >
        更多 {{ menuMoreOpen ? "▴" : "▾" }}
      </button>
      <div
        v-if="menuMoreOpen"
        id="page-page-pet-menu-more"
        class="page-page-pet__menu-more"
      >
        <button type="button" class="page-page-pet__menu-item" @click="openBook">
          书签收集册（{{ earnedStickerCount }}/{{ PET_STICKERS.length }}）
        </button>
        <button type="button" class="page-page-pet__menu-item" @click="toggleChatPause">
          {{ chatPaused ? "继续搭话" : "暂停搭话" }}
        </button>
        <button
          type="button"
          class="page-page-pet__menu-item"
          :aria-pressed="seasonalOn"
          @click="toggleSeasonal"
        >
          季节挂件：{{ seasonalOn ? "开" : "关" }}
        </button>
        <button
          type="button"
          class="page-page-pet__menu-item"
          :disabled="!hasCustomPosition"
          @click="resetPosition"
        >
          回到默认位置
        </button>
        <button
          type="button"
          class="page-page-pet__menu-item page-page-pet__menu-danger"
          @click="closePetFromMenu"
        >
          关闭桌宠
        </button>
      </div>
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
    <span class="page-page-pet__restore-name">页页</span>
    <span v-if="pomodoroActive" class="page-page-pet__restore-timer">
      {{ pomodoroPill }}{{ pomodoroPaused ? " · 已暂停" : "" }}
    </span>
  </button>

  <template v-if="bookOpen && enabled && !suppressed">
    <div class="page-page-pet__book-backdrop" aria-hidden="true" @click="closeBook"></div>
    <section
      ref="bookRef"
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
        收藏保存在本机，只对当前账号生效；解锁后可挑选一枚佩戴在页页的尾巴上。
        <template v-if="studyStreak > 1">已连续学习 {{ studyStreak }} 天。</template>
      </p>
      <ul class="page-page-pet__book-grid">
        <li
          v-for="sticker in PET_STICKERS"
          :key="sticker.id"
          class="pet-sticker"
          :class="{
            'pet-sticker--locked': !stickers[sticker.id],
            'pet-sticker--worn': wornId === sticker.id,
          }"
        >
          <span class="pet-sticker__mark">
            <PetBookmark :sticker="sticker" :width="52" :height="78" />
          </span>
          <strong>{{ sticker.title }}</strong>
          <span class="pet-sticker__desc">{{ sticker.description }}</span>
          <time v-if="stickers[sticker.id]" class="pet-sticker__date">
            {{ formatStickerDate(stickers[sticker.id]!) }}
          </time>
          <span v-else class="pet-sticker__locked">未解锁</span>
          <button
            v-if="stickers[sticker.id]"
            type="button"
            class="pet-sticker__wear-btn"
            :aria-pressed="wornId === sticker.id"
            @click="toggleWear(sticker.id)"
          >
            {{ wornId === sticker.id ? "取消佩戴" : "佩戴" }}
          </button>
        </li>
      </ul>
    </section>
  </template>
</template>
