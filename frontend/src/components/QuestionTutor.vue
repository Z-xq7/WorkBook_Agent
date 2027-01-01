<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { ApiError } from "@/api/http";
import AssistantMarkdown from "@/components/AssistantMarkdown.vue";
import ConceptHint from "@/components/ConceptHint.vue";
import {
  askQuestionTutor,
  getQuestionTutor,
  requestQuestionHint,
  type TutorAskResult,
  type TutorHintItem,
  type TutorHintResult,
  type TutorState,
} from "@/api/tutor";

const props = defineProps<{
  exerciseId: string;
  questionId: string;
  autoExpand?: boolean;
}>();

const emit = defineEmits<{ hintUsed: [] }>();

const expanded = ref(false);
const loading = ref(false);
const loadError = ref("");
const loadErrorCode = ref("");
const state = ref<TutorState | null>(null);
const actionError = ref("");
const actionErrorCode = ref("");
const hintLoading = ref(false);
const askLoading = ref(false);
const askDraft = ref("");
const askInputError = ref("");
const composing = ref(false);
const hintUsedNoticeFor = ref("");

const ERROR_SETTINGS_CODES = ["TUTOR_PROTECTION_LIMIT", "TUTOR_MODEL_UNAVAILABLE"];
const STALE_STATE_CODES = [
  "TUTOR_LIMIT_REACHED",
  "TUTOR_FOLLOWUP_LIMIT_REACHED",
  "TUTOR_HINT_LEVEL_EXHAUSTED",
  "TUTOR_ASK_LOCKED",
  "TUTOR_HINT_LOCKED",
];
const panelId = computed(() => `question-tutor-panel-${props.questionId}`);

// 题目出现提示（新获取或已存在记录）就通知外层“主动使用过提示”。
watch(
  () => [props.questionId, state.value?.hints.length ?? 0] as const,
  ([questionId, count]) => {
    if (count > 0 && hintUsedNoticeFor.value !== questionId) {
      hintUsedNoticeFor.value = questionId;
      emit("hintUsed");
    }
  },
  { immediate: true },
);

const isHintMode = computed(() => state.value?.mode === "hint");
const canRequestHint = computed(
  () =>
    Boolean(state.value) &&
    state.value!.mode === "hint" &&
    state.value!.can_request_hint &&
    state.value!.next_hint_level !== null,
);
const hintButtonLabel = computed(() => {
  const current = state.value;
  if (!current || current.next_hint_level === null) return "获取提示";
  return current.hints.length === 0
    ? `获取 L${current.next_hint_level} 提示`
    : `继续获取 L${current.next_hint_level} 提示`;
});
const canRequestExplain = computed(
  () =>
    Boolean(state.value) &&
    state.value!.mode === "explain" &&
    state.value!.explain === null &&
    state.value!.can_request_explain,
);
const askLocked = computed(
  () =>
    Boolean(state.value) &&
    state.value!.hints.length === 0 &&
    state.value!.explain === null,
);
const askInputDisabled = computed(
  () => !state.value || !state.value.can_ask || askLoading.value,
);
const askButtonDisabled = computed(
  () =>
    !state.value ||
    !state.value.can_ask ||
    askLoading.value ||
    askDraft.value.trim().length === 0,
);
const askUnavailableText = computed(() => {
  const current = state.value;
  if (!current || current.can_ask) return "";
  if (askLocked.value) return "先查看提示或完整讲解后再追问";
  if (current.followup_used >= current.followup_limit) {
    return `本题追问次数已用完（上限 ${current.followup_limit} 轮）`;
  }
  if (current.usage.remaining <= 0) return "本次练习提示与追问次数已用完";
  return "";
});
const showSettingsLink = computed(() =>
  ERROR_SETTINGS_CODES.includes(actionErrorCode.value),
);
const showLoadSettingsLink = computed(() =>
  ERROR_SETTINGS_CODES.includes(loadErrorCode.value),
);

function recomputeState(current: TutorState): TutorState {
  const unlocked = current.hints.reduce(
    (max, item) => Math.max(max, item.level),
    0,
  );
  const hasBase = current.hints.length > 0 || current.explain !== null;
  const followupRemaining = Math.max(
    0,
    current.followup_limit - current.followup_used,
  );
  const usageRemaining = current.usage.remaining;
  return {
    ...current,
    unlocked_level: unlocked,
    next_hint_level:
      current.mode === "hint" && unlocked < current.max_level
        ? unlocked + 1
        : null,
    can_request_hint:
      current.mode === "hint" &&
      unlocked < current.max_level &&
      usageRemaining > 0,
    can_request_explain:
      current.mode === "explain" &&
      current.explain === null &&
      usageRemaining > 0,
    can_ask: hasBase && followupRemaining > 0 && usageRemaining > 0,
  };
}

