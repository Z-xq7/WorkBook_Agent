<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import { QUESTION_TYPE_LABELS } from "@/api/generation";
import { PRESET_SOURCE_LABELS } from "@/api/presetPapers";
import AttributionPanel from "@/components/attribution/AttributionPanel.vue";
import CodeEditor from "@/components/CodeEditor.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import QuestionFeedback from "@/components/QuestionFeedback.vue";
import QuestionStem from "@/components/QuestionStem.vue";
import ConceptHint from "@/components/ConceptHint.vue";
import QuestionTutor from "@/components/QuestionTutor.vue";
import { useExerciseStore } from "@/stores/exercise";
import { useOptionalPetStore } from "@/stores/pagePet";
import { useWorkspaceLayoutStore } from "@/stores/workspaceLayout";
import {
  formatCorrect,
  formatSubmitted,
  isAnswerFilled,
} from "@/utils/answerFormat";
import {
  PET_ASK_EXERCISE_LABEL,
  buildExerciseAskPrompt,
  type PetAskContext,
} from "@/utils/petAsk";
import { exerciseSourceLabel } from "@/utils/displayLabels";
import {
  REFERENCE_GRADE_HINT_CODING,
  REFERENCE_GRADE_HINT_TEXT,
} from "@/utils/referenceGradeCopy";

const route = useRoute();
const router = useRouter();
const store = useExerciseStore();
const layout = useWorkspaceLayoutStore();
const pet = useOptionalPetStore();
const focusMode = computed(() => layout.focusMode);
const auxTab = ref<"card" | "tutor" | "feedback">("card");
const current = computed(() => store.currentItem);
const sourceLabel = computed(() => {
  const source = current.value?.paper_source;
  if (source === "preset" || source === "personal_weak") {
    return PRESET_SOURCE_LABELS[source];
  }
  return "";
});
const answer = computed(() => current.value ? store.answers[current.value.id] ?? { keys: [], judge_value: null, blanks: [""], text: null } : { keys: [], judge_value: null, blanks: [""], text: null });
const workbookInfo = computed(() => store.detail?.workbook ?? null);
const showWorkbookGap = computed(
  () =>
    store.detail?.source === "workbook" &&
    store.detail?.status === "ongoing" &&
    workbookInfo.value !== null &&
    (shortfall.value > 0 ||
      activeSupplement.value !== null ||
      supplementNoticeText.value !== "" ||
      store.supplementError !== "" ||
      store.supplementPollFailed),
);
const activeSupplement = computed(
  () => workbookInfo.value?.active_supplement ?? null,
);
const shortfall = computed(() => workbookInfo.value?.shortfall ?? 0);
const mode = computed(() => store.detail?.mode ?? "practice");
const checkedResult = computed(() => current.value?.check_result ?? null);
const correctOptionKeys = computed<string[]>(() => {
  const raw = checkedResult.value?.correct_answer.correct_keys;
  return Array.isArray(raw)
    ? raw.filter((key): key is string => typeof key === "string")
    : [];
});
const correctJudgeValue = computed<boolean | null>(() => {
  const raw = checkedResult.value?.correct_answer.judge_value;
  return typeof raw === "boolean" ? raw : null;
});
function optionState(selected: boolean, correct: boolean): Record<string, boolean> {
  if (!checkedResult.value) {
    return { selected };
  }
  // 判分后不再保留“选中”蓝色，只区分正确与误选。
  return {
    "exercise-option--correct": correct,
    "exercise-option--wrong": selected && !correct,
  };
}
function optionStateIcon(selected: boolean, correct: boolean): string {
  if (!checkedResult.value) return "";
  if (correct) return "exercise-option__state--correct";
  return selected ? "exercise-option__state--wrong" : "";
}
function optionIconPath(selected: boolean, correct: boolean): string {
  if (checkedResult.value && selected && !correct) {
    return "M7 7l10 10M17 7 7 17";
  }
  return "m6 12 4 4 8-9";
}
function answerNumberTitle(index: number): string {
  const item = store.items[index];
  if (!item) return "";
  const states = [`第 ${item.seq} 题`];
  if (index === store.currentIndex) states.push("当前题");
  const answerValue = store.answers[item.id];
  if (
    answerValue?.keys?.length ||
    answerValue?.judge_value !== null ||
    answerValue?.blanks?.some(Boolean) ||
    answerValue?.text?.trim()
  ) {
    states.push("已作答");
  }
  if (store.marks[item.id]) states.push("已标记疑难");
  return states.join("，");
}
const isSubjective = computed(() => {
  const type = current.value?.type;
  return type === "short_answer" || type === "coding";
});
const checkedCount = computed(
  () => store.items.filter((item) => Boolean(item.check_result)).length,
);
const showCheckButton = computed(
  () =>
    mode.value === "practice" &&
    Boolean(current.value) &&
    !isSubjective.value &&
    !checkedResult.value,
);
const modeDisabled = computed(
  () =>
    store.modeSaving ||
    store.saving ||
    store.checking ||
    store.detail?.status !== "ongoing",
);
const checkDisabled = computed(
  () =>
    !isAnswerFilled(answer.value) ||
    store.checking ||
    store.saving ||
    Boolean(activeSupplement.value),
);
const targetCount = computed(
  () => workbookInfo.value?.target_count ?? store.detail?.total_count ?? 0,
);
const itemCount = computed(
  () => store.detail?.item_count ?? store.items.length,
);
const elapsedSeconds = ref(0);
const timer = ref<ReturnType<typeof setInterval> | null>(null);
const progressPercent = computed(() => {
  const total = store.items.length;
  if (total <= 0) return 0;
  const currentSeq = current.value?.seq ?? store.answeredCount;
  return Math.min(100, Math.round((currentSeq / total) * 100));
});
const paperKindLabel = computed(() => {
  const source = store.detail?.source;
  if (!source || source === "generation") return "智能生成练习";
  return exerciseSourceLabel(source);
});
const elapsedLabel = computed(() => {
  const minutes = Math.floor(elapsedSeconds.value / 60);
  const seconds = elapsedSeconds.value % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
});
const markedCount = computed(
  () => store.items.filter((item) => store.marks[item.id]).length,
);
const exerciseTitle = computed(() => {
  const detail = store.detail;
  if (!detail) return "练习作答";
  return `${detail.subject.name} · ${paperKindLabel.value}`;
});
const dialog = ref<"submit" | "abandon" | null>(null);
const hintedItemIds = new Set<string>();

