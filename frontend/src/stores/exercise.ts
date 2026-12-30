import { defineStore } from "pinia";

import {
  cancelGenerationTask,
  getExercise,
  getGenerationTask,
  type ExerciseDetail,
  type ExerciseMode,
  type GenerationTask,
  type SubmittedAnswer,
} from "@/api/generation";
import {
  abandonExercise,
  checkExerciseItem,
  getExerciseResult,
  saveDraft,
  setExerciseMode,
  submitExercise,
  type ExerciseResult,
} from "@/api/exercises";
import { isAnswerFilled } from "@/utils/answerFormat";
import { ApiError } from "@/api/http";
import { createWorkbookSupplement } from "@/api/workbooks";

let timer: ReturnType<typeof setTimeout> | null = null;
let serial = 0;
let startedAt: number | null = null;
let supplementTimer: ReturnType<typeof setTimeout> | null = null;
let supplementPollGeneration = 0;
let detailRefreshSerial = 0;

const SUPPLEMENT_POLL_INTERVAL_MS = 1500;
const TERMINAL_TASK_STATUSES = new Set([
  "succeeded",
  "partially_succeeded",
  "failed",
  "cancelled",
]);
const DEFINITIVE_SUPPLEMENT_ERRORS = new Set([
  "SUPPLEMENT_NOT_NEEDED",
  "SUPPLEMENT_UNAVAILABLE",
  "EXERCISE_NOT_FOUND",
  "VALIDATION_ERROR",
]);
const CONFLICT_SUPPLEMENT_ERRORS = new Set([
  "SUPPLEMENT_IN_PROGRESS",
  "GENERATION_ACTIVE_SCOPE_EXISTS",
]);

function emptyAnswer(): SubmittedAnswer {
  return { keys: [], judge_value: null, blanks: [], text: null };
}

function freshIdempotencyKey(): string {
  const uuid = globalThis.crypto?.randomUUID?.();
  if (uuid) {
    return uuid.replaceAll("-", "");
  }
  const suffix = Math.random().toString(36).slice(2).padEnd(16, "0");
  return `${Date.now().toString(36)}-${suffix}`;
}