function setLoadFailure(reason: unknown): void {
  if (reason instanceof ApiError) {
    loadError.value = reason.message;
    loadErrorCode.value = reason.code;
  } else {
    loadError.value = "加载题内提示失败，请稍后重试";
    loadErrorCode.value = "";
  }
}

function setActionFailure(reason: unknown, fallback: string): void {
  if (reason instanceof ApiError) {
    actionError.value = reason.message;
    actionErrorCode.value = reason.code;
  } else {
    actionError.value = fallback;
    actionErrorCode.value = "";
  }
}

async function syncStateQuietly(): Promise<void> {
  try {
    state.value = recomputeState(
      await getQuestionTutor(props.exerciseId, props.questionId),
    );
  } catch {
    // 保留当前界面与错误提示，等待用户重试。
  }
}

async function loadState(): Promise<void> {
  loading.value = true;
  loadError.value = "";
  loadErrorCode.value = "";
  try {
    const next = await getQuestionTutor(props.exerciseId, props.questionId);
    state.value = recomputeState(next);
    actionError.value = "";
    actionErrorCode.value = "";
  } catch (reason) {
    setLoadFailure(reason);
  } finally {
    loading.value = false;
  }
}

async function toggle(): Promise<void> {
  if (expanded.value) {
    expanded.value = false;
    return;
  }
  expanded.value = true;
  if (!state.value && !loading.value) await loadState();
}

watch(
  () => props.autoExpand,
  (value) => {
    if (value && !expanded.value) void toggle();
  },
  { immediate: true },
);

function applyHintResult(result: TutorHintResult): void {
  const current = state.value;
  if (!current) return;
  let hints = current.hints;
  let explain = current.explain;
  if (result.mode === "explain") {
    explain =
      current.explain ??
      {
        content: result.content,
        evidence: result.evidence,
        created_at: new Date().toISOString(),
      };
  } else {
    const index = current.hints.findIndex(
      (item) => item.level === result.level,
    );
    const item: TutorHintItem = {
      level: result.level,
      level_name: result.level_name,
      content: result.content,
      evidence: result.evidence,
      cached: result.cached,
      created_at:
        index >= 0
          ? current.hints[index]!.created_at
          : new Date().toISOString(),
    };
    hints =
      index >= 0
        ? current.hints.map((old, position) =>
            position === index ? item : old,
          )
        : [...current.hints, item].sort((a, b) => a.level - b.level);
  }
  state.value = recomputeState({
    ...current,
    hints,
    explain,
    usage: result.usage,
    followup_used: result.followup.used,
    followup_limit: result.followup.limit,
  });
}

function applyAskResult(result: TutorAskResult, question: string): void {
  const current = state.value;
  if (!current) return;
  const entry = {
    turn: result.turn,
    mode: result.mode,
    question,
    answer: result.content,
    evidence: result.evidence,
    created_at: new Date().toISOString(),
  };
  const exists = current.followups.some((item) => item.turn === result.turn);
  const followups = exists
    ? current.followups.map((item) =>
        item.turn === result.turn ? entry : item,
      )
    : [...current.followups, entry];
  state.value = recomputeState({
    ...current,
    followups,
    usage: result.usage,
    followup_used: result.followup.used,
    followup_limit: result.followup.limit,
  });
}

async function requestHint(level?: number): Promise<void> {
  const current = state.value;
  if (!current || hintLoading.value) return;
  const targetLevel =
    current.mode === "explain" ? undefined : (level ?? current.next_hint_level ?? undefined);
  hintLoading.value = true;
  actionError.value = "";
  actionErrorCode.value = "";
  try {
    const result = await requestQuestionHint(
      props.questionId,
      props.exerciseId,
      targetLevel,
    );
    if (state.value && result.mode !== state.value.mode) {
      await syncStateQuietly();
    } else {
      applyHintResult(result);
    }
  } catch (reason) {
    setActionFailure(reason, "获取提示失败，请稍后重试");
    if (
      reason instanceof ApiError &&
      STALE_STATE_CODES.includes(reason.code)
    ) {
      await syncStateQuietly();
    }
  } finally {
    hintLoading.value = false;
  }
}

