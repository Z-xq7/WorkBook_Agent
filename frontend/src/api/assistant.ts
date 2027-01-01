import { apiClient, ApiError } from "./http";
import { consumeSse, type SseEvent } from "./sse";

export type AssistantConversationStatus = "active" | "ended";
export type AssistantModelSource = "official" | "custom";

export interface AssistantConversation {
  id: string;
  title: string;
  status: AssistantConversationStatus;
  turn_count: number;
  max_turns: number;
  tokens_in: number;
  tokens_out: number;
  cost_yuan: number;
  created_at: string;
  updated_at: string;
  ended_at: string | null;
}

export type AssistantMessageStatus = "complete" | "stopped" | "interrupted";

export interface AssistantMessage {
  id: string;
  seq: number;
  role: "user" | "assistant";
  content: string;
  status?: AssistantMessageStatus;
  model?: string | null;
  created_at: string;
  attachments?: AssistantAttachment[];
  tool_calls: AssistantToolCallRecord[];
}

export interface AssistantAttachment {
  id: string;
  filename: string;
  media_type: string;
  file_size: number;
  char_count: number;
  preview?: string;
}

export interface AssistantConversationDetail extends AssistantConversation {
  messages: AssistantMessage[];
}

export interface AssistantConversationPage {
  items: AssistantConversation[];
  total: number;
  page: number;
  size: number;
}

export interface AssistantAlternative {
  label: string;
  path: string;
}

export interface AssistantEstimate {
  duration?: string;
  model_source?: "official" | "custom" | "none" | string;
  model?: string;
  model_label?: string;
}

export interface AssistantQuestionItem {
  question_id: string;
  stem_preview: string;
  type: string;
  type_label: string;
  difficulty: string;
  difficulty_label: string;
  bloom_level: string;
  bloom_level_label: string;
  primary_knowledge_point_code: string;
  primary_knowledge_point_name: string;
  knowledge_point_codes: string[];
  subject_name: string;
}

export interface AssistantExplanationEvidence {
  document_title: string;
  page: number | null;
  snippet: string;
}

export interface AssistantMasteryItem {
  subject_code: string;
  subject_name: string;
  code: string;
  name: string;
  overall: number;
  answered_count: number;
  levels: { bloom_level: string; bloom_level_label: string; value: number }[];
}

export interface AssistantWrongItem {
  wrong_id: string;
  question_id: string;
  stem_preview: string;
  type: string;
  difficulty: string;
  error_cause: string | null;
  error_cause_label: string;
  wrong_count: number;
  last_wrong_at: string;
}

export interface AssistantTodayReview {
  due_count: number;
  items: {
    plan_id: string;
    round: number;
    due_date: string;
    wrong_id: string;
    question_id: string;
    stem_preview: string;
    type: string;
  }[];
}

export interface AssistantStatistics {
  submitted_exercise_count: number;
  answered_count: number;
  correct_rate: number;
  active_wrong_count: number;
  recent_30d_answer_count: number;
}

export interface AssistantCardData {
  type?: string;
  status?: string;
  message?: string;
  alternatives?: AssistantAlternative[];
  // question_list
  items?: AssistantQuestionItem[];
  total?: number;
  empty_message?: string;
  // explanation
  question_id?: string;
  mode?: "hint" | "explain";
  cached?: boolean;
  mode_label?: string;
  type_label?: string;
  difficulty_label?: string;
  stem_preview?: string;
  options?: { key: string; text: string }[];
  evidence?: AssistantExplanationEvidence[];
  notice?: string;
  ai_notice?: string;
  // learning_state
  sections?: string[];
  generated_at?: string;
  mastery?: AssistantMasteryItem[] | number | null;
  wrong?: AssistantWrongItem[];
  today?: AssistantTodayReview;
  statistics?: AssistantStatistics;
  report?: AssistantLearningReport;
  // learning_plan
  scope?: string;
  days?: AssistantPlanDay[];
  basis?: AssistantPlanBasis;
  // explanation 考点讲解
  // preset_paper_list
  preset_papers?: AssistantPresetPaper[];
  // wrong_list
  wrong_items?: AssistantWrongSearchItem[];
  // confirm
  title?: string;
  detail?: string[];
  estimate?: AssistantEstimate;
  // generation / workbook / variant tasks
  task_id?: string;
  exercise_id?: string;
  task_status?: string;
  item_count?: number;
  model_source?: string;
  model?: string;
  progress_url?: string;
  exercise_url?: string;
  workbook_id?: string;
  target_count?: number;
  shortfall?: number;
  formats?: string[];
  export_url?: string;
  error_cause?: string | null;
  error_cause_label?: string;
  count?: number;
}