function markHintUsed(): void {
  const item = current.value;
  if (item) hintedItemIds.add(item.id);
}

const askContext = computed<PetAskContext | null>(() => {
  const item = current.value;
  if (!item) return null;
  const answer = store.answers[item.id];
  return {
    label: PET_ASK_EXERCISE_LABEL,
    prompt: buildExerciseAskPrompt({
      typeLabel: QUESTION_TYPE_LABELS[item.type] ?? item.type,
      stem: item.stem,
      options: item.options ?? [],
      myAnswer: answer && isAnswerFilled(answer) ? formatSubmitted(answer) : "",
      verdict: item.check_result
        ? item.check_result.is_correct
          ? "correct"
          : "wrong"
        : null,
    }),
  };
});

watch(
  askContext,
  (context) => {
    pet?.setAskContext(context);
  },
  { immediate: true },
);
const unansweredSeqs = computed(() =>
  store.items
    .filter((item) => !isAnswerFilled(store.answers[item.id]))
    .map((item) => item.seq),
);
const unansweredSummary = computed(
  () => `第 ${unansweredSeqs.value.join("、")} 题尚未作答，提交后未作答题目按答错计分。`,
);
const supplementNoticeText = computed(() => {
  if (store.supplementNotice) return store.supplementNotice;
  const last = workbookInfo.value?.last_supplement;
  if (!last || activeSupplement.value) return "";
  if (last.status === "cancelled") return "上次补题已取消，已生成的题目保留。";
  if (last.status === "partially_succeeded") {
    const detail = last.error_message ? `（${last.error_message}）` : "";
    return `上次补题完成：成功 ${last.succeeded} 题，失败 ${last.failed} 题。${detail}`;
  }
  if (last.status === "failed") {
    return `上次补题失败：${last.error_message || "未生成可用题目"}`;
  }
  return "";
});