function onAskKeydown(event: KeyboardEvent): void {
  if (event.key !== "Enter" || event.shiftKey) return;
  if (event.isComposing || composing.value) return;
  event.preventDefault();
  void submitAsk();
}

async function submitAsk(): Promise<void> {
  const current = state.value;
  if (!current || askLoading.value) return;
  if (!current.can_ask) {
    setActionFailure(
      new ApiError(409, "TUTOR_ASK_LOCKED", askUnavailableText.value || "当前无法追问"),
      "当前无法追问",
    );
    return;
  }
  const content = askDraft.value.trim();
  if (!content) {
    askInputError.value = "请输入追问内容";
    return;
  }
  askInputError.value = "";
  askLoading.value = true;
  actionError.value = "";
  actionErrorCode.value = "";
  try {
    const result = await askQuestionTutor(
      props.questionId,
      props.exerciseId,
      content,
    );
    if (state.value && result.mode !== state.value.mode) {
      await syncStateQuietly();
    } else {
      applyAskResult(result, content);
    }
    askDraft.value = "";
  } catch (reason) {
    setActionFailure(reason, "发送追问失败，请稍后重试");
    if (
      reason instanceof ApiError &&
      STALE_STATE_CODES.includes(reason.code)
    ) {
      await syncStateQuietly();
    }
  } finally {
    askLoading.value = false;
  }
}
</script>

