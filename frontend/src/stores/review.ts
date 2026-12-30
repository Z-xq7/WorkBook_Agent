import { defineStore } from "pinia";

import * as feedbackApi from "@/api/feedback";
import type {
  AdminQuestionFeedbacks,
  FeedbackResolvePayload,
} from "@/api/feedback";
import * as reviewApi from "@/api/review";
import type {
  BatchReviewReceipt,
  ReviewAction,
  ReviewFilters,
  ReviewPatch,
  ReviewQuestion,
  ReviewQueueKind,
} from "@/api/review";
import { ApiError } from "@/api/http";

let listSerial = 0;
let feedbackSerial = 0;

function messageFrom(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function emptyFilters(queue: ReviewQueueKind): ReviewFilters {
  return {
    queue,
    subject_id: "",
    knowledge_point_id: "",
    question_type: "",
    model: "",
    task_id: "",
    page: 1,
    size: 20,
    sort: "quality_desc",
  };
}

export const useReviewStore = defineStore("review", {
  state: () => ({
    queue: "pending" as ReviewQueueKind,
    filters: emptyFilters("pending"),
    items: [] as ReviewQuestion[],
    total: 0,
    counts: { pending: 0, revision: 0 },
    selected: [] as { id: string; version: number }[],
    pinnedQuestionId: null as string | null,
    current: null as ReviewQuestion | null,
    feedbacks: null as AdminQuestionFeedbacks | null,
    feedbacksLoading: false,
    feedbacksError: "",
    loading: false,
    mutating: false,
    receipt: null as BatchReviewReceipt | null,
    error: "",
    notice: "",
  }),
  actions: {
    async initialize(): Promise<void> {
      await this.load(1);
    },
    async switchQueue(queue: ReviewQueueKind): Promise<void> {
      this.queue = queue;
      this.filters = emptyFilters(queue);
      this.selected = [];
      this.pinnedQuestionId = null;
      this.current = null;
      this.feedbacks = null;
      this.feedbacksLoading = false;
      this.feedbacksError = "";
      this.receipt = null;
      this.error = "";
      this.notice = "";
      await this.load(1);
    },
    async load(page?: number): Promise<void> {
      const serial = ++listSerial;
      this.filters.page = page ?? this.filters.page;
      this.loading = true;
      this.error = "";
      try {
        const result = await reviewApi.listReviewQueue({ ...this.filters });
        if (serial !== listSerial) {
          return;
        }
        this.items = result.items;
        this.total = result.total;
        this.filters.page = result.page;
        this.counts = result.counts;
        this.pinnedQuestionId = null;
      } catch (error) {
        if (serial === listSerial) {
          this.error = messageFrom(error, "审核队列加载失败，请稍后重试");
        }
      } finally {
        if (serial === listSerial) {
          this.loading = false;
        }
      }
    },
    async openQuestion(questionId: string): Promise<void> {
      const serial = ++listSerial;
      this.loading = true;
      this.error = "";
      this.selected = [];
      this.current = null;
      this.feedbacks = null;
      this.feedbacksError = "";
      this.pinnedQuestionId = null;
      try {
        const result = await reviewApi.listReviewQueue({
          ...emptyFilters("pending"),
          question_id: questionId,
        });
        if (serial !== listSerial) {
          return;
        }
        this.items = result.items;
        this.total = result.total;
        this.filters.page = 1;
        this.counts = result.counts;
        const first = result.items[0];
        if (!first) {
          this.error = "未找到该题目或题目已删除";
          return;
        }
        this.pinnedQuestionId = questionId;
        this.queue = first.status === "suspended" ? "revision" : "pending";
        this.select(first);
      } catch (error) {
        if (serial === listSerial) {
          this.error = messageFrom(
            error,
            "指定题目加载失败，请稍后重试",
          );
        }
      } finally {
        if (serial === listSerial) {
          this.loading = false;
        }
      }
    },
    async clearPinned(): Promise<void> {
      this.pinnedQuestionId = null;
      this.current = null;
      this.feedbacks = null;
      this.feedbacksError = "";
      await this.load(1);
    },
    select(item: ReviewQuestion): void {
      this.current = item;
      this.notice = "";
      this.error = "";
      this.feedbacks = null;
      this.feedbacksError = "";
      void this.loadFeedbacks(item.id);
    },
    async loadFeedbacks(questionId: string): Promise<void> {
      const serial = ++feedbackSerial;
      this.feedbacksLoading = true;
      this.feedbacksError = "";
      try {
        const result = await feedbackApi.listQuestionFeedbacks(questionId);
        if (serial !== feedbackSerial || this.current?.id !== questionId) {
          return;
        }
        this.feedbacks = result;
      } catch (error) {
        if (serial === feedbackSerial && this.current?.id === questionId) {
          this.feedbacksError = messageFrom(
            error,
            "题目反馈加载失败，请稍后重试",
          );
        }
      } finally {
        if (serial === feedbackSerial) {
          this.feedbacksLoading = false;
        }
      }
    },
    async resolveFeedback(
      feedbackId: string,
      payload: FeedbackResolvePayload,
    ): Promise<void> {
      if (!this.current || this.mutating) {
        return;
      }
      const target = this.current;
      this.mutating = true;
      this.error = "";
      this.notice = "";
      try {
        const result = await feedbackApi.resolveQuestionFeedback(
          feedbackId,
          payload,
        );
        this.notice =
          result.pending_count > 0
            ? "反馈处理结果已保存"
            : "反馈处理结果已保存，该题已无待处理反馈";
        if (this.pinnedQuestionId) {
          const pinnedId = this.pinnedQuestionId;
          const savedNotice = this.notice;
          await this.openQuestion(pinnedId);
          this.notice = savedNotice;
          return;
        }
        await this.load();
        const updated = this.items.find((item) => item.id === target.id);
        if (updated) {
          this.current = updated;
          await this.loadFeedbacks(updated.id);
        } else {
          this.current = null;
          this.feedbacks = null;
          this.feedbacksError = "";
        }
      } catch (error) {
        if (error instanceof ApiError && error.code === "REVIEW_CONFLICT") {
          this.notice = "题目已被其他管理员修改，已刷新最新版本";
          if (this.pinnedQuestionId) {
            const pinnedId = this.pinnedQuestionId;
            const savedNotice = this.notice;
            await this.openQuestion(pinnedId);
            this.notice = savedNotice;
            return;
          }
          await this.load();
          const updated = this.items.find((item) => item.id === target.id);
          this.current = updated ?? null;
          if (updated) {
            await this.loadFeedbacks(updated.id);
          } else {
            this.feedbacks = null;
          }
        } else if (
          error instanceof ApiError &&
          error.code === "FEEDBACK_ALREADY_RESOLVED"
        ) {
          const detail = error.message;
          if (this.pinnedQuestionId) {
            await this.openQuestion(this.pinnedQuestionId);
            this.error = detail;
            return;
          }
          await this.load();
          const updated = this.items.find((item) => item.id === target.id);
          if (updated) {
            this.current = updated;
            await this.loadFeedbacks(updated.id);
          } else {
            this.current = null;
            this.feedbacks = null;
            this.feedbacksError = "";
          }
          this.error = detail;
        } else {
          this.error = messageFrom(error, "处理题目反馈失败，请稍后重试");
        }
      } finally {
        this.mutating = false;
      }
    },
    toggle(item: ReviewQuestion): void {
      if (this.queue !== "pending" || item.status !== "auto_passed") {
        return;
      }
      const existing = this.selected.findIndex(
        (selected) => selected.id === item.id,
      );
      if (existing >= 0) {
        this.selected.splice(existing, 1);
      } else {
        this.selected.push({ id: item.id, version: item.version });
      }
    },
    selectPage(): void {
      if (this.queue !== "pending") {
        return;
      }
      this.selected = this.items
        .filter((item) => item.status === "auto_passed")
        .map((item) => ({ id: item.id, version: item.version }));
    },
    clearSelection(): void {
      this.selected = [];
    },
    async resolve(
      action: ReviewAction,
      patch?: ReviewPatch,
      reason?: string,
    ): Promise<void> {
      if (!this.current || this.mutating) {
        return;
      }
      const target = this.current;
      this.mutating = true;
      this.error = "";
      this.notice = "";
      try {
        const result = await reviewApi.resolveQuestion(target.id, {
          version: target.version,
          action,
          ...(patch ? { patch } : {}),
          ...(reason ? { reason } : {}),
        });
        this.notice = "审核结果已保存";
        this.selected = this.selected.filter(
          (selected) => selected.id !== target.id,
        );
        this.current =
          result.status === "discarded"
            ? null
            : {
                ...target,
                ...(patch ?? {}),
                status: result.status,
                visibility: result.visibility,
                version: result.version,
                updated_at: result.updated_at,
              };
        if (!this.current) {
          this.feedbacks = null;
          this.feedbacksError = "";
        }
        await this.load();
        if (this.current) {
          void this.loadFeedbacks(this.current.id);
        }
      } catch (error) {
        if (
          error instanceof ApiError &&
          error.code === "REVIEW_CONFLICT"
        ) {
          this.notice = "题目已被其他管理员处理，已刷新最新版本";
          this.selected = this.selected.filter(
            (selected) => selected.id !== target.id,
          );
          this.current = null;
          this.feedbacks = null;
          this.feedbacksError = "";
          await this.load();
        } else {
          this.error = messageFrom(error, "审核操作失败，请稍后重试");
        }
      } finally {
        this.mutating = false;
      }
    },
    async suspend(reason?: string): Promise<void> {
      if (!this.current || this.mutating) {
        return;
      }
      const target = this.current;
      this.mutating = true;
      this.error = "";
      try {
        await reviewApi.suspendQuestion(target.id, {
          version: target.version,
          ...(reason ? { reason } : {}),
        });
        this.notice = "题目已停用并进入复核池";
        this.current = null;
        this.feedbacks = null;
        this.feedbacksError = "";
        this.selected = this.selected.filter(
          (selected) => selected.id !== target.id,
        );
        await this.load();
      } catch (error) {
        if (
          error instanceof ApiError &&
          error.code === "REVIEW_CONFLICT"
        ) {
          this.notice = "题目已被其他管理员处理，已刷新最新版本";
          this.current = null;
          this.feedbacks = null;
          this.feedbacksError = "";
          await this.load();
        } else {
          this.error = messageFrom(error, "停用题目失败，请稍后重试");
        }
      } finally {
        this.mutating = false;
      }
    },
    async batch(
      action: "publish" | "reject",
      reason?: string,
    ): Promise<void> {
      if (this.selected.length === 0 || this.mutating) {
        return;
      }
      this.mutating = true;
      this.error = "";
      this.notice = "";
      try {
        this.receipt = await reviewApi.batchResolveReview({
          action,
          items: [...this.selected],
          ...(reason ? { reason } : {}),
        });
        this.selected = [];
        this.notice = `已处理 ${this.receipt.resolved.length} 题`;
        await this.load(1);
      } catch (error) {
        this.error = messageFrom(error, "批量审核失败，请稍后重试");
      } finally {
        this.mutating = false;
      }
    },
    async refreshAfterConflict(): Promise<void> {
      this.current = null;
      this.feedbacks = null;
      this.feedbacksError = "";
      this.selected = [];
      await this.load();
    },
  },
});
