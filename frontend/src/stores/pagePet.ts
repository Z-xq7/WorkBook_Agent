import { defineStore, getActivePinia } from "pinia";

import type { PetAskContext } from "@/utils/petAsk";
import {
  DEFAULT_PET_SETTINGS,
  migrateLegacyPetStorage,
  normalizePetSettings,
  petStorageScope,
  readPetSettings,
  writePetSettings,
  type PetCompanionSettings,
} from "@/utils/petStorage";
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
  /** 答这道题前主动看过提示（用于“先思后解”书签）。 */
  readonly hinted?: boolean;
}

/** 整卷提交：只携带后端返回的真实对错数与掌握度变化。 */
export interface PetSubmitEvent {
  readonly type: "exercise-submitted";
  readonly correct: number;
  readonly total: number;
  readonly masteryUps: readonly PetMasteryUp[];
  /** 本次提交中是否有“看过提示后独立答对”的题目。 */
  readonly hintedSolved?: boolean;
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
 * 学习行为 → 桌宠的轻量事件总线，同时保存按用户隔离的“学习伙伴”设置与页面“问页页”上下文。
 *
 * 事件不排队：桌宠被隐藏 / 关闭时事件自然丢弃，不会在恢复后一次性补播。
 */
export const usePetStore = defineStore("pagePet", {
  state: () => ({
    eventSeq: 0,
    lastEvent: null as PetEvent | null,
    answerStreak: 0,
    /** 考试进行中：桌宠保持安静、只做专注动作，不做主动搭话。 */
    examQuiet: false,
    /** 由今日计划 / 首页发布、供桌宠挂牌展示的真实今日数据；null 表示尚未获取。 */
    todayAnswered: null as number | null,
    todayReviewCount: null as number | null,
    /** 本地数据作用域：真实用户为账号 ID，未绑定/未登录为 local。 */
    userId: "local",
    settings: { ...DEFAULT_PET_SETTINGS } as PetCompanionSettings,
    settingsBound: false,
    /** 当前页面提供的“问页页”上下文（作答页 / 错题页 / 结果页设置，离开时清空）。 */
    askContext: null as PetAskContext | null,
    /** 交给学习助手在下一次打开时自动发送的提问。 */
    pendingAssistantAsk: null as string | null,
  }),
  actions: {
    /** 按当前登录用户加载本地“学习伙伴”设置并迁移旧版全局键。 */
    bindUser(userId: string | null | undefined): void {
      const scope = petStorageScope(userId);
      if (this.settingsBound && this.userId === scope) return;
      if (scope !== "local") migrateLegacyPetStorage(scope);
      this.userId = scope;
      this.settings = readPetSettings(scope);
      this.settingsBound = true;
    },
    updateSettings(patch: Partial<PetCompanionSettings>): void {
      this.settings = normalizePetSettings({ ...this.settings, ...patch });
      this.settingsBound = true;
      writePetSettings(this.userId, this.settings);
    },
    emit(event: PetEvent): void {
      this.lastEvent = event;
      this.eventSeq += 1;
    },
    notifyAnswer(correct: boolean, options: { hinted?: boolean } = {}): void {
      this.answerStreak = correct ? this.answerStreak + 1 : 0;
      this.emit({
        type: "answer",
        correct,
        streak: this.answerStreak,
        hinted: options.hinted === true && correct,
      });
    },
    notifyExerciseSubmitted(
      result: SubmittedExerciseSummary,
      options: { hintedSolved?: boolean } = {},
    ): void {
      const masteryUps = extractMasteryUps(result.mastery_changes);
      this.answerStreak = 0;
      this.emit({
        type: "exercise-submitted",
        correct: result.correct_count,
        total: result.total,
        masteryUps,
        hintedSolved: options.hintedSolved === true,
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
    /** 发布今日真实数据（今日计划加载后或交卷/复习后刷新时调用）。 */
    setTodayStats(payload: { answered?: number | null; reviewDue?: number | null }): void {
      if ("answered" in payload) this.todayAnswered = payload.answered ?? null;
      if ("reviewDue" in payload) this.todayReviewCount = payload.reviewDue ?? null;
    },
    setAskContext(context: PetAskContext | null): void {
      this.askContext = context;
    },
    requestAssistant(prompt: string): void {
      const trimmed = prompt.trim();
      this.pendingAssistantAsk = trimmed ? trimmed : null;
    },
    consumeAssistantAsk(): string | null {
      const prompt = this.pendingAssistantAsk;
      this.pendingAssistantAsk = null;
      return prompt;
    },
    reset(): void {
      this.answerStreak = 0;
      this.examQuiet = false;
      this.lastEvent = null;
      this.eventSeq = 0;
      this.todayAnswered = null;
      this.todayReviewCount = null;
      this.askContext = null;
      this.pendingAssistantAsk = null;
    },
  },
});

/** 在可能没有激活 Pinia 的单元测试环境中安全获取桌宠事件总线。 */
export function useOptionalPetStore(): ReturnType<typeof usePetStore> | null {
  return getActivePinia() ? usePetStore() : null;
}