export interface AssistantLearningReport {
  days: number;
  today_answered: number;
  streak_days: number;
  practice_days: number;
  total_answered: number;
  overall_correct_rate: number | null;
  window_answered: number;
  window_correct_rate: number | null;
  wrong_digestion: {
    active: number;
    mastered: number;
    removed: number;
    total: number;
    rate: number | null;
  };
}

export interface AssistantPlanDay {
  day: number;
  date: string;
  label: string;
  focus: string;
  tasks: string[];
  kp_code: string | null;
  mastery: number | null;
  path_label: string | null;
}

export interface AssistantPlanBasis {
  due_review_count: number;
  weak_point_count: number;
  daily_goal: number;
}

export interface AssistantPresetPaper {
  preset_paper_id: string;
  title: string;
  subject_name: string;
  target_count: number;
  difficulty_label: string;
  attempt_count: number;
  completed: boolean;
  latest_correct_rate: number | null;
}

export interface AssistantWrongSearchItem {
  wrong_id: string;
  question_id: string;
  stem_preview: string;
  type_label: string;
  error_cause_label: string;
  wrong_count: number;
  last_wrong_at: string;
}

export interface AssistantToolCallRecord {
  id: string;
  tool_call_id: string;
  seq: number;
  tool: string;
  tool_name: string;
  args: Record<string, unknown>;
  status: "awaiting_confirm" | "succeeded" | "failed" | "rejected" | "refused";
  refusal_reason: string | null;
  card: AssistantCardData | null;
  result_summary: string | null;
  error_message: string | null;
  latency_ms: number | null;
  cost_yuan: number;
  created_at: string;
  confirmed_at: string | null;
}

export interface AssistantToolCallEventData {
  tool_call_id: string;
  tool: string;
  status: "succeeded" | "failed" | "refused";
  args: Record<string, unknown>;
  card: AssistantCardData | null;
  error_message: string | null;
}

export interface AssistantConfirmCardEventData {
  tool_call_id: string;
  tool: string;
  status: "awaiting_confirm";
  title: string;
  detail: string[];
  estimate: AssistantEstimate;
  card: AssistantCardData | null;
}

export interface AssistantMessageDeltaEventData {
  conversation_id: string;
  message_id: string;
  delta: string;
}

export type AssistantStageName =
  | "understanding"
  | "querying"
  | "generating"
  | "composing";

export interface AssistantStageEventData {
  stage: AssistantStageName;
  label: string;
}

export interface AssistantDoneEventData {
  conversation_id: string;
  message_id: string;
  turn: number;
  max_turns: number;
  status: AssistantConversationStatus;
  tokens_in: number;
  tokens_out: number;
  cost_yuan: number;
  model_source: AssistantModelSource;
  model: string;
  degraded: boolean;
  fallback: boolean;
  message_status?: AssistantMessageStatus;
}

export type AssistantStreamEvent =
  | { type: "stage"; data: AssistantStageEventData }
  | { type: "tool_call"; data: AssistantToolCallEventData }
  | { type: "confirm_card"; data: AssistantConfirmCardEventData }
  | { type: "message_delta"; data: AssistantMessageDeltaEventData }
  | { type: "done"; data: AssistantDoneEventData };

const MESSAGE_STATUSES: readonly AssistantMessageStatus[] = [
  "complete",
  "stopped",
  "interrupted",
];

