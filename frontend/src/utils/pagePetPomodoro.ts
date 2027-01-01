export const PET_POMODORO_FOCUS_MS = 25 * 60 * 1000;
export const PET_POMODORO_BREAK_MS = 5 * 60 * 1000;

export type PetPomodoroPhase = "focus" | "break";

export interface PetPomodoroState {
  readonly phase: PetPomodoroPhase;
  /** 结束时间戳（毫秒）；以绝对时间存储，刷新后仍可续上。 */
  readonly endsAt: number;
}

export const PET_POMODORO_PHASE_LABELS: Record<PetPomodoroPhase, string> = {
  focus: "专注",
  break: "休息",
};

export function readPetPomodoro(raw: string | null): PetPomodoroState | null {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as { phase?: unknown; endsAt?: unknown };
    if (parsed.phase !== "focus" && parsed.phase !== "break") return null;
    if (typeof parsed.endsAt !== "number" || !Number.isFinite(parsed.endsAt)) return null;
    return { phase: parsed.phase, endsAt: parsed.endsAt };
  } catch {
    return null;
  }
}

export function remainingPomodoroMs(state: PetPomodoroState, now: number): number {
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
