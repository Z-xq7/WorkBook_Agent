export const PET_POMODORO_PRESETS = [15, 25, 45] as const;
export type PetPomodoroPreset = (typeof PET_POMODORO_PRESETS)[number];
export const PET_POMODORO_DEFAULT_MINUTES: PetPomodoroPreset = 25;
export const PET_POMODORO_BREAK_MS = 5 * 60 * 1000;
/** 兼容旧代码/测试的 25 分钟常量。 */
export const PET_POMODORO_FOCUS_MS = PET_POMODORO_DEFAULT_MINUTES * 60 * 1000;

export type PetPomodoroPhase = "focus" | "break";

export interface PetPomodoroState {
  readonly phase: PetPomodoroPhase;
  /** 本轮专注预设时长（分钟）。 */
  readonly focusMinutes: PetPomodoroPreset;
  /** 是否已暂停：暂停时 endsAt 为空，remainingMs 保存剩余时长。 */
  readonly paused: boolean;
  /** 运行中的结束时间戳；暂停或无效时为 null。 */
  readonly endsAt: number | null;
  /** 暂停时的剩余毫秒；运行中为 0。 */
  readonly remainingMs: number;
  /** 专注开始时的“今日已答”基线，用于结束时展示真实完成题量；未知为 null。 */
  readonly startAnswered: number | null;
}

export const PET_POMODORO_PHASE_LABELS: Record<PetPomodoroPhase, string> = {
  focus: "专注",
  break: "休息",
};

export function normalizeFocusMinutes(value: unknown): PetPomodoroPreset {
  return value === 15 || value === 45 || value === 25
    ? value
    : PET_POMODORO_DEFAULT_MINUTES;
}

export function startFocusPomodoro(
  minutes: PetPomodoroPreset,
  now: number,
  startAnswered: number | null = null,
): PetPomodoroState {
  const focusMinutes = normalizeFocusMinutes(minutes);
  return {
    phase: "focus",
    focusMinutes,
    paused: false,
    endsAt: now + focusMinutes * 60_000,
    remainingMs: 0,
    startAnswered,
  };
}

export function startBreakPomodoro(
  now: number,
  focusMinutes: PetPomodoroPreset,
  startAnswered: number | null = null,
): PetPomodoroState {
  return {
    phase: "break",
    focusMinutes: normalizeFocusMinutes(focusMinutes),
    paused: false,
    endsAt: now + PET_POMODORO_BREAK_MS,
    remainingMs: 0,
    startAnswered,
  };
}

export function pausePomodoro(state: PetPomodoroState, now: number): PetPomodoroState {
  if (state.paused || state.endsAt === null) return state;
  return {
    ...state,
    paused: true,
    endsAt: null,
    remainingMs: Math.max(0, state.endsAt - now),
  };
}

export function resumePomodoro(state: PetPomodoroState, now: number): PetPomodoroState {
  if (!state.paused) return state;
  const remainingMs = Math.max(0, state.remainingMs);
  return {
    ...state,
    paused: false,
    endsAt: now + remainingMs,
    remainingMs: remainingMs,
  };
}

/** 解析本地存储；兼容旧版 {phase, endsAt}。 */
export function readPetPomodoro(raw: string | null): PetPomodoroState | null {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    if (parsed.phase !== "focus" && parsed.phase !== "break") return null;
    const phase = parsed.phase;
    const focusMinutes = normalizeFocusMinutes(parsed.focusMinutes);
    const paused = parsed.paused === true;
    const endsAt =
      typeof parsed.endsAt === "number" && Number.isFinite(parsed.endsAt)
        ? parsed.endsAt
        : null;
    const remainingMs =
      typeof parsed.remainingMs === "number" && Number.isFinite(parsed.remainingMs)
        ? Math.max(0, parsed.remainingMs)
        : 0;
    const startAnswered =
      typeof parsed.startAnswered === "number" && Number.isFinite(parsed.startAnswered)
        ? parsed.startAnswered
        : null;
    if (!paused && endsAt === null) return null;
    if (paused && remainingMs <= 0) return null;
    return { phase, focusMinutes, paused, endsAt, remainingMs, startAnswered };
  } catch {
    return null;
  }
}

export function remainingPomodoroMs(state: PetPomodoroState, now: number): number {
  if (state.paused || state.endsAt === null) return Math.max(0, state.remainingMs);
  return Math.max(0, state.endsAt - now);
}

/** 把剩余毫秒格式化为 mm:ss（向上取整，避免刚开始就显示 24:59 之外的跳秒）。 */
export function formatPomodoroClock(ms: number): string {
  const totalSeconds = Math.max(0, Math.ceil(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

export function pomodoroPillText(state: PetPomodoroState, now: number): string {
  return `${PET_POMODORO_PHASE_LABELS[state.phase]} ${formatPomodoroClock(
    remainingPomodoroMs(state, now),
  )}`;
}