<template>
  <section class="question-tutor" aria-label="题内提示与追问">
    <button
      class="question-tutor__toggle"
      type="button"
      :aria-expanded="expanded"
      :aria-controls="panelId"
      @click="toggle"
    >
      <span class="question-tutor__kicker">本题提示</span>
      <span>题内提示与追问</span>
      <span class="question-tutor__toggle-hint">
        {{ expanded ? "收起" : "展开" }}
      </span>
    </button>

    <ConceptHint
      name="tutor"
      text="题内提示：未作答时只给方向提示；作答后可看完整讲解并继续追问。"
    />

    <div
      v-if="expanded"
      :id="panelId"
      class="question-tutor__panel"
    >
      <p v-if="loading" class="loading-line" role="status">正在加载题内提示…</p>
      <div v-else-if="loadError" class="question-tutor__load-error">
        <p class="form-notice" role="alert">{{ loadError }}</p>
        <div class="question-tutor__actions">
          <button class="secondary-action" type="button" @click="loadState">
            重试
          </button>
          <RouterLink
            v-if="showLoadSettingsLink"
            class="question-tutor__settings-link"
            to="/settings/model"
          >
            前往模型设置
          </RouterLink>
        </div>
      </div>

      <template v-else-if="state">
        <header class="question-tutor__head">
          <div class="question-tutor__meta">
            <span class="tag indigo">
              {{
                state.mode === "hint"
                  ? "渐进提示（未提交）"
                  : "完整讲解（已提交）"
              }}
            </span>
            <span class="question-tutor__usage">
              本次练习提示与追问剩余 {{ state.usage.remaining }}/{{
                state.usage.limit
              }}
              次
            </span>
          </div>
          <p class="question-tutor__notice">
            {{ state.ai_notice || "内容由 AI 生成，仅用于学习参考。" }}
          </p>
          <p v-if="state.mode === 'hint'" class="question-tutor__notice">
            未提交练习仅提供渐进提示，不展示答案与解析。
          </p>
        </header>

        <p
          v-if="actionError"
          class="form-notice question-tutor__error"
          role="alert"
        >
          <span>{{ actionError }}</span>
          <RouterLink
            v-if="showSettingsLink"
            class="question-tutor__settings-link"
            to="/settings/model"
          >
            前往模型设置
          </RouterLink>
        </p>

        <div v-if="isHintMode" class="question-tutor__hints">
          <article
            v-for="hint in state.hints"
            :key="hint.level"
            class="question-tutor__hint"
          >
            <header>
              <strong>L{{ hint.level }} {{ hint.level_name }}</strong>
              <span v-if="hint.cached" class="tag">缓存</span>
            </header>
            <div class="question-tutor__md">
              <AssistantMarkdown :content="hint.content" />
            </div>
            <details
              v-if="hint.evidence.length"
              class="question-tutor__evidence"
            >
              <summary>查看参考依据（{{ hint.evidence.length }}）</summary>
              <ul>
                <li
                  v-for="(item, index) in hint.evidence"
                  :key="index"
                >
                  <strong>{{ item.document_title }}</strong>
                  <span v-if="item.page !== null">第 {{ item.page }} 页</span>
                  <p>{{ item.snippet }}</p>
                </li>
              </ul>
            </details>
          </article>

          <p
            v-if="state.usage.remaining <= 0"
            class="helper-copy question-tutor__exhausted"
          >
            本次练习提示与追问次数已用完，无法继续获取提示或追问。
          </p>
          <p
            v-else-if="state.unlocked_level >= state.max_level"
            class="helper-copy"
          >
            该题三级提示已全部解锁。
          </p>
          <div v-else-if="canRequestHint" class="question-tutor__actions">
            <button
              class="secondary-action"
              type="button"
              :disabled="hintLoading"
              @click="requestHint()"
            >
              {{ hintLoading ? "正在生成提示…" : hintButtonLabel }}
            </button>
          </div>
        </div>

        <div v-else class="question-tutor__explain">
          <article v-if="state.explain" class="question-tutor__hint">
            <header>
              <strong>完整讲解</strong>
            </header>
            <div class="question-tutor__md">
              <AssistantMarkdown :content="state.explain.content" />
            </div>
            <details
              v-if="state.explain.evidence.length"
              class="question-tutor__evidence"
            >
              <summary>查看参考依据（{{ state.explain.evidence.length }}）</summary>
              <ul>
                <li
                  v-for="(item, index) in state.explain.evidence"
                  :key="index"
                >
                  <strong>{{ item.document_title }}</strong>
                  <span v-if="item.page !== null">第 {{ item.page }} 页</span>
                  <p>{{ item.snippet }}</p>
                </li>
              </ul>
            </details>
          </article>
          <p
            v-else-if="state.usage.remaining <= 0"
            class="helper-copy question-tutor__exhausted"
          >
            本次练习提示与追问次数已用完，无法查看完整讲解。
          </p>
          <div v-else-if="canRequestExplain" class="question-tutor__actions">
            <button
              class="secondary-action"
              type="button"
              :disabled="hintLoading"
              @click="requestHint()"
            >
              {{ hintLoading ? "正在生成完整讲解…" : "查看完整讲解" }}
            </button>
          </div>
        </div>

        <section class="question-tutor__ask" aria-label="题内追问">
          <header class="question-tutor__ask-head">
            <strong>追问</strong>
            <span>
              本题追问 {{ state.followup_used }}/{{ state.followup_limit }} 轮
            </span>
          </header>

          <ul
            v-if="state.followups.length"
            class="question-tutor__followups"
          >
            <li
              v-for="item in state.followups"
              :key="item.turn"
              class="question-tutor__followup"
            >
              <p class="question-tutor__question">问：{{ item.question }}</p>
              <div class="question-tutor__answer">
                <span class="question-tutor__answer-label">答：</span>
                <div class="question-tutor__md">
                  <AssistantMarkdown :content="item.answer" />
                </div>
              </div>
              <span class="tag">
                {{ item.mode === "explain" ? "完整讲解" : "渐进提示" }}
              </span>
              <details
                v-if="item.evidence.length"
                class="question-tutor__evidence"
              >
                <summary>查看参考依据（{{ item.evidence.length }}）</summary>
                <ul>
                  <li
                    v-for="(evidence, index) in item.evidence"
                    :key="index"
                  >
                    <strong>{{ evidence.document_title }}</strong>
                    <span v-if="evidence.page !== null">
                      第 {{ evidence.page }} 页
                    </span>
                    <p>{{ evidence.snippet }}</p>
                  </li>
                </ul>
              </details>
            </li>
          </ul>

          <p
            v-if="askUnavailableText"
            class="helper-copy question-tutor__ask-unavailable"
          >
            {{ askUnavailableText }}
          </p>

          <div class="question-tutor__ask-form">
            <input
              v-model="askDraft"
              type="text"
              maxlength="200"
              :disabled="askInputDisabled"
              placeholder="例如：再讲一遍 / 举个例子 / 这一步为什么"
              aria-label="追问内容"
              @keydown="onAskKeydown"
              @compositionstart="composing = true"
              @compositionend="composing = false"
            />
            <button
              class="secondary-action"
              type="button"
              :disabled="askButtonDisabled"
              @click="submitAsk"
            >
              {{ askLoading ? "正在思考…" : "发送追问" }}
            </button>
          </div>
          <p
            v-if="askInputError"
            class="form-notice"
            role="alert"
          >
            {{ askInputError }}
          </p>
        </section>
      </template>
    </div>
  </section>
</template>
