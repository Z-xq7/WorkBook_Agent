import { defineStore, getActivePinia } from "pinia";

import {
  extractMasteryUps,
  type MasteryChangeLike,
  type PetMasteryUp,
} from "@/utils/pagePagePet";

/** 单题判定：streak 为本题答对后的连续答对题数（答错为 0）。 */
export interface PetAnswerEvent {
  readonly type: "answer";
  readonly correct: boolean;
  readonly streak: number;
}

/** 整卷提交：只携带后端返回的真实对错数与掌握度变化。 */
export interface PetSubmitEvent {
  readonly type: "exercise-submitted";
  readonly correct: number;
  readonly total: number;
  readonly masteryUps: readonly PetMasteryUp[];
}

/** 错题复习单题提交：mastered 表示本题是否已出师（wrong_status === "mastered"）。 */
export interface PetReviewEvent {
  readonly type: "review-result";
  readonly correct: boolean;
  readonly mastered: boolean;
  readonly masteryUps: readonly PetMasteryUp[];
}

export type PetEvent = PetAnswerEvent | PetSubmitEvent | PetReviewEvent;

export interface SubmittedExerciseSummary {
  readonly correct_count: number;
  readonly total: number;
  readonly mastery_changes?: readonly MasteryChangeLike[] | null;
}

export interface ReviewedQuestionSummary {
  readonly is_correct: boolean;
  readonly wrong_status: string;
  readonly mastery_changes?: readonly MasteryChangeLike[] | null;
}

/**
 * 学习行为 → 桌宠的轻量事件总线。
 *
 * 各个业务页面只负责调用 notify*；桌宠组件按事件做出反应。
 * 事件不排队：桌宠被隐藏 / 关闭时事件自然丢弃，不会在恢复后一次性补播。
 */
export const usePetStore = defineStore("pagePet", {
  state: () => ({
    eventSeq: 0,
    lastEvent: null as PetEvent | null,
    answerStreak: 0,
    /** 考试进行中：桌宠保持安静、只做专注动作，不做主动搭话。 */
    examQuiet: false,
    /** 由首页发布、供桌宠挂牌展示的真实今日数据；null 表示尚未获取。 */
    todayAnswered: null as number | null,
    todayReviewCount: null as number | null,
  }),
  actions: {
    emit(event: PetEvent): void {
      this.lastEvent = event;
      this.eventSeq += 1;
    },
    notifyAnswer(correct: boolean): void {
      this.answerStreak = correct ? this.answerStreak + 1 : 0;
      this.emit({
        type: "answer",
        correct,
        streak: this.answerStreak,
      });
    },
    notifyExerciseSubmitted(result: SubmittedExerciseSummary): void {
      const masteryUps = extractMasteryUps(result.mastery_changes);
      this.answerStreak = 0;
      this.emit({
        type: "exercise-submitted",
        correct: result.correct_count,
        total: result.total,
        masteryUps,
      });
    },
    notifyReviewResult(result: ReviewedQuestionSummary): void {
      const masteryUps = extractMasteryUps(result.mastery_changes);
      this.emit({
        type: "review-result",
        correct: result.is_correct,
        mastered: result.wrong_status === "mastered",
        masteryUps,
      });
    },
    setExamQuiet(quiet: boolean): void {
      this.examQuiet = quiet;
    },
    /** 发布今日真实数据（首页加载后或交卷/复习后刷新时调用）。 */
    setTodayStats(payload: { answered?: number | null; reviewDue?: number | null }): void {
      if ("answered" in payload) this.todayAnswered = payload.answered ?? null;
      if ("reviewDue" in payload) this.todayReviewCount = payload.reviewDue ?? null;
    },
    reset(): void {
      this.answerStreak = 0;
      this.examQuiet = false;
      this.lastEvent = null;
      this.eventSeq = 0;
      this.todayAnswered = null;
      this.todayReviewCount = null;
    },
  },
});

/** 在可能没有激活 Pinia 的单元测试环境中安全获取桌宠事件总线。 */
export function useOptionalPetStore(): ReturnType<typeof usePetStore> | null {
  return getActivePinia() ? usePetStore() : null;
}