function enterFocus(): void {
  layout.enterFocus();
}

function exitFocus(): void {
  layout.exitFocus();
}

function toggleOption(key: string): void {
  if (!current.value || checkedResult.value) return;
  const value = answer.value;
  if (current.value.type === "multiple_choice") {
    const keys = value.keys.includes(key) ? value.keys.filter((item) => item !== key) : [...value.keys, key].sort();
    store.setAnswer({ ...value, keys });
  } else {
    store.setAnswer({ ...value, keys: [key] });
  }
}

function setJudge(value: boolean): void {
  if (checkedResult.value) return;
  store.setAnswer({ ...answer.value, judge_value: value });
}

function setBlank(index: number, value: string): void {
  if (!current.value || checkedResult.value) return;
  const blanks = Array.from(
    { length: current.value.blank_count ?? 1 },
    (_, position) => answer.value.blanks[position] ?? "",
  );
  blanks[index] = value;
  store.setAnswer({ ...answer.value, blanks });
}

function setText(value: string): void {
  if (!current.value || checkedResult.value) return;
  store.setAnswer({ ...answer.value, text: value });
}

function submit(): void {
  if (activeSupplement.value) return;
  if (unansweredSeqs.value.length > 0) {
    dialog.value = "submit";
    return;
  }
  void confirmSubmit();
}

async function confirmSubmit(): Promise<void> {
  const result = await store.submit();
  dialog.value = null;
  if (result) {
    // 交卷后考试状态结束：先解除安静，再让页页按真实对错与掌握度变化给出反应。
    const hintedSolved = result.items.some(
      (entry) => entry.is_correct && hintedItemIds.has(entry.item_id),
    );
    pet?.setExamQuiet(false);
    pet?.notifyExerciseSubmitted(result, { hintedSolved });
    await router.replace(`/exercises/${result.exercise_id}/result`);
  }
}

/** 单题判定：判定成功后把真实对错交给桌宠（连对计数由桌宠事件总线维护）。 */
async function checkCurrent(): Promise<void> {
  const item = current.value;
  if (!item || item.check_result) return;
  const hinted = hintedItemIds.has(item.id);
  await store.checkCurrent();
  const result = store.items.find((entry) => entry.id === item.id)?.check_result;
  if (result) pet?.notifyAnswer(Boolean(result.is_correct), { hinted });
}

function abandon(): void {
  if (activeSupplement.value) return;
  dialog.value = "abandon";
}

async function confirmAbandon(): Promise<void> {
  const abandoned = await store.abandon();
  dialog.value = null;
  if (abandoned) await router.replace("/history");
}

function cancelDialog(): void {
  dialog.value = null;
}

function confirmDialog(): void {
  if (dialog.value === "submit") {
    void confirmSubmit();
  } else if (dialog.value === "abandon") {
    void confirmAbandon();
  }
}

watch(
  () => mode.value === "exam" && store.detail?.status === "ongoing",
  (examOngoing) => {
    pet?.setExamQuiet(examOngoing);
  },
  { immediate: true },
);

function syncElapsed(): void {
  const total = store.items.reduce(
    (sum, item) => sum + store.elapsedFor(item.id),
    0,
  );
  elapsedSeconds.value = Math.max(0, Math.floor(total / 1000));
}

function startTimer(): void {
  if (timer.value) clearInterval(timer.value);
  syncElapsed();
  timer.value = setInterval(syncElapsed, 1000);
}

onMounted(async () => {
  const id = String(route.params.id);
  await store.load(id);
  if (store.detail?.status === "submitted") {
    void router.replace(`/exercises/${id}/result`);
    return;
  }
  if (store.detail?.status === "ongoing") startTimer();
});
onBeforeUnmount(() => {
  if (timer.value) clearInterval(timer.value);
  pet?.setExamQuiet(false);
  pet?.setAskContext(null);
  layout.reset();
  store.stopSupplementPolling();
  void store.flushPending();
});
</script>

