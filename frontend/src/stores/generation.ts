import { defineStore } from "pinia";

import * as generationApi from "@/api/generation";
import type {
  CreateGenerationInput,
  ExerciseDetail,
  GenerationEvent,
  GenerationTask,
  GenerationTaskCreated,
  ObjectiveQuestionType,
} from "@/api/generation";
import { runGenerationStream } from "@/api/generationStream";
import type { GenerationStreamMode } from "@/api/generationStream";
import { ApiError } from "@/api/http";
import * as knowledgeApi from "@/api/knowledge";
import type {
  BloomLevel,
  Chapter,
  Difficulty,
  KnowledgePoint,
  KnowledgeTree,
  Subject,
} from "@/api/knowledge";

export interface GenerationInput {
  subjectId: string;
  knowledgePointIds: readonly string[];
  questionCounts: Partial<Record<ObjectiveQuestionType, number>>;
  difficulty: Difficulty | "auto";
  bloomLevels: readonly BloomLevel[];
}

let activeController: AbortController | null = null;
let streamSerial = 0;
let exerciseSerial = 0;

function messageFrom(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function canonicalInput(input: GenerationInput): CreateGenerationInput {
  const questionCounts: Record<string, number> = {};
  for (const type of Object.keys(input.questionCounts).sort()) {
    const count = input.questionCounts[type as ObjectiveQuestionType];
    if (typeof count === "number" && count > 0) {
      questionCounts[type] = count;
    }
  }
  return {
    subject_id: input.subjectId,
    knowledge_point_ids: [...new Set(input.knowledgePointIds)].sort(),
    question_counts: questionCounts,
    difficulty: input.difficulty,
    bloom_levels: [...new Set(input.bloomLevels)],
  };
}

function freshIdempotencyKey(): string {
  const uuid = globalThis.crypto?.randomUUID?.();
  if (uuid) {
    return uuid.replaceAll("-", "");
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function filterActiveTree(value: KnowledgeTree): KnowledgeTree {
  const subjects = value.subjects
    .filter((subject) => subject.is_active)
    .map((subject) => ({
      ...subject,
      chapters: (subject.chapters ?? [])
        .filter((chapter) => chapter.is_active)
        .map((chapter) => ({
          ...chapter,
          knowledge_points: (chapter.knowledge_points ?? []).filter(
            (point) => point.is_active,
          ),
        })),
    }));
  return { ...value, subjects };
}

export const useGenerationStore = defineStore("generation", {
  state: () => ({
    tree: { subjects: [], relations: [] } as KnowledgeTree,
    currentSubjectId: null as string | null,
    task: null as GenerationTask | null,
    exercise: null as ExerciseDetail | null,
    streamMode: "idle" as GenerationStreamMode,
    loading: false,
    creating: false,
    cancelling: false,
    error: "",
    conflictTaskId: null as string | null,
    idempotencyKey: null as string | null,
    idempotencyFingerprint: "",
  }),
  getters: {
    currentSubject(state): Subject | null {
      return (
        state.tree.subjects.find(
          (subject) => subject.id === state.currentSubjectId,
        ) ?? null
      );
    },
    currentChapters(): Chapter[] {
      return this.currentSubject?.chapters ?? [];
    },
    currentPoints(): KnowledgePoint[] {
      return this.currentChapters.flatMap((chapter) =>
        chapter.knowledge_points ?? [],
      );
    },
  },
  actions: {
    async loadKnowledge(): Promise<void> {
      this.loading = true;
      this.error = "";
      try {
        this.tree = filterActiveTree(await knowledgeApi.listTree(false));
        if (
          !this.tree.subjects.some(
            (subject) => subject.id === this.currentSubjectId,
          )
        ) {
          this.currentSubjectId = this.tree.subjects[0]?.id ?? null;
        }
      } catch (error) {
        this.error = messageFrom(error, "知识体系加载失败，请稍后重试");
      } finally {
        this.loading = false;
      }
    },
    selectSubject(subjectId: string): void {
      this.currentSubjectId = subjectId;
      this.error = "";
    },
    async createTask(
      input: GenerationInput,
    ): Promise<GenerationTaskCreated | null> {
      if (this.creating) {
        return null;
      }
      this.creating = true;
      this.error = "";
      this.conflictTaskId = null;
      const payload = canonicalInput(input);
      const fingerprint = JSON.stringify(payload);
      if (
        this.idempotencyKey === null ||
        this.idempotencyFingerprint !== fingerprint
      ) {
        this.idempotencyKey = freshIdempotencyKey();
        this.idempotencyFingerprint = fingerprint;
      }
      try {
        const created = await generationApi.createGenerationTask(
          payload,
          this.idempotencyKey,
        );
        this.idempotencyKey = null;
        this.idempotencyFingerprint = "";
        return created;
      } catch (error) {
        if (
          error instanceof ApiError &&
          error.code === "GENERATION_ACTIVE_SCOPE_EXISTS"
        ) {
          const existing = error.details?.existing_task_id;
          this.conflictTaskId =
            typeof existing === "string" ? existing : null;
          this.error = "该考点范围已有进行中的练习，可先查看当前任务";
        } else {
          this.error = messageFrom(error, "创建生成任务失败，请稍后重试");
        }
        return null;
      } finally {
        this.creating = false;
      }
    },
    resetIdempotency(): void {
      this.idempotencyKey = null;
      this.idempotencyFingerprint = "";
    },
    async attachTask(taskId: string): Promise<void> {
      this.stop();
      const serial = ++streamSerial;
      this.task = null;
      this.exercise = null;
      this.error = "";
      this.conflictTaskId = null;
      const controller = new AbortController();
      activeController = controller;
      try {
        const final = await runGenerationStream({
          taskId,
          signal: controller.signal,
          onEvent: (event) => {
            if (serial === streamSerial) {
              this.applyEvent(event);
            }
          },
          onSnapshot: (snapshot) => {
            if (serial === streamSerial) {
              this.task = snapshot;
            }
          },
          onModeChange: (mode) => {
            if (serial === streamSerial) {
              this.streamMode = mode;
            }
          },
        });
        if (final && serial === streamSerial) {
          this.task = final;
          await this.loadExercise(final.exercise_id);
        }
      } catch (error) {
        if (serial === streamSerial && !controller.signal.aborted) {
          this.error = messageFrom(
            error,
            "生成进度连接失败，请稍后重试",
          );
        }
      } finally {
        if (activeController === controller) {
          activeController = null;
        }
        if (serial === streamSerial) {
          this.streamMode = "idle";
        }
      }
    },
    applyEvent(event: GenerationEvent): void {
      if (!this.task || this.task.task_id !== event.data.task_id) {
        return;
      }
      if (
        event.event === "stage_changed" ||
        event.event === "first_question_ready" ||
        event.event === "question_ready"
      ) {
        this.task = {
          ...this.task,
          stage: event.event === "stage_changed" ? event.data.stage : this.task.stage,
          succeeded: event.data.succeeded,
          target: event.data.target,
        };
      }
      if (
        event.event === "first_question_ready" ||
        event.event === "question_ready"
      ) {
        const exerciseId = event.data.exercise_id;
        void this.loadExercise(exerciseId);
      } else if (event.event === "task_finished") {
        this.task = {
          ...this.task,
          status: event.data.status,
          succeeded: event.data.succeeded,
          failed: event.data.failed,
          target: event.data.target,
          error_code: event.data.error_code,
          error_message: event.data.error_message,
          tokens_in: event.data.tokens_in,
          tokens_out: event.data.tokens_out,
          cost_yuan: event.data.cost_yuan,
        };
      }
    },
    async loadExercise(exerciseId: string): Promise<void> {
      const serial = ++exerciseSerial;
      try {
        const exercise = await generationApi.getExercise(exerciseId);
        if (serial === exerciseSerial) {
          this.exercise = exercise;
        }
      } catch (error) {
        if (serial === exerciseSerial) {
          this.error = messageFrom(error, "已就绪题目加载失败，请稍后重试");
        }
      }
    },
    async cancelCurrent(): Promise<void> {
      if (
        !this.task ||
        this.cancelling ||
        (this.task.status !== "pending" && this.task.status !== "running")
      ) {
        return;
      }
      this.cancelling = true;
      this.error = "";
      try {
        const cancelled = await generationApi.cancelGenerationTask(
          this.task.task_id,
        );
        this.task = cancelled;
        this.stop();
        await this.loadExercise(cancelled.exercise_id);
      } catch (error) {
        this.error = messageFrom(error, "取消生成任务失败，请稍后重试");
      } finally {
        this.cancelling = false;
      }
    },
    stop(): void {
      streamSerial += 1;
      exerciseSerial += 1;
      activeController?.abort();
      activeController = null;
      this.streamMode = "idle";
    },
    clearCurrent(): void {
      this.stop();
      this.task = null;
      this.exercise = null;
      this.error = "";
      this.conflictTaskId = null;
      this.resetIdempotency();
    },
  },
});
