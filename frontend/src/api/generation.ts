import { apiClient } from "./http";
import type { BloomLevel, Difficulty } from "./knowledge";

export type GenerationTaskStatus =
  | "pending"
  | "running"
  | "succeeded"
  | "partially_succeeded"
  | "failed"
  | "cancelled";

export interface GenerationTask {
  task_id: string;
  exercise_id: string;
  task_type: string;
  status: GenerationTaskStatus;
  stage: string;
  target: number;
  succeeded: number;
  failed: number;
  result: Record<string, unknown> | null;
  error_code: string | null;
  error_message: string | null;
  model: string | null;
  tokens_in: number;
  tokens_out: number;
  cached_tokens_in: number;
  cost_yuan: number;
  attempts: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface GenerationTaskCreated {
  task_id: string;
  exercise_id: string;
  status: GenerationTaskStatus;
  queued: boolean;
  queue_position: number | null;
}

export const QUESTION_TYPES = [
  "single_choice",
  "multiple_choice",
  "judge",
  "fill_blank",
  "code_fill",
  "short_answer",
  "coding",
] as const;

export type QuestionTypeCode = (typeof QUESTION_TYPES)[number];

// 保留旧名称供既有模块复用；当前已包含全部七种题型。
export const OBJECTIVE_QUESTION_TYPES = QUESTION_TYPES;
export type ObjectiveQuestionType = QuestionTypeCode;
export const GENERATION_QUESTION_TYPES = QUESTION_TYPES;
export type GenerationQuestionType = QuestionTypeCode;

export const QUESTION_TYPE_LABELS: Record<string, string> = {
  single_choice: "单选题",
  multiple_choice: "多选题",
  judge: "判断题",
  fill_blank: "填空题",
  code_fill: "代码填空题",
  short_answer: "简答题",
  coding: "代码编写题",
};

export interface CreateGenerationInput {
  subject_id: string;
  knowledge_point_ids: string[];
  question_counts: Record<string, number>;
  difficulty: Difficulty | "auto";
  bloom_levels: BloomLevel[];
}

interface EventBase {
  task_id: string;
  timestamp: string;
}

export type GenerationEvent =
  | {
      event: "stage_changed";
      data: EventBase & {
        stage: string;
        target: number;
        succeeded: number;
        failed: number;
      };
    }
  | {
      event: "first_question_ready";
      data: EventBase & {
        exercise_id: string;
        question_id: string;
        seq: number;
        source: "generated";
        succeeded: number;
        target: number;
      };
    }
  | {
      event: "question_ready";
      data: EventBase & {
        exercise_id: string;
        question_id: string;
        seq: number;
        source: "generated";
        succeeded: number;
        target: number;
      };
    }
  | {
      event: "task_finished";
      data: EventBase & {
        exercise_id: string;
        status: GenerationTaskStatus;
        target: number;
        succeeded: number;
        failed: number;
        error_code: string | null;
        error_message: string | null;
        tokens_in: number;
        tokens_out: number;
        cost_yuan: number;
      };
    };

export interface ExerciseOption {
  key: string;
  text: string;
}

export type ExerciseMode = "practice" | "exam";

export interface PracticeCheckResult {
  is_correct: boolean;
  score: number;
  submitted_answer: SubmittedAnswer;
  correct_answer: Record<string, unknown>;
  analysis: string;
  error_cause_hint: string;
  duration_ms: number | null;
  attribution: import("./attribution").AttributionResult | null;
}

export interface ExerciseItem {
  id: string;
  seq: number;
  question_id: string;
  type: string;
  stem: string;
  options: ExerciseOption[];
  difficulty: Difficulty;
  bloom_level: BloomLevel;
  knowledge_point_codes: string[];
  primary_knowledge_point_code: string;
  disclaimer: string;
  paper_source?: string | null;
  draft_answer?: SubmittedAnswer | null;
  marked_for_review?: boolean;
  draft_updated_at?: string | null;
  is_correct?: boolean | null;
  duration_ms?: number | null;
  blank_count?: number;
  check_result?: PracticeCheckResult | null;
}

export interface SubmittedAnswer {
  keys: string[];
  judge_value: boolean | null;
  blanks: string[];
  text: string | null;
}

export interface WorkbookSupplementStatus {
  task_id: string;
  status: string;
  requested: number;
  succeeded: number;
  failed: number;
  error_code: string | null;
  error_message: string | null;
}

export interface WorkbookInfo {
  target_count: number;
  shortfall: number;
  active_supplement: WorkbookSupplementStatus | null;
  last_supplement: WorkbookSupplementStatus | null;
}

export interface ExerciseDetail {
  id: string;
  subject: { id: string; code: string; name: string };
  source: string;
  status: string;
  total_count: number;
  started_at: string;
  submitted_at: string | null;
  item_count?: number;
  items: ExerciseItem[];
  workbook?: WorkbookInfo | null;
  mode?: ExerciseMode;
}

export function createGenerationTask(
  payload: CreateGenerationInput,
  idempotencyKey: string,
): Promise<GenerationTaskCreated> {
  return apiClient.request("/generation-tasks", {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: payload,
  });
}

export function getGenerationTask(taskId: string): Promise<GenerationTask> {
  return apiClient.request(`/generation-tasks/${taskId}`);
}

export function cancelGenerationTask(taskId: string): Promise<GenerationTask> {
  return apiClient.request(`/generation-tasks/${taskId}`, {
    method: "DELETE",
  });
}

export function getExercise(exerciseId: string): Promise<ExerciseDetail> {
  return apiClient.request(`/exercises/${exerciseId}`);
}