<template>
  <section
    class="exercise-workspace"
    :class="{ 'exercise-workspace--focus': focusMode }"
    aria-labelledby="exercise-title"
  >
    <header v-if="focusMode && store.detail" class="exercise-focus-bar">
      <RouterLink class="exercise-focus-back" to="/history">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m14 6-6 6 6 6" /></svg>
        <span>返回练习记录</span>
      </RouterLink>
      <div class="exercise-focus-title-wrap">
        <strong id="exercise-title" class="exercise-focus-title" :title="exerciseTitle">{{ exerciseTitle }}</strong>
        <span class="exercise-focus-sub">{{ paperKindLabel }}</span>
      </div>
      <div class="exercise-focus-progress">
        <span>第 {{ current?.seq ?? 0 }} 题 / 共 {{ store.items.length }} 题</span>
        <i aria-hidden="true"><b :style="{ width: `${progressPercent}%` }"></b></i>
      </div>
      <div class="exercise-focus-tools">
        <div class="exercise-mode-switch" role="group" aria-label="作答模式">
          <button type="button" :aria-pressed="mode === 'practice'" :disabled="modeDisabled" @click="store.setMode('practice')">练习模式</button>
          <button type="button" :aria-pressed="mode === 'exam'" :disabled="modeDisabled" @click="store.setMode('exam')">考试模式</button>
        </div>
        <ConceptHint
          name="practice-mode"
          text="练习模式：每题作答后可立即提交并查看判定与解析；考试模式整卷提交后再统一判分。"
        />
        <span v-if="mode === 'exam'" class="exercise-focus-timer">
          <svg aria-hidden="true" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></svg>
          用时 {{ elapsedLabel }}
        </span>
        <button class="secondary-action exercise-focus-exit" type="button" @click="exitFocus">
          退出专注
        </button>
      </div>
    </header>

    <div v-if="!focusMode" class="workspace-title-row">
      <div>
        <p class="section-label">练习作答</p>
        <h1 id="exercise-title">练习作答</h1>
      </div>
      <div class="exercise-title-actions">
        <span class="save-state" role="status">{{ store.saveState === "saving" ? "正在保存…" : store.saveState === "saved" ? "草稿已保存" : store.saveState === "error" ? "保存失败" : "" }}</span>
        <button
          class="secondary-action exercise-focus-enter"
          type="button"
          :disabled="!store.detail || store.detail.status !== 'ongoing'"
          @click="enterFocus"
        >
          进入专注
        </button>
      </div>
    </div>
    <p v-if="store.error" class="form-notice" role="alert">{{ store.error }}</p>
    <p v-if="!store.detail" class="loading-line">正在加载练习…</p>
    <template v-else>
      <div v-if="!focusMode" class="exercise-progress-strip">
        <div class="exercise-progress-strip__meta">
          <span>{{ paperKindLabel }}</span>
        </div>
        <div class="exercise-progress-strip__progress">
          <span>第 {{ current?.seq ?? 0 }} 题 / 共 {{ store.items.length }} 题</span>
          <div class="exercise-progress-strip__bar" aria-hidden="true">
            <i :style="{ width: `${progressPercent}%` }"></i>
          </div>
        </div>
        <div
          v-if="mode === 'exam'"
          class="exercise-progress-strip__timer"
        >
          <svg aria-hidden="true" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></svg>
          <span>用时 {{ elapsedLabel }}</span>
        </div>
        <div
          class="exercise-mode-switch"
          role="group"
          aria-label="作答模式"
        >
          <button
            type="button"
            :aria-pressed="mode === 'practice'"
            :disabled="modeDisabled"
            @click="store.setMode('practice')"
          >
            练习模式
          </button>
          <button
            type="button"
            :aria-pressed="mode === 'exam'"
            :disabled="modeDisabled"
            @click="store.setMode('exam')"
          >
            考试模式
          </button>
        </div>
      </div>

      <section
        v-if="showWorkbookGap"
        class="kb-card workbook-gap-banner"
        aria-labelledby="workbook-gap-title"
      >
        <header class="workspace-section-heading">
          <div>
            <p class="section-label">练习册题量</p>
            <h2 id="workbook-gap-title">题量缺口与补题</h2>
          </div>
        </header>

        <p v-if="shortfall > 0" class="workbook-gap-banner__summary">
          当前练习册目标 {{ targetCount }} 题，已有 {{ itemCount }} 题，还差
          {{ shortfall }} 题。补题将调用模型生成并追加到本卷末尾，生成题仅本人可作答。
        </p>
        <p v-else class="workbook-gap-banner__summary">
          当前练习册目标 {{ targetCount }} 题，已有 {{ itemCount }} 题，题量已补齐。
        </p>

        <div v-if="activeSupplement" class="workbook-gap-banner__active">
          <p role="status" class="workbook-gap-banner__progress">
            正在补题：已生成 {{ activeSupplement.succeeded }}/{{
              activeSupplement.requested
            }}
            题…
          </p>
          <button
            class="secondary-action"
            type="button"
            :disabled="store.supplementCancelling"
            @click="store.cancelSupplement()"
          >
            {{ store.supplementCancelling ? "正在取消…" : "取消补题" }}
          </button>
        </div>
        <div v-else-if="shortfall > 0" class="workbook-gap-banner__actions">
          <button
            class="primary-action"
            type="button"
            :disabled="store.supplementStarting || store.saving"
            @click="store.startSupplement()"
          >
            {{
              store.supplementStarting
                ? "正在启动补题…"
                : `一键补题（补 ${shortfall} 题）`
            }}
          </button>
          <p class="helper-copy">
            补题将调用模型生成并通过质量校验后追加到当前卷末尾，生成题仅本人可作答并进入公共化审核队列。
          </p>
        </div>

        <p v-if="supplementNoticeText" class="helper-copy workbook-gap-banner__notice" role="status">
          {{ supplementNoticeText }}
        </p>
        <p v-if="store.supplementError" class="form-notice" role="alert">
          {{ store.supplementError }}
        </p>
        <div v-if="store.supplementPollFailed" class="workbook-gap-banner__poll-error">
          <p class="form-notice" role="alert">获取补题进度失败，请刷新练习。</p>
          <button
            class="secondary-action"
            type="button"
            @click="store.refreshSupplement()"
          >
            刷新练习
          </button>
        </div>
      </section>

      <div class="exercise-layout">
          <section v-if="store.detail.status !== 'ongoing'" class="kb-card exercise-question exercise-question--notice">
            <h2>{{ store.detail.status === "abandoned" ? "练习已放弃" : "练习当前不可作答" }}</h2>
            <p class="helper-copy">该练习不会计分，题目与历史快照仍保留在题库中。</p>
            <RouterLink class="secondary-action" to="/history">返回练习记录</RouterLink>
          </section>
          <section v-else-if="current" class="exercise-question">
            <div class="kb-card exercise-question__card">
            <header class="workspace-section-heading">
              <div>
                <p class="section-label">
                  {{ current.seq }} / {{ store.items.length }} ·
                  {{ QUESTION_TYPE_LABELS[current.type] ?? current.type }}
                  <span v-if="sourceLabel" class="tag indigo exercise-source-tag">{{ sourceLabel }}</span>
                </p>
                <h2>第 {{ current.seq }} 题</h2>
              </div>
              <button class="quiet-button" type="button" @click="store.toggleMark()">
                {{ store.marks[current.id] ? "取消标记" : "标记疑难" }}
              </button>
            </header>
            <QuestionStem :stem="current.stem" />
            <fieldset v-if="current.type === 'judge'" class="exercise-options">
              <legend class="visually-hidden">请选择判断结果</legend>
              <label
                class="exercise-option"
                :class="
                  optionState(
                    answer.judge_value === true,
                    correctJudgeValue === true,
                  )
                "
              >
                <input type="radio" name="judge-answer" :checked="answer.judge_value === true" :disabled="Boolean(checkedResult)" @change="setJudge(true)" />
                <strong>正确</strong>
                <span
                  v-if="answer.judge_value === true || (checkedResult && correctJudgeValue === true)"
                  class="exercise-option__state"
                  :class="optionStateIcon(answer.judge_value === true, correctJudgeValue === true)"
                  aria-hidden="true"
                >
                  <svg viewBox="0 0 24 24"><path :d="optionIconPath(answer.judge_value === true, correctJudgeValue === true)" /></svg>
                </span>
              </label>
              <label
                class="exercise-option"
                :class="
                  optionState(
                    answer.judge_value === false,
                    correctJudgeValue === false,
                  )
                "
              >
                <input type="radio" name="judge-answer" :checked="answer.judge_value === false" :disabled="Boolean(checkedResult)" @change="setJudge(false)" />
                <strong>错误</strong>
                <span
                  v-if="answer.judge_value === false || (checkedResult && correctJudgeValue === false)"
                  class="exercise-option__state"
                  :class="optionStateIcon(answer.judge_value === false, correctJudgeValue === false)"
                  aria-hidden="true"
                >
                  <svg viewBox="0 0 24 24"><path :d="optionIconPath(answer.judge_value === false, correctJudgeValue === false)" /></svg>
                </span>
              </label>
            </fieldset>
            <fieldset v-else-if="current.options.length" class="exercise-options">
              <legend class="visually-hidden">请选择答案</legend>
              <label
                v-for="option in current.options"
                :key="option.key"
                class="exercise-option"
                :class="
                  optionState(
                    answer.keys.includes(option.key),
                    correctOptionKeys.includes(option.key),
                  )
                "
              >
                <input
                  :type="current.type === 'multiple_choice' ? 'checkbox' : 'radio'"
                  :name="`answer-${current.id}`"
                  :checked="answer.keys.includes(option.key)"
                  :disabled="Boolean(checkedResult)"
                  @change="toggleOption(option.key)"
                />
                <span><strong>{{ option.key }}</strong> {{ option.text }}</span>
                <span
                  v-if="
                    answer.keys.includes(option.key) ||
                    (checkedResult && correctOptionKeys.includes(option.key))
                  "
                  class="exercise-option__state"
                  :class="
                    optionStateIcon(
                      answer.keys.includes(option.key),
                      correctOptionKeys.includes(option.key),
                    )
                  "
                  aria-hidden="true"
                >
                  <svg viewBox="0 0 24 24">
                    <path
                      :d="
                        optionIconPath(
                          answer.keys.includes(option.key),
                          correctOptionKeys.includes(option.key),
                        )
                      "
                    />
                  </svg>
                </span>
              </label>
            </fieldset>
            <fieldset v-else-if="current.type === 'fill_blank' || current.type === 'code_fill'" class="exercise-blank">
              <legend class="visually-hidden">请填写答案</legend>
              <label v-for="index in current.blank_count ?? 1" :key="index">
                第 {{ index }} 空
                <CodeEditor
                  v-if="current.type === 'code_fill'"
                  :key="`code-fill-${current.id}-${index}`"
                  :model-value="answer.blanks[index - 1] ?? ''"
                  :label="`第 ${index} 空`"
                  :disabled="Boolean(checkedResult)"
                  variant="inline"
                  input-class="exercise-code-input"
                  placeholder="填写代码片段"
                  @update:model-value="setBlank(index - 1, $event)"
                />
                <input
                  v-else
                  :value="answer.blanks[index - 1] ?? ''"
                  :aria-label="`第 ${index} 空`"
                  :disabled="Boolean(checkedResult)"
                  @input="setBlank(index - 1, ($event.target as HTMLInputElement).value)"
                />
              </label>
            </fieldset>
            <fieldset
              v-else-if="current.type === 'short_answer' || current.type === 'coding'"
              class="exercise-subjective"
            >
              <legend class="visually-hidden">
                {{ current.type === "coding" ? "请编写代码作答" : "请填写简答题答案" }}
              </legend>
              <label>
                {{ current.type === "coding" ? "代码作答" : "你的回答" }}
                <CodeEditor
                  v-if="current.type === 'coding'"
                  :key="`coding-${current.id}`"
                  :model-value="answer.text ?? ''"
                  label="代码编写题作答"
                  :disabled="Boolean(checkedResult)"
                  variant="editor"
                  input-class="exercise-code-editor"
                  placeholder="在这里编写 Python 代码…"
                  @update:model-value="setText"
                />
                <textarea
                  v-else
                  :value="answer.text ?? ''"
                  aria-label="简答题作答"
                  :disabled="Boolean(checkedResult)"
                  class="exercise-text-answer"
                  rows="6"
                  @input="setText(($event.target as HTMLTextAreaElement).value)"
                />
              </label>
              <p class="helper-copy">
                {{
                  current.type === "coding"
                    ? REFERENCE_GRADE_HINT_CODING
                    : REFERENCE_GRADE_HINT_TEXT
                }}
              </p>
            </fieldset>
            <p v-else class="helper-copy">本阶段暂不支持该题型在线评分。</p>
            <section
              v-if="checkedResult"
              class="exercise-check-result"
              :class="checkedResult.is_correct ? 'exercise-check-result--correct' : 'exercise-check-result--wrong'"
              role="status"
            >
              <header class="exercise-check-result__head">
                <strong>{{ checkedResult.is_correct ? "回答正确" : "回答错误" }}</strong>
                <span>{{ store.checking ? "正在判定…" : "" }}</span>
              </header>
              <dl class="exercise-check-result__answers">
                <div>
                  <dt>你的答案</dt>
                  <dd>{{ formatSubmitted(checkedResult.submitted_answer) }}</dd>
                </div>
                <div>
                  <dt>正确答案</dt>
                  <dd>{{ formatCorrect(checkedResult.correct_answer) }}</dd>
                </div>
              </dl>
              <details class="exercise-check-result__analysis" :open="!checkedResult.is_correct">
                <summary>查看解析</summary>
                <p class="exercise-check-result__analysis-text">{{ checkedResult.analysis || "暂无解析" }}</p>
                <p v-if="checkedResult.error_cause_hint" class="helper-copy">
                  错因提示：{{ checkedResult.error_cause_hint }}
                </p>
              </details>
              <details
                v-if="checkedResult.attribution"
                class="exercise-check-reason"
              >
                <summary>为什么推荐巩固</summary>
                <AttributionPanel :attribution="checkedResult.attribution" />
              </details>
            </section>
            <p v-if="activeSupplement" class="helper-copy workbook-gap-banner__guard">
              补题进行中，完成或取消补题后可提交 / 放弃。
            </p>
            <div class="exercise-main__foot">
              <button
                class="quiet-button quiet-button--danger"
                type="button"
                :disabled="Boolean(activeSupplement) || checkedCount > 0"
                @click="abandon"
              >
                放弃练习
              </button>
              <span v-if="checkedCount > 0" class="helper-copy">
                已有单题判定记录，提交整卷后才能结束本次练习。
              </span>
            </div>
            </div>

            <aside class="exercise-side">
              <div class="exercise-side__tabs" role="tablist" aria-label="作答辅助面板">
                <button
                  id="exercise-aux-tab-card"
                  type="button"
                  role="tab"
                  :aria-selected="auxTab === 'card'"
                  aria-controls="exercise-aux-panel-card"
                  :class="{ active: auxTab === 'card' }"
                  @click="auxTab = 'card'"
                >
                  答题卡
                  <span class="exercise-side__count">{{ store.answeredCount }}/{{ store.items.length }}</span>
                </button>
                <button
                  id="exercise-aux-tab-tutor"
                  type="button"
                  role="tab"
                  :aria-selected="auxTab === 'tutor'"
                  aria-controls="exercise-aux-panel-tutor"
                  :class="{ active: auxTab === 'tutor' }"
                  @click="auxTab = 'tutor'"
                >
                  提示
                </button>
                <button
                  id="exercise-aux-tab-feedback"
                  type="button"
                  role="tab"
                  :aria-selected="auxTab === 'feedback'"
                  aria-controls="exercise-aux-panel-feedback"
                  :class="{ active: auxTab === 'feedback' }"
                  @click="auxTab = 'feedback'"
                >
                  反馈
                </button>
              </div>

              <div
                v-show="auxTab === 'card'"
                id="exercise-aux-panel-card"
                class="kb-card exercise-side__panel"
                role="tabpanel"
                aria-labelledby="exercise-aux-tab-card"
              >
                <nav class="exercise-answer-card" aria-label="题目导航">
                  <div class="exercise-answer-card__head">
                    <h2>答题卡</h2>
                    <span class="kb-count">{{ store.answeredCount }}/{{ store.items.length }}</span>
                  </div>
                  <div class="exercise-numbers">
                    <button
                      v-for="(item, index) in store.items"
                      :key="item.id"
                      type="button"
                      :class="{
                        active: index === store.currentIndex,
                        marked: store.marks[item.id],
                        answered: Boolean(
                          store.answers[item.id]?.keys?.length ||
                            store.answers[item.id]?.judge_value !== null ||
                            store.answers[item.id]?.blanks?.some(Boolean) ||
                            store.answers[item.id]?.text?.trim(),
                        ),
                      }"
                      :aria-current="index === store.currentIndex ? 'step' : undefined"
                      :title="answerNumberTitle(index)"
                      @click="store.selectIndex(index)"
                    >
                      {{ item.seq }}
                    </button>
                  </div>
                  <ul class="exercise-legend" aria-label="题号图例">
                    <li><i class="is-current" aria-hidden="true"></i>当前</li>
                    <li><i class="is-answered" aria-hidden="true"></i>已答</li>
                    <li><i class="is-marked" aria-hidden="true"></i>疑难</li>
                  </ul>
                  <p class="exercise-answer-card__status">
                    已答 {{ store.answeredCount }} 题 · 疑难 {{ markedCount }} 题
                  </p>
                </nav>
              </div>

              <div
                v-show="auxTab === 'tutor'"
                id="exercise-aux-panel-tutor"
                class="kb-card exercise-side__panel exercise-side__panel--aux"
                role="tabpanel"
                aria-labelledby="exercise-aux-tab-tutor"
              >
                <QuestionTutor
                  v-if="current && store.detail.status === 'ongoing'"
                  :key="`${current.id}-${checkedResult ? 'checked' : 'pending'}`"
                  :exercise-id="store.detail.id"
                  :question-id="current.question_id"
                  :auto-expand="auxTab === 'tutor'"
                  @hint-used="markHintUsed"
                />
              </div>

              <div
                v-show="auxTab === 'feedback'"
                id="exercise-aux-panel-feedback"
                class="kb-card exercise-side__panel exercise-side__panel--aux"
                role="tabpanel"
                aria-labelledby="exercise-aux-tab-feedback"
              >
                <QuestionFeedback
                  v-if="current && store.detail.status === 'ongoing'"
                  :key="`feedback-${current.id}`"
                  :exercise-id="store.detail.id"
                  :question-id="current.question_id"
                  :auto-expand="auxTab === 'feedback'"
                />
              </div>
            </aside>
          </section>
      </div>
      <footer
        v-if="current && store.detail.status === 'ongoing'"
        class="exercise-controls exercise-controls--sticky"
        aria-label="作答操作"
      >
        <div class="exercise-controls__inner">
          <button class="secondary-action" type="button" :disabled="store.currentIndex === 0" @click="store.selectIndex(store.currentIndex - 1)">上一题</button>
          <button class="secondary-action" type="button" :disabled="store.currentIndex >= store.items.length - 1" @click="store.selectIndex(store.currentIndex + 1)">下一题</button>
          <button
            v-if="showCheckButton"
            class="primary-action"
            type="button"
            data-testid="check-current"
            :disabled="checkDisabled"
            @click="checkCurrent"
          >
            {{ store.checking ? "正在判定…" : "提交本题" }}
          </button>
          <button
            :class="showCheckButton ? 'secondary-action' : 'primary-action'"
            type="button"
            data-testid="submit-exercise"
            :disabled="store.saving || Boolean(activeSupplement)"
            @click="submit"
          >
            {{ store.saving ? "正在提交…" : "提交整卷" }}
          </button>
        </div>
      </footer>
    </template>
    <ConfirmDialog
      :open="dialog !== null"
      :title="dialog === 'submit' ? '仍有题目未作答' : '放弃本次练习？'"
      :confirm-text="dialog === 'submit' ? '仍要提交' : '放弃练习'"
      :cancel-text="dialog === 'submit' ? '继续作答' : '继续练习'"
      :danger="dialog === 'abandon'"
      :busy="dialog === 'submit' && store.saving"
      @confirm="confirmDialog"
      @cancel="cancelDialog"
    >
      <p v-if="dialog === 'submit'">{{ unansweredSummary }}</p>
      <p v-else>放弃后本次练习不计分，且无法恢复。</p>
    </ConfirmDialog>
  </section>
</template>
