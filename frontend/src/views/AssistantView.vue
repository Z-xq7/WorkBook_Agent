<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";

import {
  confirmToolCall,
  createConversation,
  deleteAssistantAttachment,
  deleteConversation,
  getConversation,
  listConversations,
  regenerateAssistantMessage,
  streamAssistantMessage,
  uploadAssistantAttachment,
  type AssistantAttachment,
  type AssistantConversation,
  type AssistantConversationDetail,
  type AssistantConversationStatus,
  type AssistantDoneEventData,
  type AssistantMessage,
  type AssistantStreamEvent,
  type AssistantToolCallRecord,
} from "@/api/assistant";
import { ApiError } from "@/api/http";
import {
  getModelSettings,
  type ModelAssignmentView,
  type ModelSource,
} from "@/api/modelSettings";
import AssistantMarkdown from "@/components/AssistantMarkdown.vue";
import AssistantToolCard from "@/components/AssistantToolCard.vue";
import { useOptionalPetStore } from "@/stores/pagePet";
import { formatBeijingReplyTime } from "@/utils/beijingTime";
import { copyText } from "@/utils/clipboard";

interface PendingStream {
  mode: "send" | "regenerate";
  regenerateMessageId?: string;
  userContent: string;
  userAttachments: AssistantAttachment[];
  assistantContent: string;
  cards: AssistantToolCallRecord[];
  done: AssistantDoneEventData | null;
  stageLabel: string;
}

interface QuickPrompt {
  label: string;
  text: string;
}

const petStore = useOptionalPetStore();

const quickPrompts: QuickPrompt[] = [
  { label: "查一下我的学情", text: "查一下我的学情" },
  { label: "制定一周学习计划", text: "帮我制定一周学习计划" },
  { label: "帮我找一下循环的题", text: "帮我找一下循环的题" },
  { label: "生成 8 道关于 for 循环的练习题", text: "生成 8 道关于 for 循环的练习题" },
];

const conversations = ref<AssistantConversation[]>([]);
const conversationQuery = ref("");
const listLoading = ref(true);
const listError = ref("");
const creating = ref(false);
const createError = ref("");
const deleteConfirmId = ref("");
const deletingId = ref("");
const actionError = ref("");

const currentId = ref("");
const detail = ref<AssistantConversationDetail | null>(null);
const detailLoading = ref(false);
const detailError = ref("");
const historyOpen = ref(false);

const draft = ref("");
const sending = ref(false);
const sendError = ref("");
const pending = ref<PendingStream | null>(null);
const textareaRef = ref<HTMLTextAreaElement | null>(null);
const copiedId = ref("");
let copyTimer: number | undefined;
let abortController: AbortController | null = null;

const attachments = ref<AssistantAttachment[]>([]);
const uploadingCount = ref(0);
const attachmentError = ref("");
const fileInputRef = ref<HTMLInputElement | null>(null);

const OFFICIAL_MODEL_FALLBACK = "deepseek-flash";
const modelSetting = ref<ModelAssignmentView | null>(null);
const officialModel = ref(OFFICIAL_MODEL_FALLBACK);
const selectedModelSource = ref<ModelSource>("official");
const modelMenuOpen = ref(false);

const confirmingId = ref("");
const confirmingAction = ref<"" | "confirm" | "cancel">("");
const confirmError = ref("");

const MAX_ATTACHMENT_COUNT = 3;
const MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024;
const ATTACHMENT_EXTENSIONS = [".pdf", ".docx", ".md", ".markdown", ".txt"];
const MODEL_STORAGE_KEY = "workbook.assistant.model-source";

const customModelReady = computed(
  () => modelSetting.value?.effective === "custom",
);

const modelOptions = computed<
  Array<{ value: ModelSource; label: string; hint: string }>
>(() => {
  const setting = modelSetting.value;
  const officialLabel = officialModel.value || OFFICIAL_MODEL_FALLBACK;
  const options: Array<{ value: ModelSource; label: string; hint: string }> = [
    { value: "official", label: officialLabel, hint: "平台默认" },
  ];
  if (customModelReady.value && setting) {
    options.push({
      value: "custom",
      label: setting.effective_model,
      hint: "自定义模型",
    });
  }
  return options;
});

const selectedModelLabel = computed(() => {
  if (!modelSetting.value) return "模型设置";
  return (
    modelOptions.value.find((option) => option.value === selectedModelSource.value)
      ?.label ?? OFFICIAL_MODEL_FALLBACK
  );
});

const modelSourceForRequest = computed<ModelSource | undefined>(() => {
  if (!modelSetting.value) return undefined;
  if (selectedModelSource.value === "custom" && !customModelReady.value) {
    return "official";
  }
  return selectedModelSource.value;
});

const CONVERSATION_SEARCH_THRESHOLD = 8;
const showConversationSearch = computed(
  () => conversations.value.length > CONVERSATION_SEARCH_THRESHOLD,
);
const visibleConversations = computed(() => {
  const keyword = conversationQuery.value.trim().toLowerCase();
  if (!keyword) return conversations.value;
  return conversations.value.filter((item) =>
    item.title.toLowerCase().includes(keyword),
  );
});

const messages = computed<AssistantMessage[]>(() => detail.value?.messages ?? []);

const messagesRef = ref<HTMLElement | null>(null);
const pinnedToBottom = ref(true);
const showJumpLatest = ref(false);
const jumpHasNew = ref(false);
const SCROLL_FOLLOW_THRESHOLD = 48;

function nearBottom(element: HTMLElement): boolean {
  return element.scrollHeight - element.scrollTop - element.clientHeight <= SCROLL_FOLLOW_THRESHOLD;
}

function onMessagesScroll(): void {
  const element = messagesRef.value;
  if (!element) return;
  pinnedToBottom.value = nearBottom(element);
  // 只要离开底部超过阈值就提供“回到最新”，不依赖是否有新消息；新消息另用角标提示。
  showJumpLatest.value = !pinnedToBottom.value;
  if (pinnedToBottom.value) jumpHasNew.value = false;
}

