import { defineStore } from "pinia";

import {
  getExercise,
  type ExerciseDetail,
  type SubmittedAnswer,
} from "@/api/generation";
import {
  abandonExercise,
  getExerciseResult,
  saveDraft,
  submitExercise,
  type ExerciseResult,
} from "@/api/exercises";
import { ApiError } from "@/api/http";

let timer: ReturnType<typeof setTimeout> | null = null;
let serial = 0;

function emptyAnswer(): SubmittedAnswer {
  return { keys: [], judge_value: null, blanks: [], text: null };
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
        return Boolean(answer?.keys.length || answer?.judge_value !== null || answer?.blanks.some(Boolean) || answer?.text);
      }).length;
    },
  },
  actions: {
    async load(id: string): Promise<void> {
      const current = ++serial;
      this.error = "";
      try {
        const detail = await getExercise(id);
        if (current !== serial) return;
        this.detail = detail;
        this.answers = Object.fromEntries(detail.items.map((item) => [item.id, item.draft_answer ?? emptyAnswer()]));
        this.marks = Object.fromEntries(detail.items.map((item) => [item.id, item.marked_for_review ?? false]));
        this.durations = Object.fromEntries(detail.items.map((item) => [item.id, item.duration_ms ?? null]));
        this.currentIndex = 0;
        if (detail.status === "submitted") this.result = await getExerciseResult(id);
      } catch (error) {
        if (current === serial) this.error = error instanceof ApiError ? error.message : "练习加载失败";
      }
    },
    setAnswer(answer: SubmittedAnswer): void {
      const item = this.currentItem;
      if (!item || !this.detail) return;
      this.answers[item.id] = answer;
      this.saveState = "idle";
      if (timer) clearTimeout(timer);
      const id = this.detail.id;
      timer = setTimeout(() => { void this.saveCurrent(); }, 500);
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
    async saveItem(exerciseId: string, itemId: string): Promise<void> {
      if (this.saving) return;
      this.saving = true;
      this.saveState = "saving";
      try {
        await saveDraft(exerciseId, {
          item_id: itemId,
          answer: this.answers[itemId] ?? emptyAnswer(),
          marked_for_review: Boolean(this.marks[itemId]),
          duration_ms: this.durations[itemId] ?? null,
        });
        this.saveState = "saved";
      } catch {
        this.saveState = "error";
      } finally {
        this.saving = false;
      }
    },
    async selectIndex(index: number): Promise<void> {
      if (timer) { clearTimeout(timer); timer = null; }
      await this.saveCurrent();
      this.currentIndex = Math.max(0, Math.min(this.items.length - 1, index));
    },
    async submit(): Promise<ExerciseResult | null> {
      if (!this.detail) return null;
      if (timer) { clearTimeout(timer); timer = null; }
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
        this.error = error instanceof ApiError ? error.message : "提交失败，可安全重试";
        return null;
      } finally {
        this.saving = false;
      }
    },
    async abandon(): Promise<boolean> {
      if (!this.detail) return false;
      try {
        this.detail = await abandonExercise(this.detail.id);
        return true;
      } catch (error) {
        this.error = error instanceof ApiError ? error.message : "放弃练习失败";
        return false;
      }
    },
  },
});