function parseMessageStatus(value: unknown): AssistantMessageStatus | undefined {
  return MESSAGE_STATUSES.includes(value as AssistantMessageStatus)
    ? (value as AssistantMessageStatus)
    : undefined;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function asCard(value: unknown): AssistantCardData | null {
  return isRecord(value) ? (value as AssistantCardData) : null;
}

function parsePayload(raw: SseEvent): Record<string, unknown> | null {
  let payload: unknown;
  try {
    payload = JSON.parse(raw.data);
  } catch {
    return null;
  }
  return isRecord(payload) ? payload : null;
}

/**
 * 严格校验单条 SSE 事件；未知名称或结构不符合协议的事件返回 null，由上层忽略。
 */
export function decodeAssistantEvent(raw: SseEvent): AssistantStreamEvent | null {
  const payload = parsePayload(raw);
  if (!payload) {
    return null;
  }
  if (raw.event === "tool_call") {
    if (
      typeof payload.tool_call_id !== "string" ||
      typeof payload.tool !== "string" ||
      !["succeeded", "failed", "refused"].includes(String(payload.status)) ||
      !isRecord(payload.args) ||
      !(payload.card === null || isRecord(payload.card)) ||
      !(
        payload.error_message === null ||
        payload.error_message === undefined ||
        typeof payload.error_message === "string"
      )
    ) {
      return null;
    }
    return {
      type: "tool_call",
      data: {
        tool_call_id: payload.tool_call_id,
        tool: payload.tool,
        status: payload.status as AssistantToolCallEventData["status"],
        args: payload.args,
        card: asCard(payload.card),
        error_message:
          typeof payload.error_message === "string" ? payload.error_message : null,
      },
    };
  }
  if (raw.event === "confirm_card") {
    if (
      typeof payload.tool_call_id !== "string" ||
      typeof payload.tool !== "string" ||
      payload.status !== "awaiting_confirm" ||
      typeof payload.title !== "string" ||
      !isStringArray(payload.detail) ||
      !isRecord(payload.estimate)
    ) {
      return null;
    }
    return {
      type: "confirm_card",
      data: {
        tool_call_id: payload.tool_call_id,
        tool: payload.tool,
        status: "awaiting_confirm",
        title: payload.title,
        detail: payload.detail,
        estimate: payload.estimate as AssistantEstimate,
        card: asCard(payload.card),
      },
    };
  }
  if (raw.event === "stage") {
    const stage = payload.stage;
    if (
      stage !== "understanding" &&
      stage !== "querying" &&
      stage !== "generating" &&
      stage !== "composing"
    ) {
      return null;
    }
    if (typeof payload.label !== "string" || !payload.label.trim()) {
      return null;
    }
    return {
      type: "stage",
      data: { stage, label: payload.label },
    };
  }
  if (raw.event === "message_delta") {
    if (
      typeof payload.conversation_id !== "string" ||
      typeof payload.message_id !== "string" ||
      typeof payload.delta !== "string"
    ) {
      return null;
    }
    return {
      type: "message_delta",
      data: {
        conversation_id: payload.conversation_id,
        message_id: payload.message_id,
        delta: payload.delta,
      },
    };
  }
  if (raw.event === "done") {
    const modelSource = payload.model_source;
    if (
      typeof payload.conversation_id !== "string" ||
      typeof payload.message_id !== "string" ||
      typeof payload.turn !== "number" ||
      typeof payload.max_turns !== "number" ||
      (payload.status !== "active" && payload.status !== "ended") ||
      typeof payload.tokens_in !== "number" ||
      typeof payload.tokens_out !== "number" ||
      typeof payload.cost_yuan !== "number" ||
      (modelSource !== "official" && modelSource !== "custom") ||
      typeof payload.model !== "string" ||
      typeof payload.degraded !== "boolean" ||
      typeof payload.fallback !== "boolean"
    ) {
      return null;
    }
    const messageStatus = parseMessageStatus(payload.message_status);
    return {
      type: "done",
      data: {
        conversation_id: payload.conversation_id,
        message_id: payload.message_id,
        turn: payload.turn,
        max_turns: payload.max_turns,
        status: payload.status,
        tokens_in: payload.tokens_in,
        tokens_out: payload.tokens_out,
        cost_yuan: payload.cost_yuan,
        model_source: modelSource,
        model: payload.model,
        degraded: payload.degraded,
        fallback: payload.fallback,
        ...(messageStatus ? { message_status: messageStatus } : {}),
      },
    };
  }
  return null;
}

export async function createConversation(): Promise<AssistantConversation> {
  return apiClient.request<AssistantConversation>("/assistant/conversations", {
    method: "POST",
  });
}

export async function listConversations(
  page = 1,
  size = 20,
): Promise<AssistantConversationPage> {
  const query = new URLSearchParams({ page: String(page), size: String(size) });
  return apiClient.request<AssistantConversationPage>(
    `/assistant/conversations?${query.toString()}`,
  );
}

export async function getConversation(
  conversationId: string,
): Promise<AssistantConversationDetail> {
  return apiClient.request<AssistantConversationDetail>(
    `/assistant/conversations/${encodeURIComponent(conversationId)}`,
  );
}

export async function deleteConversation(conversationId: string): Promise<void> {
  await apiClient.request<void>(
    `/assistant/conversations/${encodeURIComponent(conversationId)}`,
    { method: "DELETE" },
  );
}

export async function confirmToolCall(
  toolCallId: string,
  confirm: boolean,
): Promise<AssistantToolCallRecord> {
  return apiClient.request<AssistantToolCallRecord>(
    `/assistant/tool-calls/${encodeURIComponent(toolCallId)}/confirm`,
    { method: "POST", body: { confirm } },
  );
}

export interface StreamAssistantMessageOptions {
  signal?: AbortSignal;
  attachmentIds?: string[];
  modelSource?: AssistantModelSource;
  onEvent: (event: AssistantStreamEvent) => void;
}

/** 上传并解析助手消息附件（PDF / DOCX / Markdown / TXT，单个不超过 5 MiB）。 */
export function uploadAssistantAttachment(
  file: File,
): Promise<AssistantAttachment> {
  const form = new FormData();
  form.append("file", file);
  return apiClient.request<AssistantAttachment>("/assistant/attachments", {
    method: "POST",
    rawBody: form,
  });
}

export function deleteAssistantAttachment(attachmentId: string): Promise<void> {
  return apiClient.request<void>(
    `/assistant/attachments/${encodeURIComponent(attachmentId)}`,
    { method: "DELETE" },
  );
}

export interface RegenerateAssistantMessageOptions {
  signal?: AbortSignal;
  modelSource?: AssistantModelSource;
  onEvent: (event: AssistantStreamEvent) => void;
}

async function consumeAssistantStream(
  path: string,
  body: Record<string, unknown>,
  options: StreamAssistantMessageOptions | RegenerateAssistantMessageOptions,
): Promise<void> {
  const response = await apiClient.postEventStream(path, {
    body,
    signal: options.signal,
  });
  if (!response.body) {
    throw new ApiError(503, "ASSISTANT_STREAM_UNAVAILABLE", "消息流不可用，请稍后重试");
  }
  let completed = false;
  await consumeSse(response.body, (raw) => {
    const event = decodeAssistantEvent(raw);
    if (!event) {
      return;
    }
    if (event.type === "done") {
      completed = true;
    }
    options.onEvent(event);
  });
  if (!completed) {
    throw new ApiError(0, "ASSISTANT_STREAM_INCOMPLETE", "消息流已中断，请重试");
  }
}

/**
 * 发送消息并消费 SSE 事件流。流结束仍未收到合法 done 时视为失败。
 */
export async function streamAssistantMessage(
  conversationId: string,
  content: string,
  options: StreamAssistantMessageOptions,
): Promise<void> {
  const body: Record<string, unknown> = { content };
  if (options.attachmentIds && options.attachmentIds.length > 0) {
    body.attachment_ids = options.attachmentIds;
  }
  if (options.modelSource) {
    body.model_source = options.modelSource;
  }
  await consumeAssistantStream(
    `/assistant/conversations/${encodeURIComponent(conversationId)}/messages`,
    body,
    options,
  );
}

/**
 * 重新生成最后一条助手回复（替换原回复，不新增用户消息、不多占轮次）。
 */
export async function regenerateAssistantMessage(
  conversationId: string,
  messageId: string,
  options: RegenerateAssistantMessageOptions,
): Promise<void> {
  const body: Record<string, unknown> = {};
  if (options.modelSource) {
    body.model_source = options.modelSource;
  }
  await consumeAssistantStream(
    `/assistant/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/regenerate`,
    body,
    options,
  );
}