export const useExerciseStore = defineStore("exercise", {
  state: () => ({
    detail: null as ExerciseDetail | null,
    currentIndex: 0,
    answers: {} as Record<string, SubmittedAnswer>,
    marks: {} as Record<string, boolean>,
    durations: {} as Record<string, number | null>,
    saveState: "idle" as "idle" | "saving" | "saved" | "error",
    saving: false,
    error: "",
    result: null as ExerciseResult | null,
    idempotencyKey: null as string | null,
    idFingerprint: "",
    dirtyItems: {} as Record<string, boolean>,
    supplementTaskId: null as string | null,
    supplementKey: null as string | null,
    supplementKeyExerciseId: "",
    supplementStarting: false,
    supplementCancelling: false,
    supplementError: "",
    supplementNotice: "",
    supplementPollFailed: false,
    modeSaving: false,
    checking: false,
  }),
  getters: {
    items(state) {
      return state.detail?.items ?? [];
    },
    currentItem(): ExerciseDetail["items"][number] | null {
      return this.items[this.currentIndex] ?? null;
    },
    answeredCount(state): number {
      return this.items.filter((item) => {
        const answer = state.answers[item.id];
        return Boolean(
          answer?.keys.length ||
            answer?.judge_value !== null ||
            answer?.blanks.some(Boolean) ||
            answer?.text?.trim(),
        );
      }).length;
    },
    hasActiveSupplement(state): boolean {
      return Boolean(state.detail?.workbook?.active_supplement);
    },
  },
  actions: {
    async load(id: string): Promise<void> {
      const current = ++serial;
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      detailRefreshSerial += 1;
      this.stopSupplementPolling();
      this.supplementTaskId = null;
      this.supplementStarting = false;
      this.supplementCancelling = false;
      this.supplementError = "";
      this.supplementNotice = "";
      this.supplementPollFailed = false;
      if (this.supplementKeyExerciseId !== id) {
        this.supplementKey = null;
        this.supplementKeyExerciseId = "";
      }
      this.saving = false;
      this.dirtyItems = {};
      this.saveState = "idle";
      this.result = null;
      startedAt = null;
      this.error = "";
      try {
        const detail = await getExercise(id);
        if (current !== serial) return;
        this.detail = detail;
        this.answers = Object.fromEntries(
          detail.items.map((item) => [item.id, item.draft_answer ?? emptyAnswer()]),
        );
        this.marks = Object.fromEntries(
          detail.items.map((item) => [item.id, item.marked_for_review ?? false]),
        );
        this.durations = Object.fromEntries(
          detail.items.map((item) => [item.id, item.duration_ms ?? null]),
        );
        this.currentIndex = 0;
        startedAt = Date.now();
        if (detail.workbook?.active_supplement) {
          this.supplementTaskId = detail.workbook.active_supplement.task_id;
          this.scheduleSupplementPoll();
        }
        if (detail.status === "submitted") {
          this.result = await getExerciseResult(id);
        }
      } catch (error) {
        if (current === serial) {
          this.error =
            error instanceof ApiError ? error.message : "练习加载失败";
        }
      }
    },
    mergeDetail(next: ExerciseDetail): void {
      const previous = this.detail;
      const currentItemId = previous?.items[this.currentIndex]?.id ?? null;
      const oldIds = new Set(previous?.items.map((item) => item.id) ?? []);
      this.detail = next;
      const answers: Record<string, SubmittedAnswer> = {};
      const marks: Record<string, boolean> = {};
      const durations: Record<string, number | null> = {};
      for (const item of next.items) {
        if (oldIds.has(item.id)) {
          answers[item.id] = this.answers[item.id] ?? item.draft_answer ?? emptyAnswer();
          marks[item.id] = Boolean(this.marks[item.id]);
          durations[item.id] =
            this.durations[item.id] ?? item.duration_ms ?? null;
        } else {
          answers[item.id] = item.draft_answer ?? emptyAnswer();
          marks[item.id] = item.marked_for_review ?? false;
          durations[item.id] = item.duration_ms ?? 0;
        }
      }
      this.answers = answers;
      this.marks = marks;
      this.durations = durations;
      if (currentItemId) {
        const index = next.items.findIndex((item) => item.id === currentItemId);
        if (index >= 0) {
          this.currentIndex = index;
        } else {
          this.currentIndex = Math.max(
            0,
            Math.min(this.currentIndex, next.items.length - 1),
          );
        }
      } else {
        this.currentIndex = Math.min(
          this.currentIndex,
          Math.max(0, next.items.length - 1),
        );
      }
    },
    setAnswer(answer: SubmittedAnswer): void {
      const item = this.currentItem;
      if (!item || !this.detail) return;
      this.dirtyItems[item.id] = true;
      this.answers[item.id] = answer;
      this.saveState = "idle";
      if (timer) clearTimeout(timer);
      const id = this.detail.id;
      timer = setTimeout(() => {
        void this.saveCurrent();
      }, 500);
    },
    async toggleMark(): Promise<void> {
      const item = this.currentItem;
      if (!item || !this.detail) return;
      this.marks[item.id] = !this.marks[item.id];
      await this.saveItem(this.detail.id, item.id);
    },
    async saveCurrent(): Promise<void> {
      if (!this.detail || !this.currentItem) return;
      await this.saveItem(this.detail.id, this.currentItem.id);
    },
    elapsedFor(itemId: string): number {
      const base = this.durations[itemId] ?? 0;
      if (this.currentItem?.id === itemId && startedAt !== null) {
        return base + Math.max(0, Date.now() - startedAt);
      }
      return base;
    },
    accumulateCurrent(): void {
      const item = this.currentItem;
      if (!item || startedAt === null) return;
      this.durations[item.id] =
        (this.durations[item.id] ?? 0) + Math.max(0, Date.now() - startedAt);
      startedAt = Date.now();
    },
    async saveItem(exerciseId: string, itemId: string): Promise<void> {
      this.dirtyItems[itemId] = true;
      if (this.saving) return;
      this.saving = true;
      this.saveState = "saving";
      try {
        while (Object.keys(this.dirtyItems).length > 0) {
          const nextId = Object.keys(this.dirtyItems)[0]!;
          delete this.dirtyItems[nextId];
          await saveDraft(exerciseId, {
            item_id: nextId,
            answer: this.answers[nextId] ?? emptyAnswer(),
            marked_for_review: Boolean(this.marks[nextId]),
            duration_ms: this.elapsedFor(nextId),
          });
        }
        this.saveState = "saved";
      } catch {
        this.saveState = "error";
        this.dirtyItems[itemId] = true;
      } finally {
        this.saving = false;
      }
    },
    async flushPending(): Promise<void> {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      if (!this.detail) return;
      this.accumulateCurrent();
      for (const item of this.items) {
        if (this.dirtyItems[item.id]) await this.saveItem(this.detail.id, item.id);
      }
    },
    async selectIndex(index: number): Promise<void> {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      const previous = this.currentItem;
      this.accumulateCurrent();
      if (previous && this.detail) {
        void this.saveItem(this.detail.id, previous.id);
      }
      this.currentIndex = Math.max(0, Math.min(this.items.length - 1, index));
      startedAt = Date.now();
    },
    async submit(): Promise<ExerciseResult | null> {
      if (!this.detail) return null;
      if (this.detail.workbook?.active_supplement) {
        this.error = "补题任务进行中，请等待完成或取消补题后再提交整卷";
        return null;
      }
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      this.accumulateCurrent();
      const fingerprint = this.detail.id;
      if (!this.idempotencyKey || this.idFingerprint !== fingerprint) {
        this.idempotencyKey = crypto.randomUUID().replaceAll("-", "");
        this.idFingerprint = fingerprint;
      }
      this.saving = true;
      this.error = "";
      try {
        this.result = await submitExercise(
          this.detail.id,
          this.items.map((item) => ({
            item_id: item.id,
            answer: this.answers[item.id] ?? emptyAnswer(),
            duration_ms: this.durations[item.id] ?? null,
          })),
          this.idempotencyKey,
        );
        this.idempotencyKey = null;
        return this.result;
      } catch (error) {
        this.error =
          error instanceof ApiError
            ? error.message
            : "提交失败，可安全重试";
        return null;
      } finally {
        this.saving = false;
      }
    },
    async setMode(mode: ExerciseMode): Promise<void> {
      const detail = this.detail;
      if (!detail || this.modeSaving) return;
      if ((detail.mode ?? "practice") === mode) return;
      this.modeSaving = true;
      this.error = "";
      try {
        const response = await setExerciseMode(detail.id, mode);
        if (this.detail && this.detail.id === detail.id) {
          this.detail.mode = response.mode;
        }
      } catch (error) {
        this.error =
          error instanceof ApiError ? error.message : "切换作答模式失败，请稍后重试";
      } finally {
        this.modeSaving = false;
      }
    },
    async checkCurrent(): Promise<void> {
      const detail = this.detail;
      const current = this.currentItem;
      if (!detail || !current || this.checking) return;
      if (current.check_result) return;
      const answer = this.answers[current.id] ?? emptyAnswer();
      if (!isAnswerFilled(answer)) return;
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      this.accumulateCurrent();
      const duration = this.elapsedFor(current.id);
      this.checking = true;
      this.error = "";
      try {
        const response = await checkExerciseItem(detail.id, current.id, {
          answer,
          duration_ms: duration,
        });
        if (!this.detail || this.detail.id !== detail.id) return;
        const target = this.items.find((item) => item.id === current.id);
        if (!target) return;
        const { item_id: _itemId, ...result } = response;
        target.check_result = result;
        target.is_correct = result.is_correct;
        this.answers[current.id] = result.submitted_answer;
        delete this.dirtyItems[current.id];
      } catch (error) {
        this.error =
          error instanceof ApiError ? error.message : "单题判定失败，请稍后重试";
      } finally {
        this.checking = false;
      }
    },
    async abandon(): Promise<boolean> {
      if (!this.detail) return false;
      if (this.detail.workbook?.active_supplement) {
        this.error = "补题任务进行中，请等待完成或取消补题后再放弃练习";
        return false;
      }
      try {
        this.detail = await abandonExercise(this.detail.id);
        return true;
      } catch (error) {
        this.error =
          error instanceof ApiError ? error.message : "放弃练习失败";
        return false;
      }
    },
    stopSupplementPolling(): void {
      supplementPollGeneration += 1;
      if (supplementTimer) {
        clearTimeout(supplementTimer);
        supplementTimer = null;
      }
    },
    scheduleSupplementPoll(): void {
      if (!this.supplementTaskId) return;
      if (supplementTimer) {
        clearTimeout(supplementTimer);
        supplementTimer = null;
      }
      const generation = supplementPollGeneration;
      supplementTimer = setTimeout(() => {
        void this.runSupplementPoll(generation);
      }, SUPPLEMENT_POLL_INTERVAL_MS);
    },
    applyTaskProgress(task: GenerationTask): void {
      const active = this.detail?.workbook?.active_supplement;
      if (!active || active.task_id !== task.task_id) return;
      active.status = task.status;
      active.requested = task.target > 0 ? task.target : active.requested;
      active.succeeded = task.succeeded;
      active.failed = task.failed;
      active.error_code = task.error_code;
      active.error_message = task.error_message;
    },
    async refreshDetail(): Promise<boolean> {
      if (!this.detail) return false;
      const exerciseId = this.detail.id;
      const request = ++detailRefreshSerial;
      try {
        const detail = await getExercise(exerciseId);
        if (request !== detailRefreshSerial) return false;
        if (!this.detail || this.detail.id !== exerciseId) return false;
        this.mergeDetail(detail);
        this.supplementPollFailed = false;
        return true;
      } catch {
        if (request === detailRefreshSerial) {
          this.supplementPollFailed = true;
        }
        return false;
      }
    },
    async runSupplementPoll(generation: number): Promise<void> {
      supplementTimer = null;
      const taskId = this.supplementTaskId;
      const exerciseId = this.detail?.id ?? null;
      if (!taskId || !exerciseId) return;
      let task: GenerationTask;
      try {
        task = await getGenerationTask(taskId);
      } catch {
        if (generation !== supplementPollGeneration) return;
        this.supplementPollFailed = true;
        return;
      }
      if (
        generation !== supplementPollGeneration ||
        this.supplementTaskId !== taskId ||
        this.detail?.id !== exerciseId
      ) {
        return;
      }
      this.supplementPollFailed = false;
      if (!TERMINAL_TASK_STATUSES.has(task.status)) {
        const previousSucceeded =
          this.detail.workbook?.active_supplement?.succeeded ?? 0;
        this.applyTaskProgress(task);
        if (task.succeeded !== previousSucceeded) {
          await this.refreshDetail();
          if (
            generation !== supplementPollGeneration ||
            this.supplementTaskId !== taskId ||
            this.detail?.id !== exerciseId
          ) {
            return;
          }
        }
        this.scheduleSupplementPoll();
        return;
      }
      this.stopSupplementPolling();
      this.supplementTaskId = null;
      const refreshed = await this.refreshDetail();
      if (this.detail?.id !== exerciseId) return;
      if (!refreshed && this.detail.workbook) {
        this.detail.workbook.active_supplement = null;
      }
      if (task.status === "succeeded") {
        this.supplementNotice = `补题完成：已新增 ${task.succeeded} 题。`;
      } else if (task.status === "partially_succeeded") {
        const detail = task.error_message ? `（${task.error_message}）` : "";
        this.supplementNotice = `补题完成：成功 ${task.succeeded} 题，失败 ${task.failed} 题。${detail}`;
      } else if (task.status === "cancelled") {
        this.supplementNotice = "已取消补题，已生成的题目保留。";
      } else {
        this.supplementNotice = `补题失败：${task.error_message || "未生成可用题目"}`;
      }
    },
    async startSupplement(): Promise<void> {
      if (!this.detail || this.supplementStarting) return;
      const exerciseId = this.detail.id;
      if (
        this.supplementKeyExerciseId !== exerciseId ||
        !this.supplementKey
      ) {
        this.supplementKey = freshIdempotencyKey();
        this.supplementKeyExerciseId = exerciseId;
      }
      const key = this.supplementKey;
      this.supplementStarting = true;
      this.supplementError = "";
      this.supplementNotice = "";
      this.supplementPollFailed = false;
      try {
        const created = await createWorkbookSupplement(exerciseId, key);
        if (!this.detail || this.detail.id !== exerciseId) return;
        this.supplementKey = null;
        this.supplementKeyExerciseId = "";
        this.supplementTaskId = created.task_id;
        if (this.detail.workbook) {
          this.detail.workbook.active_supplement = {
            task_id: created.task_id,
            status: created.status,
            requested: created.requested_count,
            succeeded: 0,
            failed: 0,
            error_code: null,
            error_message: null,
          };
        }
        const refreshed = this.refreshDetail();
        if (this.supplementTaskId === created.task_id) {
          this.scheduleSupplementPoll();
        }
        await refreshed;
      } catch (error) {
        if (!this.detail || this.detail.id !== exerciseId) return;
        this.supplementError =
          error instanceof ApiError
            ? error.message
            : "启动补题失败，请稍后重试";
        if (
          error instanceof ApiError &&
          DEFINITIVE_SUPPLEMENT_ERRORS.has(error.code)
        ) {
          this.supplementKey = null;
          this.supplementKeyExerciseId = "";
        }
        if (
          error instanceof ApiError &&
          CONFLICT_SUPPLEMENT_ERRORS.has(error.code)
        ) {
          const refreshed = await this.refreshDetail();
          if (refreshed && this.detail?.id === exerciseId) {
            const active = this.detail.workbook?.active_supplement;
            if (active) {
              this.supplementTaskId = active.task_id;
              this.scheduleSupplementPoll();
            }
          }
        }
      } finally {
        this.supplementStarting = false;
      }
    },
    async cancelSupplement(): Promise<void> {
      const exerciseId = this.detail?.id ?? null;
      const taskId =
        this.supplementTaskId ??
        this.detail?.workbook?.active_supplement?.task_id ??
        null;
      if (!exerciseId || !taskId || this.supplementCancelling) return;
      this.supplementCancelling = true;
      this.supplementError = "";
      try {
        await cancelGenerationTask(taskId);
        if (!this.detail || this.detail.id !== exerciseId) return;
        this.stopSupplementPolling();
        this.supplementTaskId = null;
        const refreshed = await this.refreshDetail();
        if (this.detail?.id !== exerciseId) return;
        if (!refreshed && this.detail.workbook) {
          this.detail.workbook.active_supplement = null;
        }
        this.supplementNotice = "已取消补题，已生成的题目保留。";
      } catch (error) {
        if (this.detail?.id !== exerciseId) return;
        this.supplementError =
          error instanceof ApiError
            ? error.message
            : "取消补题失败，请稍后重试";
      } finally {
        this.supplementCancelling = false;
      }
    },
    async refreshSupplement(): Promise<void> {
      const exerciseId = this.detail?.id ?? null;
      if (!exerciseId) return;
      this.supplementError = "";
      const ok = await this.refreshDetail();
      if (!ok || !this.detail || this.detail.id !== exerciseId) return;
      const active = this.detail.workbook?.active_supplement;
      if (active) {
        this.supplementTaskId = active.task_id;
        this.stopSupplementPolling();
        this.scheduleSupplementPoll();
      } else {
        this.stopSupplementPolling();
        this.supplementTaskId = null;
      }
    },
  },
});
