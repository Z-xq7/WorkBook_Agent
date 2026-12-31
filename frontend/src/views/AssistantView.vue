<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";

import {
  confirmToolCall,
  createConversation,
  deleteConversation,
  getConversation,
  listConversations,
  streamAssistantMessage,
  type AssistantConversation,
  type AssistantConversationDetail,
  type AssistantConversationStatus,
  type AssistantDoneEventData,
  type AssistantMessage,
  type AssistantStreamEvent,
  type AssistantToolCallRecord,
} from "@/api/assistant";
import { ApiError } from "@/api/http";
import AssistantMarkdown from "@/components/AssistantMarkdown.vue";
import AssistantToolCard from "@/components/AssistantToolCard.vue";

interface PendingStream {
  userContent: string;
  assistantContent: string;
  cards: AssistantToolCallRecord[];
  done: AssistantDoneEventData | null;
}

interface QuickPrompt {
  label: string;
  text: string;
}

const quickPrompts: QuickPrompt[] = [
  { label: "查一下我的学情", text: "查一下我的学情" },
  { label: "制定一周学习计划", text: "帮我制定一周学习计划" },
  { label: "帮我找一下循环的题", text: "帮我找一下循环的题" },
  { label: "生成 8 道关于 for 循环的练习题", text: "生成 8 道关于 for 循环的练习题" },
];

const conversations = ref<AssistantConversation[]>([]);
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

const confirmingId = ref("");
const confirmingAction = ref<"" | "confirm" | "cancel">("");
const confirmError = ref("");

const messages = computed<AssistantMessage[]>(() => detail.value?.messages ?? []);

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
    createError.value = errorMessage(reason, "新建会话失败，请稍后重试");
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
    tool_calls: [],
  };
  const assistantMessage: AssistantMessage = {
    id: stream.done?.message_id ?? `local-assistant-${now}`,
    seq: nextSeq + 2,
    role: "assistant",
    content: assistantText,
    created_at: now,
    tool_calls: stream.cards.map((item, index) => ({ ...item, seq: index + 1 })),
  };
  detail.value = {
    ...base,
    turn_count: stream.done?.turn ?? base.turn_count + 1,
    status: (stream.done?.status ?? base.status) as AssistantConversationStatus,
    messages: [...base.messages, userMessage, assistantMessage],
  };
}

async function sendContent(raw: string): Promise<void> {
  const content = raw.trim();
  if (!content || sending.value) return;
  if (content.length > 1000) {
    sendError.value = "消息不能超过 1000 字";
    return;
  }
  if (detail.value?.status === "ended") return;
  sending.value = true;
  sendError.value = "";
  confirmError.value = "";
  const stream: PendingStream = {
    userContent: content,
    assistantContent: "",
    cards: [],
    done: null,
  };
  pending.value = stream;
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
        draft.value = "";
      } else if (stream.done) {
        fallbackLocalTurn(conversationId, content, stream);
        pending.value = null;
        draft.value = "";
        sendError.value = "消息已发送，但会话刷新失败，可重新选择会话查看。";
      } else {
        draft.value = "";
      }
      await refreshListQuietly();
    }
  } catch (reason) {
    sendError.value = errorMessage(reason, "消息发送失败，请稍后重试");
  } finally {
    sending.value = false;
    pending.value = null;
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

onMounted(() => {
  void loadConversations(true);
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
        <div class="assistant-sidebar__head">
          <h2>历史会话</h2>
          <button
            class="primary-action assistant-new-btn"
            type="button"
            :disabled="creating || sending"
            @click="createNewConversation"
          >
            {{ creating ? "正在新建…" : "新建会话" }}
          </button>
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
        <ul v-else class="assistant-conv-list">
          <li
            v-for="item in conversations"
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
                第 {{ item.turn_count }} / {{ item.max_turns }} 轮 · {{ formatTime(item.updated_at) }}
              </span>
            </button>
            <div class="assistant-conv-side">
              <span class="tag" :class="item.status === 'ended' ? '' : 'green'">
                {{ item.status === "ended" ? "已结束" : "进行中" }}
              </span>
              <template v-if="deleteConfirmId === item.id">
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
              </template>
              <button
                v-else
                class="text-button assistant-conv-delete"
                type="button"
                :disabled="sending"
                @click="askDelete(item.id)"
              >
                删除
              </button>
            </div>
          </li>
        </ul>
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

        <div class="assistant-messages" role="log" aria-label="会话消息">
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
                class="primary-action"
                type="button"
                :disabled="creating"
                @click="createNewConversation"
              >
                {{ creating ? "正在新建…" : "新建会话" }}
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
                <div class="assistant-bubble assistant-bubble--user">{{ message.content }}</div>
              </div>
              <div v-else class="assistant-msg assistant-msg--assistant">
                <span class="assistant-response__mark" aria-hidden="true">AI</span>
                <div class="assistant-turn-content">
                  <div class="assistant-bubble assistant-bubble--assistant">
                    <AssistantMarkdown :content="message.content" />
                  </div>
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
                </div>
              </div>
            </template>

            <template v-if="pending">
              <div class="assistant-msg assistant-msg--user">
                <div class="assistant-bubble assistant-bubble--user">
                  {{ pending.userContent }}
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
                  <div v-else class="assistant-thinking" role="status">正在思考…</div>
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

        <div class="assistant-composer">
          <p v-if="sendError" class="form-notice" role="alert">{{ sendError }}</p>
          <p v-if="confirmError" class="form-notice" role="alert">{{ confirmError }}</p>
          <p v-if="isEnded" class="assistant-ended-note" role="status">
            本轮会话已达上限，请新建会话继续。
          </p>
          <label class="visually-hidden" for="assistant-input">输入学习问题</label>
          <div class="assistant-composer__box">
            <textarea
              id="assistant-input"
              ref="textareaRef"
              v-model="draft"
              class="assistant-input"
              maxlength="1000"
              rows="1"
              :disabled="sending || isEnded"
              placeholder="输入学习问题，例如：找一下循环的题"
              @keydown.enter.exact="handleEnter"
            ></textarea>
            <div class="assistant-composer__foot">
              <span
                class="assistant-counter"
                :class="{ 'assistant-counter--near-limit': draft.length >= 850 }"
              >
                {{ draft.length }} / 1000
              </span>
              <button
                class="primary-action assistant-send"
                type="button"
                :aria-label="sending ? '正在思考' : '发送消息'"
                :disabled="sending || isEnded || !draft.trim()"
                @click="sendCurrent"
              >
                <svg
                  v-if="!sending"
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
                <span class="visually-hidden">{{ sending ? "正在思考…" : "发送" }}</span>
              </button>
            </div>
          </div>
        </div>
      </section>
    </div>
  </section>
</template>