async function scrollToLatest(smooth = true): Promise<void> {
  await nextTick();
  const element = messagesRef.value;
  if (!element) return;
  if (typeof element.scrollTo === "function") {
    element.scrollTo({ top: element.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  } else {
    element.scrollTop = element.scrollHeight;
  }
  pinnedToBottom.value = true;
  showJumpLatest.value = false;
  jumpHasNew.value = false;
}

// 发送消息与流式回复时：用户位于底部则自动跟随；正在翻看历史时不强制跳转，只显示“回到最新”。
watch(
  () => [detail.value?.messages.length ?? 0, pending.value?.assistantContent.length ?? 0] as const,
  () => {
    if (pinnedToBottom.value) {
      void scrollToLatest(false);
    } else {
      showJumpLatest.value = true;
      jumpHasNew.value = true;
    }
  },
);

// 切换会话时回到该会话最新消息。
watch(
  () => detail.value?.id ?? "",
  (id) => {
    if (!id) return;
    pinnedToBottom.value = true;
    showJumpLatest.value = false;
    jumpHasNew.value = false;
    void scrollToLatest(false);
  },
);

function visibleToolCalls(
  records: AssistantToolCallRecord[],
): AssistantToolCallRecord[] {
  const seen = new Set<string>();
  return [...records]
    .reverse()
    .filter((record) => {
      if (record.status === "awaiting_confirm") return true;
      const signature =
        record.status === "failed" || record.status === "refused"
          ? `${record.tool}:${record.status}:${record.error_message ?? record.refusal_reason ?? ""}`
          : `${record.tool}:${record.status}:${JSON.stringify(record.card ?? record.args)}`;
      if (seen.has(signature)) return false;
      seen.add(signature);
      return true;
    })
    .reverse();
}

const renderedMessages = computed(() => {
  const rendered: Array<{
    message: AssistantMessage;
    records: AssistantToolCallRecord[];
  }> = [];
  for (const message of messages.value) {
    const records = visibleToolCalls(message.tool_calls);
    const previous = rendered[rendered.length - 1];
    const failedOnly =
      message.role === "assistant" &&
      records.length > 0 &&
      records.every(
        (record) =>
          record.status === "failed" || record.status === "refused",
      );
    const previousFailedOnly =
      previous?.message.role === "assistant" &&
      previous.records.length > 0 &&
      previous.records.every(
        (record) =>
          record.status === "failed" || record.status === "refused",
      );
    if (
      previous &&
      failedOnly &&
      previousFailedOnly &&
      previous.message.content === message.content
    ) {
      previous.message = message;
      previous.records = visibleToolCalls([...previous.records, ...records]);
      continue;
    }
    rendered.push({ message, records });
  }
  return rendered;
});
const activeConversation = computed<AssistantConversation | null>(() => {
  if (detail.value) return detail.value;
  return conversations.value.find((item) => item.id === currentId.value) ?? null;
});
const isEnded = computed(() => activeConversation.value?.status === "ended");
const turnLabel = computed(() =>
  activeConversation.value
    ? `第 ${activeConversation.value.turn_count} / ${activeConversation.value.max_turns} 轮`
    : "",
);
const statusLabel = computed(() => (isEnded.value ? "已结束" : "进行中"));
const remainingTurns = computed(() => {
  const conversation = activeConversation.value;
  if (!conversation || conversation.status === "ended") return null;
  return Math.max(0, conversation.max_turns - conversation.turn_count);
});
const nearTurnLimit = computed(
  () =>
    remainingTurns.value !== null &&
    remainingTurns.value > 0 &&
    remainingTurns.value <= 3,
);
const showWelcome = computed(
  () =>
    !listLoading.value &&
    !detailLoading.value &&
    !detailError.value &&
    !pending.value &&
    messages.value.length === 0,
);

function errorMessage(reason: unknown, fallback: string): string {
  return reason instanceof ApiError && reason.message ? reason.message : fallback;
}

function formatTime(value: string): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value.slice(0, 16).replace("T", " ");
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${date.getMonth() + 1}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function resetChatState(): void {
  pending.value = null;
  sendError.value = "";
  confirmError.value = "";
  confirmingId.value = "";
  confirmingAction.value = "";
}

function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 KB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function readStoredModelSource(): ModelSource | null {
  try {
    const value = window.localStorage.getItem(MODEL_STORAGE_KEY);
    return value === "official" || value === "custom" ? value : null;
  } catch {
    return null;
  }
}

async function loadModelSetting(): Promise<void> {
  try {
    const response = await getModelSettings();
    const setting = response.assignments.assistant;
    officialModel.value = response.defaults.assistant || OFFICIAL_MODEL_FALLBACK;
    modelSetting.value = setting;
    const customAvailable = setting.effective === "custom";
    const stored = readStoredModelSource();
    if (stored === "custom" && customAvailable) {
      selectedModelSource.value = "custom";
    } else if (stored === "official") {
      selectedModelSource.value = "official";
    } else {
      selectedModelSource.value = customAvailable ? "custom" : "official";
    }
  } catch {
    modelSetting.value = null;
    officialModel.value = OFFICIAL_MODEL_FALLBACK;
    selectedModelSource.value = "official";
  }
}

function selectModelSource(source: ModelSource): void {
  if (source === "custom" && !customModelReady.value) {
    modelMenuOpen.value = false;
    return;
  }
  selectedModelSource.value = source;
  modelMenuOpen.value = false;
  try {
    window.localStorage.setItem(MODEL_STORAGE_KEY, source);
  } catch {
    // 本地存储不可用时仅本次会话内生效。
  }
}

function pickAttachment(): void {
  if (sending.value || creating.value || isEnded.value) return;
  fileInputRef.value?.click();
}

async function onFilesSelected(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const files = Array.from(input.files ?? []);
  input.value = "";
  if (files.length === 0) return;
  attachmentError.value = "";
  const remaining =
    MAX_ATTACHMENT_COUNT - attachments.value.length - uploadingCount.value;
  if (remaining <= 0) {
    attachmentError.value = "每条消息最多添加 3 个附件";
    return;
  }
  if (files.length > remaining) {
    attachmentError.value = `每条消息最多添加 3 个附件，已保留前 ${remaining} 个`;
  }
  for (const file of files.slice(0, remaining)) {
    const lower = file.name.toLowerCase();
    if (!ATTACHMENT_EXTENSIONS.some((extension) => lower.endsWith(extension))) {
      attachmentError.value = `${file.name} 格式不支持，仅支持 PDF、DOCX、Markdown 与 TXT`;
      continue;
    }
    if (file.size === 0) {
      attachmentError.value = `${file.name} 是空文件`;
      continue;
    }
    if (file.size > MAX_ATTACHMENT_BYTES) {
      attachmentError.value = `${file.name} 超过 5 MiB，无法上传`;
      continue;
    }
    uploadingCount.value += 1;
    try {
      const uploaded = await uploadAssistantAttachment(file);
      if (attachments.value.length < MAX_ATTACHMENT_COUNT) {
        attachments.value = [...attachments.value, uploaded];
      }
    } catch (reason) {
      attachmentError.value = errorMessage(
        reason,
        `${file.name} 上传失败，请稍后重试`,
      );
    } finally {
      uploadingCount.value -= 1;
    }
  }
}

async function removeAttachment(attachmentId: string): Promise<void> {
  attachments.value = attachments.value.filter((item) => item.id !== attachmentId);
  attachmentError.value = "";
  try {
    await deleteAssistantAttachment(attachmentId);
  } catch {
    // 清理未使用附件失败不影响输入框后续操作。
  }
}

function replyTimeLabel(iso: string): string {
  return formatBeijingReplyTime(iso);
}

function clearComposer(): void {
  draft.value = "";
  attachments.value = [];
  attachmentError.value = "";
}

async function loadConversations(initial = false): Promise<void> {
  listLoading.value = true;
  listError.value = "";
  try {
    const page = await listConversations(1, 20);
    conversations.value = page.items;
    if (initial) {
      if (page.items.length > 0) {
        await selectConversation(page.items[0]!.id);
      } else {
        currentId.value = "";
        detail.value = null;
        resetChatState();
      }
    }
  } catch (reason) {
    listError.value = errorMessage(reason, "会话列表加载失败");
  } finally {
    listLoading.value = false;
  }
}

async function refreshListQuietly(): Promise<void> {
  try {
    const page = await listConversations(1, 20);
    conversations.value = page.items;
  } catch {
    // 会话列表刷新失败不影响已完成的当前会话展示。
  }
}

async function selectConversation(conversationId: string): Promise<void> {
  if (sending.value) return;
  if (
    conversationId === currentId.value &&
    detail.value?.id === conversationId &&
    !detailError.value
  ) {
    historyOpen.value = false;
    return;
  }
  historyOpen.value = false;
  currentId.value = conversationId;
  resetChatState();
  deleteConfirmId.value = "";
  actionError.value = "";
  detailLoading.value = true;
  detailError.value = "";
  try {
    const full = await getConversation(conversationId);
    if (currentId.value === conversationId) {
      detail.value = full;
    }
  } catch (reason) {
    if (currentId.value === conversationId) {
      detail.value = null;
      detailError.value = errorMessage(reason, "会话加载失败");
    }
  } finally {
    detailLoading.value = false;
  }
}

async function createNewConversation(): Promise<void> {
  if (creating.value || sending.value) return;
  creating.value = true;
  createError.value = "";
  actionError.value = "";
  try {
    const created = await createConversation();
    conversations.value = [created, ...conversations.value.filter((item) => item.id !== created.id)];
    currentId.value = created.id;
    detail.value = { ...created, messages: [] };
    detailError.value = "";
    resetChatState();
    deleteConfirmId.value = "";
    historyOpen.value = false;
  } catch (reason) {
    createError.value = errorMessage(reason, "新建任务失败，请稍后重试");
  } finally {
    creating.value = false;
  }
}

function askDelete(conversationId: string): void {
  if (deletingId.value || sending.value) return;
  actionError.value = "";
  deleteConfirmId.value = conversationId;
}

async function confirmDelete(conversationId: string): Promise<void> {
  if (deletingId.value || sending.value) return;
  deletingId.value = conversationId;
  actionError.value = "";
  const index = conversations.value.findIndex((item) => item.id === conversationId);
  try {
    await deleteConversation(conversationId);
    conversations.value = conversations.value.filter((item) => item.id !== conversationId);
    deleteConfirmId.value = "";
    if (currentId.value === conversationId) {
      const next = conversations.value[Math.min(Math.max(index, 0), conversations.value.length - 1)];
      if (next) {
        currentId.value = "";
        detail.value = null;
        await selectConversation(next.id);
      } else {
        currentId.value = "";
        detail.value = null;
        detailError.value = "";
        resetChatState();
      }
    }
  } catch (reason) {
    actionError.value = errorMessage(reason, "删除会话失败，请稍后重试");
  } finally {
    deletingId.value = "";
  }
}

function liveRecordFromTool(data: Extract<AssistantStreamEvent, { type: "tool_call" }>["data"]): AssistantToolCallRecord {
  const card =
    data.card ??
    (data.status === "failed"
      ? {
          type: "result",
          status: "failed",
          message: data.error_message || "操作执行失败，请稍后重试。",
          alternatives: [],
        }
      : null);
  return {
    id: data.tool_call_id,
    tool_call_id: data.tool_call_id,
    seq: 0,
    tool: data.tool,
    tool_name: data.tool,
    args: data.args,
    status: data.status,
    refusal_reason: null,
    card,
    result_summary: null,
    error_message: data.error_message,
    latency_ms: null,
    cost_yuan: 0,
    created_at: new Date().toISOString(),
    confirmed_at: null,
  };
}

function liveRecordFromConfirm(
  data: Extract<AssistantStreamEvent, { type: "confirm_card" }>["data"],
): AssistantToolCallRecord {
  return {
    id: data.tool_call_id,
    tool_call_id: data.tool_call_id,
    seq: 0,
    tool: data.tool,
    tool_name: data.tool,
    args: {},
    status: "awaiting_confirm",
    refusal_reason: null,
    card: {
      ...(data.card ?? {}),
      type: "confirm",
      status: "awaiting_confirm",
      title: data.title,
      detail: data.detail,
      estimate: data.estimate,
    },
    result_summary: null,
    error_message: null,
    latency_ms: null,
    cost_yuan: 0,
    created_at: new Date().toISOString(),
    confirmed_at: null,
  };
}

function applyDone(done: AssistantDoneEventData): void {
  conversations.value = conversations.value.map((item) =>
    item.id === done.conversation_id
      ? {
          ...item,
          turn_count: done.turn,
          max_turns: done.max_turns,
          status: done.status,
          tokens_in: done.tokens_in,
          tokens_out: done.tokens_out,
          cost_yuan: done.cost_yuan,
        }
      : item,
  );
  if (detail.value && detail.value.id === done.conversation_id) {
    detail.value = {
      ...detail.value,
      turn_count: done.turn,
      max_turns: done.max_turns,
      status: done.status,
      tokens_in: done.tokens_in,
      tokens_out: done.tokens_out,
      cost_yuan: done.cost_yuan,
    };
  }
}

function handleStreamEvent(event: AssistantStreamEvent): void {
  const stream = pending.value;
  if (!stream) return;
  if (event.type === "stage") {
    stream.stageLabel = event.data.label;
    return;
  }
  if (event.type === "tool_call") {
    stream.cards.push(liveRecordFromTool(event.data));
    return;
  }
  if (event.type === "confirm_card") {
    stream.cards.push(liveRecordFromConfirm(event.data));
    return;
  }
  if (event.type === "message_delta") {
    stream.assistantContent += event.data.delta;
    return;
  }
  stream.done = event.data;
  applyDone(event.data);
}

function fallbackLocalTurn(
  conversationId: string,
  content: string,
  stream: PendingStream,
  assistantStatus: "complete" | "stopped" | "interrupted" = "complete",
): void {
  const base = detail.value;
  if (!base || base.id !== conversationId) return;
  const nextSeq = base.messages.reduce((max, item) => Math.max(max, item.seq), 0);
  const now = new Date().toISOString();
  const assistantText = stream.assistantContent;
  const userMessage: AssistantMessage = {
    id: `local-user-${now}`,
    seq: nextSeq + 1,
    role: "user",
    content,
    created_at: now,
    model: null,
    attachments: stream.userAttachments,
    tool_calls: [],
  };
  const assistantMessage: AssistantMessage = {
    id: stream.done?.message_id ?? `local-assistant-${now}`,
    seq: nextSeq + 2,
    role: "assistant",
    content: assistantText,
    status: assistantStatus,
    created_at: now,
    model: stream.done?.model ?? null,
    tool_calls: stream.cards.map((item, index) => ({ ...item, seq: index + 1 })),
  };
  detail.value = {
    ...base,
    turn_count: stream.done?.turn ?? base.turn_count + 1,
    status: (stream.done?.status ?? base.status) as AssistantConversationStatus,
    messages: [...base.messages, userMessage, assistantMessage],
  };
}

function isLastAssistant(messageId: string): boolean {
  const assistants = messages.value.filter((item) => item.role === "assistant");
  return (
    assistants.length > 0 && assistants[assistants.length - 1]!.id === messageId
  );
}

async function copyMessage(message: AssistantMessage): Promise<void> {
  if (!message.content.trim()) return;
  const ok = await copyText(message.content);
  if (!ok) return;
  copiedId.value = message.id;
  window.clearTimeout(copyTimer);
  copyTimer = window.setTimeout(() => {
    copiedId.value = "";
  }, 1500);
}

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

async function reloadConversation(conversationId: string): Promise<AssistantConversationDetail | null> {
  try {
    const full = await getConversation(conversationId);
    if (currentId.value === conversationId) {
      detail.value = full;
    }
    return full;
  } catch {
    return null;
  }
}

async function persistAfterAbort(
  conversationId: string,
  content: string,
  stream: PendingStream,
): Promise<void> {
  // 服务端把已生成部分落库为 stopped，短暂重试等待落库完成。
  for (let attempt = 0; attempt < 3; attempt += 1) {
    if (attempt > 0) await wait(140 * attempt);
    const full = await reloadConversation(conversationId);
    if (full) {
      pending.value = null;
      clearComposer();
      await refreshListQuietly();
      return;
    }
  }
  if (stream.assistantContent) {
    fallbackLocalTurn(conversationId, content, stream, "stopped");
  } else {
    sendError.value = "已停止生成";
  }
  pending.value = null;
  clearComposer();
}

async function sendContent(raw: string): Promise<void> {
  const content = raw.trim();
  if (!content || sending.value || uploadingCount.value > 0) return;
  if (content.length > 1000) {
    sendError.value = "消息不能超过 1000 字";
    return;
  }
  if (detail.value?.status === "ended") return;
  sending.value = true;
  sendError.value = "";
  confirmError.value = "";
  attachmentError.value = "";
  modelMenuOpen.value = false;
  const sendingAttachments = [...attachments.value];
  // 发送即清空输入框，避免等待期间残留已发送的问题；首包前失败时恢复。
  draft.value = "";
  const stream: PendingStream = {
    mode: "send",
    userContent: content,
    userAttachments: sendingAttachments,
    assistantContent: "",
    cards: [],
    done: null,
    stageLabel: "",
  };
  pending.value = stream;
  const controller = new AbortController();
  abortController = controller;
  let conversationId = currentId.value;
  try {
    if (!conversationId) {
      const created = await createConversation();
      conversationId = created.id;
      conversations.value = [created, ...conversations.value.filter((item) => item.id !== created.id)];
      currentId.value = created.id;
      detail.value = { ...created, messages: [] };
    }
    await streamAssistantMessage(conversationId, content, {
      attachmentIds: sendingAttachments.map((item) => item.id),
      modelSource: modelSourceForRequest.value,
      signal: controller.signal,
      onEvent: handleStreamEvent,
    });
    if (currentId.value === conversationId) {
      let full: AssistantConversationDetail | null = null;
      try {
        full = await getConversation(conversationId);
      } catch {
        full = null;
      }
      if (full) {
        detail.value = full;
        pending.value = null;
        clearComposer();
      } else if (stream.done) {
        fallbackLocalTurn(conversationId, content, stream);
        pending.value = null;
        clearComposer();
        sendError.value = "消息已发送，但会话刷新失败，可重新选择会话查看。";
      } else {
        clearComposer();
      }
      await refreshListQuietly();
    }
  } catch (reason) {
    if (controller.signal.aborted) {
      await persistAfterAbort(conversationId, content, stream);
    } else if (stream.assistantContent) {
      // 已收到部分文本后模型中段失败：保留已生成内容并同步服务端落库结果。
      const full = await reloadConversation(conversationId);
      if (full) {
        pending.value = null;
        clearComposer();
        await refreshListQuietly();
      } else {
        fallbackLocalTurn(conversationId, content, stream, "interrupted");
        pending.value = null;
        clearComposer();
        sendError.value = errorMessage(reason, "回答中断，已保留已生成内容");
      }
    } else {
      if (!draft.value) draft.value = content;
      sendError.value = errorMessage(reason, "消息发送失败，请稍后重试");
    }
  } finally {
    sending.value = false;
    pending.value = null;
    abortController = null;
  }
}

function stopGeneration(): void {
  if (!sending.value || !abortController) return;
  abortController.abort();
}

async function regenerateMessage(message: AssistantMessage): Promise<void> {
  if (sending.value || isEnded.value) return;
  const conversationId = currentId.value;
  if (!conversationId || !detail.value || detail.value.id !== conversationId) return;
  if (!isLastAssistant(message.id)) return;
  const backupMessages = detail.value.messages;
  sending.value = true;
  sendError.value = "";
  confirmError.value = "";
  const stream: PendingStream = {
    mode: "regenerate",
    regenerateMessageId: message.id,
    userContent: "",
    userAttachments: [],
    assistantContent: "",
    cards: [],
    done: null,
    stageLabel: "",
  };
  pending.value = stream;
  // 原地替换：先隐藏旧回复，新回复以流式气泡出现在原位置末尾。
  detail.value = {
    ...detail.value,
    messages: backupMessages.filter((item) => item.id !== message.id),
  };
  const controller = new AbortController();
  abortController = controller;
  try {
    await regenerateAssistantMessage(conversationId, message.id, {
      modelSource: modelSourceForRequest.value,
      signal: controller.signal,
      onEvent: handleStreamEvent,
    });
    const full = await reloadConversation(conversationId);
    if (full) {
      pending.value = null;
    } else if (stream.assistantContent && detail.value) {
      const replacement: AssistantMessage = {
        ...message,
        content: stream.assistantContent,
        status: stream.done?.message_status ?? "complete",
        model: stream.done?.model ?? message.model ?? null,
        tool_calls: stream.cards.map((item, index) => ({ ...item, seq: index + 1 })),
      };
      detail.value = {
        ...detail.value,
        messages: [...detail.value.messages, replacement],
      };
      pending.value = null;
    }
    await refreshListQuietly();
  } catch (reason) {
    const full = await reloadConversation(conversationId);
    if (!full && detail.value && detail.value.id === conversationId) {
      detail.value = { ...detail.value, messages: backupMessages };
    }
    if (!controller.signal.aborted) {
      sendError.value = errorMessage(reason, "重新生成失败，请稍后重试");
    }
    pending.value = null;
  } finally {
    sending.value = false;
    abortController = null;
  }
}

async function sendCurrent(): Promise<void> {
  await sendContent(draft.value);
}

function handleEnter(event: KeyboardEvent): void {
  if (event.isComposing) return;
  event.preventDefault();
  void sendCurrent();
}

function applySuggestion(text: string): void {
  if (sending.value || isEnded.value) return;
  draft.value = text;
  void nextTick(() => textareaRef.value?.focus());
}

function handleExplain(questionId: string): void {
  if (sending.value || isEnded.value) return;
  const text = `请讲解题目：${questionId}`;
  draft.value = text;
  void sendContent(text);
}

function applyUpdatedToolCall(updated: AssistantToolCallRecord): void {
  if (!detail.value) return;
  detail.value = {
    ...detail.value,
    messages: detail.value.messages.map((message) => ({
      ...message,
      tool_calls: message.tool_calls.map((record) =>
        record.tool_call_id === updated.tool_call_id
          ? { ...record, ...updated }
          : record,
      ),
    })),
  };
}

async function resolveToolCall(toolCallId: string, confirm: boolean): Promise<void> {
  if (confirmingId.value || sending.value) return;
  confirmingId.value = toolCallId;
  confirmingAction.value = confirm ? "confirm" : "cancel";
  confirmError.value = "";
  try {
    const updated = await confirmToolCall(toolCallId, confirm);
    applyUpdatedToolCall(updated);
  } catch (reason) {
    confirmError.value = errorMessage(reason, "操作未能完成，请稍后重试");
  } finally {
    confirmingId.value = "";
    confirmingAction.value = "";
  }
}

function handleConfirm(toolCallId: string): void {
  void resolveToolCall(toolCallId, true);
}

function handleCancel(toolCallId: string): void {
  void resolveToolCall(toolCallId, false);
}

/** “问页页”入口：新建会话并自动发送携带页面上下文的提问。 */
async function consumePendingPetAsk(): Promise<void> {
  const prompt = petStore?.consumeAssistantAsk();
  if (!prompt) return;
  if (sending.value || creating.value) return;
  await createNewConversation();
  if (!currentId.value) return;
  await sendContent(prompt);
}

onMounted(() => {
  void loadModelSetting();
  void loadConversations(true).then(() => {
    void consumePendingPetAsk();
  });
});
</script>

<template>
  <section class="workspace-view assistant-view" aria-labelledby="assistant-title">
    <div class="assistant-layout">
      <aside
        class="assistant-sidebar"
        :class="{ 'assistant-sidebar--open': historyOpen }"
        aria-label="历史会话"
      >
        <h1 id="assistant-title" class="assistant-title">学习助手</h1>
        <button
          class="secondary-action assistant-new-btn"
          type="button"
          :disabled="creating || sending"
          @click="createNewConversation"
        >
          <svg
            class="assistant-new-btn__icon"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.9"
            stroke-linecap="round"
            aria-hidden="true"
          >
            <path d="M12 5v14M5 12h14" />
          </svg>
          <span>{{ creating ? "正在新建…" : "新建任务" }}</span>
        </button>
        <div class="assistant-sidebar__head">
          <h2>历史会话</h2>
        </div>
        <p v-if="createError" class="form-notice" role="alert">{{ createError }}</p>
        <p v-if="actionError" class="form-notice" role="alert">{{ actionError }}</p>
        <p v-if="listLoading" class="assistant-muted" role="status">正在加载会话…</p>
        <div v-else-if="listError" class="assistant-sidebar__error">
          <p class="form-notice" role="alert">{{ listError }}</p>
          <button class="secondary-action" type="button" @click="loadConversations(true)">
            重新加载
          </button>
        </div>
        <p v-else-if="!conversations.length" class="assistant-sidebar__empty">
          还没有会话
        </p>
        <template v-else>
          <label v-if="showConversationSearch" class="assistant-conv-search">
            <span class="visually-hidden">搜索历史会话</span>
            <input
              v-model.trim="conversationQuery"
              type="search"
              aria-label="搜索历史会话"
              placeholder="搜索历史会话"
              autocomplete="off"
            />
          </label>
          <p
            v-if="visibleConversations.length === 0"
            class="assistant-sidebar__empty"
          >
            没有匹配的会话
          </p>
          <ul v-else class="assistant-conv-list">
            <li
              v-for="item in visibleConversations"
              :key="item.id"
              class="assistant-conv-item"
              :class="{ 'assistant-conv-item--active': item.id === currentId }"
            >
              <button
                class="assistant-conv-open"
                type="button"
                :disabled="sending"
                @click="selectConversation(item.id)"
              >
                <span class="assistant-conv-title">{{ item.title }}</span>
                <span class="assistant-conv-meta">
                  <i
                    class="assistant-conv-dot"
                    :class="{ 'assistant-conv-dot--ended': item.status === 'ended' }"
                    aria-hidden="true"
                  ></i>
                  {{ formatTime(item.updated_at) }}
                  <span class="visually-hidden">
                    {{ item.status === "ended" ? "已结束" : "进行中" }}
                  </span>
                </span>
              </button>
              <div
                v-if="deleteConfirmId === item.id"
                class="assistant-conv-side assistant-conv-side--confirm"
              >
                <button
                  class="text-button"
                  type="button"
                  :disabled="deletingId === item.id || sending"
                  @click="confirmDelete(item.id)"
                >
                  {{ deletingId === item.id ? "正在删除…" : "确认删除" }}
                </button>
                <button
                  class="text-button"
                  type="button"
                  :disabled="deletingId === item.id"
                  @click="deleteConfirmId = ''"
                >
                  取消
                </button>
              </div>
              <div v-else class="assistant-conv-side">
                <button
                  class="text-button assistant-conv-delete"
                  type="button"
                  :disabled="sending"
                  aria-label="删除会话"
                  title="删除会话"
                  @click="askDelete(item.id)"
                >
                  删除
                </button>
              </div>
            </li>
          </ul>
        </template>
      </aside>

      <section class="assistant-chat" aria-label="对话区域">
        <header class="assistant-chat__head">
          <div class="assistant-chat__title-wrap">
            <button
              class="secondary-action assistant-history-toggle"
              type="button"
              :aria-expanded="historyOpen"
              @click="historyOpen = !historyOpen"
            >
              {{ historyOpen ? "收起历史" : "历史会话" }}
            </button>
            <span
              class="assistant-mobile-title"
              role="heading"
              aria-level="1"
            >
              学习助手
            </span>
            <h2>{{ activeConversation?.title ?? "新会话" }}</h2>
            <template v-if="activeConversation">
              <span class="tag" :class="isEnded ? '' : 'green'">{{ statusLabel }}</span>
              <span class="assistant-turn">{{ turnLabel }}</span>
            </template>
          </div>
        </header>

        <div
          ref="messagesRef"
          class="assistant-messages"
          role="log"
          aria-label="会话消息"
          @scroll.passive="onMessagesScroll"
        >
          <p v-if="detailLoading" class="assistant-muted" role="status">正在加载会话…</p>
          <div v-else-if="detailError" class="assistant-detail-error">
            <p class="form-notice" role="alert">{{ detailError }}</p>
            <button class="secondary-action" type="button" @click="selectConversation(currentId)">
              重新加载
            </button>
          </div>
          <template v-else>
            <div v-if="showWelcome" class="assistant-welcome">
              <span class="assistant-welcome__avatar" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
                  <rect x="4" y="6" width="16" height="12" rx="4" />
                  <path d="M12 3v3M9 11.5h.01M15 11.5h.01M9.5 15h5" />
                </svg>
              </span>
              <h3>可以这样问</h3>
              <div class="assistant-suggestions">
                <button
                  v-for="item in quickPrompts"
                  :key="item.label"
                  class="assistant-suggestion"
                  type="button"
                  :disabled="sending"
                  @click="applySuggestion(item.text)"
                >
                  {{ item.label }}
                </button>
              </div>
              <button
                v-if="!currentId"
                class="secondary-action"
                type="button"
                :disabled="creating"
                @click="createNewConversation"
              >
                {{ creating ? "正在新建…" : "新建任务" }}
              </button>
            </div>

            <template
              v-for="{ message, records } in renderedMessages"
              :key="message.id"
            >
              <div
                v-if="message.role === 'user'"
                class="assistant-msg assistant-msg--user"
              >
                <div class="assistant-bubble assistant-bubble--user">
                  <div
                    v-if="message.attachments && message.attachments.length"
                    class="assistant-bubble__attachments"
                  >
                    <span
                      v-for="file in message.attachments"
                      :key="file.id"
                      class="assistant-bubble__file"
                      :title="file.filename"
                    >
                      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
                        <path d="M14 3v5h5" />
                      </svg>
                      <span>{{ file.filename }}</span>
                    </span>
                  </div>
                  <span v-if="message.content" class="assistant-bubble__text">{{ message.content }}</span>
                </div>
              </div>
              <div v-else class="assistant-msg assistant-msg--assistant">
                <span class="assistant-response__mark" aria-hidden="true">AI</span>
                <div class="assistant-turn-content">
                  <div class="assistant-bubble assistant-bubble--assistant">
                    <AssistantMarkdown :content="message.content" />
                  </div>
                  <p
                    v-if="message.status === 'stopped'"
                    class="assistant-msg-note assistant-msg-note--stopped"
                    role="status"
                  >
                    已停止生成，内容已保留
                  </p>
                  <p
                    v-else-if="message.status === 'interrupted'"
                    class="assistant-msg-note assistant-msg-note--interrupted"
                    role="status"
                  >
                    回答中断，以上为已生成内容
                  </p>
                  <div v-if="records.length" class="assistant-cards">
                    <AssistantToolCard
                      v-for="record in records"
                      :key="record.id"
                      :record="record"
                      :busy="confirmingId !== '' || sending"
                      :active-action="confirmingId === record.tool_call_id ? confirmingAction : ''"
                      :disabled="sending"
                      @confirm="handleConfirm"
                      @cancel="handleCancel"
                      @explain="handleExplain"
                    />
                  </div>
                  <div
                    v-if="message.content.trim()"
                    class="assistant-msg-actions"
                  >
                    <div class="assistant-msg-actions__buttons">
                      <button
                        class="assistant-msg-action"
                        :class="{ 'assistant-msg-action--copied': copiedId === message.id }"
                        type="button"
                        :aria-label="copiedId === message.id ? '已复制回答' : '复制回答'"
                        :title="copiedId === message.id ? '已复制' : '复制回答'"
                        @click="copyMessage(message)"
                      >
                        <svg
                          v-if="copiedId === message.id"
                          aria-hidden="true"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          stroke-width="1.9"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                        >
                          <path d="m5 12.5 4.5 4.5L19 7.5" />
                        </svg>
                        <svg
                          v-else
                          aria-hidden="true"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          stroke-width="1.7"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                        >
                          <rect x="9" y="9" width="10.5" height="11.5" rx="2" />
                          <path d="M6.5 15H5.5A1.5 1.5 0 0 1 4 13.5v-8A1.5 1.5 0 0 1 5.5 4h8A1.5 1.5 0 0 1 15 5.5v1" />
                        </svg>
                        <span class="visually-hidden">{{ copiedId === message.id ? "已复制" : "复制" }}</span>
                      </button>
                      <button
                        v-if="isLastAssistant(message.id)"
                        class="assistant-msg-action"
                        type="button"
                        :disabled="sending || isEnded"
                        aria-label="重新生成回答"
                        title="重新生成回答"
                        @click="regenerateMessage(message)"
                      >
                        <svg
                          aria-hidden="true"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          stroke-width="1.7"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                        >
                          <path d="M19.5 12a7.5 7.5 0 0 1-13.2 4.9" />
                          <path d="M4.5 12a7.5 7.5 0 0 1 13.2-4.9" />
                          <path d="M17.7 3.6v3.8h-3.8" />
                          <path d="M6.3 20.4v-3.8h3.8" />
                        </svg>
                        <span class="visually-hidden">重新生成</span>
                      </button>
                      <span
                        v-if="message.model || message.created_at"
                        class="assistant-msg-meta"
                      >
                        <span v-if="message.model" class="assistant-msg-meta__model">{{ message.model }}</span>
                        <span v-if="message.created_at" class="assistant-msg-meta__time">{{ replyTimeLabel(message.created_at) }}</span>
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </template>

            <template v-if="pending">
              <div v-if="pending.userContent" class="assistant-msg assistant-msg--user">
                <div class="assistant-bubble assistant-bubble--user">
                  <div
                    v-if="pending.userAttachments.length"
                    class="assistant-bubble__attachments"
                  >
                    <span
                      v-for="file in pending.userAttachments"
                      :key="file.id"
                      class="assistant-bubble__file"
                      :title="file.filename"
                    >
                      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
                        <path d="M14 3v5h5" />
                      </svg>
                      <span>{{ file.filename }}</span>
                    </span>
                  </div>
                  <span class="assistant-bubble__text">{{ pending.userContent }}</span>
                </div>
              </div>
              <div class="assistant-msg assistant-msg--assistant">
                <span class="assistant-response__mark" aria-hidden="true">AI</span>
                <div class="assistant-turn-content">
                  <div
                    v-if="pending.assistantContent"
                    class="assistant-bubble assistant-bubble--assistant"
                  >
                    <AssistantMarkdown :content="pending.assistantContent" />
                  </div>
                  <div v-else class="assistant-thinking" role="status">
                    {{ pending.stageLabel || "正在思考…" }}
                  </div>
                  <div v-if="pending.cards.length" class="assistant-cards">
                    <AssistantToolCard
                      v-for="record in pending.cards"
                      :key="record.id"
                      :record="record"
                      :busy="true"
                      :disabled="true"
                    />
                  </div>
                </div>
              </div>
            </template>
          </template>
        </div>

        <button
          v-if="showJumpLatest"
          class="assistant-jump-latest"
          type="button"
          @click="scrollToLatest(true)"
        >
          回到最新 ↓
          <span
            v-if="jumpHasNew"
            class="assistant-jump-latest__badge"
          >新消息</span>
        </button>
        <div class="assistant-composer">
          <p v-if="sendError" class="form-notice" role="alert">{{ sendError }}</p>
          <p v-if="confirmError" class="form-notice" role="alert">{{ confirmError }}</p>
          <p v-if="attachmentError" class="form-notice" role="alert">
            {{ attachmentError }}
          </p>
          <p v-if="nearTurnLimit" class="assistant-turn-limit" role="status">
            接近本轮会话上限（还可提问 {{ remainingTurns }} 轮），需要更多内容可新建任务。
          </p>
          <p v-if="isEnded" class="assistant-ended-note" role="status">
            本轮会话已达 {{ activeConversation?.max_turns }} 轮上限，请新建任务继续。
          </p>
          <label class="visually-hidden" for="assistant-input">输入学习问题</label>
          <div class="assistant-composer__box">
            <ul
              v-if="attachments.length"
              class="assistant-attachments"
              aria-label="已添加的附件"
            >
              <li
                v-for="file in attachments"
                :key="file.id"
                class="assistant-attachment"
              >
                <svg
                  class="assistant-attachment__icon"
                  aria-hidden="true"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.7"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
                  <path d="M14 3v5h5" />
                </svg>
                <span class="assistant-attachment__name" :title="file.filename">
                  {{ file.filename }}
                </span>
                <span class="assistant-attachment__meta">
                  {{ formatFileSize(file.file_size) }}
                </span>
                <button
                  class="assistant-attachment__remove"
                  type="button"
                  :aria-label="`移除附件 ${file.filename}`"
                  title="移除附件"
                  :disabled="sending"
                  @click="removeAttachment(file.id)"
                >
                  <svg
                    aria-hidden="true"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.9"
                    stroke-linecap="round"
                  >
                    <path d="m7 7 10 10M17 7 7 17" />
                  </svg>
                </button>
              </li>
            </ul>
            <textarea
              id="assistant-input"
              ref="textareaRef"
              v-model="draft"
              class="assistant-input"
              maxlength="1000"
              rows="1"
              :disabled="sending || isEnded"
              placeholder="输入学习问题，或添加资料文件…"
              @keydown.enter.exact="handleEnter"
            ></textarea>
            <div class="assistant-composer__foot">
              <div class="assistant-composer__tools">
                <input
                  ref="fileInputRef"
                  class="visually-hidden"
                  type="file"
                  accept=".pdf,.docx,.md,.markdown,.txt"
                  multiple
                  tabindex="-1"
                  aria-hidden="true"
                  @change="onFilesSelected"
                />
                <button
                  class="assistant-attach-btn"
                  type="button"
                  aria-label="添加文件"
                  title="添加文件（PDF、DOCX、Markdown、TXT，单个不超过 5 MiB）"
                  :disabled="
                    sending ||
                    isEnded ||
                    uploadingCount > 0 ||
                    attachments.length >= MAX_ATTACHMENT_COUNT
                  "
                  @click="pickAttachment"
                >
                  <svg
                    aria-hidden="true"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.8"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  >
                    <path
                      d="m20 11.5-7.8 7.8a5 5 0 0 1-7.1-7.1l8.5-8.5a3.2 3.2 0 0 1 4.5 4.5l-8.5 8.5a1.4 1.4 0 0 1-2-2l7.4-7.4"
                    />
                  </svg>
                </button>
                <span
                  v-if="uploadingCount > 0"
                  class="assistant-upload-status"
                  role="status"
                >
                  正在解析附件…
                </span>
                <span
                  v-else
                  class="assistant-counter"
                  :class="{ 'assistant-counter--near-limit': draft.length >= 850 }"
                >
                  {{ draft.length }} / 1000
                </span>
              </div>
              <div class="assistant-composer__tools assistant-composer__tools--end">
                <div
                  class="assistant-model-picker"
                  @keydown.esc="modelMenuOpen = false"
                >
                  <button
                    class="assistant-model-btn"
                    type="button"
                    aria-haspopup="menu"
                    :aria-expanded="modelMenuOpen"
                    :title="`当前模型：${selectedModelLabel}`"
                    @click="modelMenuOpen = !modelMenuOpen"
                  >
                    <span class="assistant-model-btn__dot" aria-hidden="true"></span>
                    <span class="assistant-model-btn__label">{{ selectedModelLabel }}</span>
                    <svg
                      class="assistant-model-btn__chevron"
                      aria-hidden="true"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="2"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                    >
                      <path d="m6 9 6 6 6-6" />
                    </svg>
                  </button>
                  <template v-if="modelMenuOpen">
                    <div
                      class="assistant-model-backdrop"
                      aria-hidden="true"
                      @click="modelMenuOpen = false"
                    ></div>
                    <div class="assistant-model-menu" role="menu" aria-label="选择模型">
                      <button
                        v-for="option in modelOptions"
                        :key="option.value"
                        class="assistant-model-option"
                        :class="{
                          'assistant-model-option--active':
                            option.value === selectedModelSource,
                        }"
                        type="button"
                        role="menuitemradio"
                        :aria-checked="option.value === selectedModelSource"
                        @click="selectModelSource(option.value)"
                      >
                        <span class="assistant-model-option__body">
                          <strong>{{ option.label }}</strong>
                          <small>{{ option.hint }}</small>
                        </span>
                        <svg
                          v-if="option.value === selectedModelSource"
                          class="assistant-model-option__check"
                          aria-hidden="true"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          stroke-width="2"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                        >
                          <path d="m5 12.5 4.5 4.5L19 7" />
                        </svg>
                      </button>
                      <div class="assistant-model-menu__foot">
                        <RouterLink
                          class="quiet-link"
                          to="/settings/model"
                          @click="modelMenuOpen = false"
                        >
                          {{ customModelReady ? "管理模型设置" : "配置自定义模型" }} ›
                        </RouterLink>
                      </div>
                    </div>
                  </template>
                </div>
                <button
                  v-if="sending"
                  class="assistant-stop"
                  type="button"
                  aria-label="停止生成"
                  title="停止生成"
                  @click="stopGeneration"
                >
                  <svg
                    viewBox="0 0 24 24"
                    width="15"
                    height="15"
                    fill="currentColor"
                    aria-hidden="true"
                  >
                    <rect x="6" y="6" width="12" height="12" rx="2.4" />
                  </svg>
                </button>
                <button
                  v-else
                  class="primary-action assistant-send"
                  type="button"
                  aria-label="发送消息"
                  :disabled="isEnded || uploadingCount > 0 || !draft.trim()"
                  @click="sendCurrent"
                >
                  <svg
                    viewBox="0 0 24 24"
                    width="18"
                    height="18"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="1.8"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                    aria-hidden="true"
                  >
                    <path d="m5 12 14-7-5 14-2.5-5.5L5 12Z" />
                    <path d="m11.5 13.5 7.5-8.5" />
                  </svg>
                  <span class="visually-hidden">发送</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  </section>
</template>
