<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";

import { getExerciseResult, type ExerciseResult } from "@/api/exercises";
import { ApiError } from "@/api/http";
import {
  createWorkbookExport,
  type ExportFormat,
} from "@/api/workbookExports";
import AttributionPanel from "@/components/attribution/AttributionPanel.vue";
import QuestionFeedback from "@/components/QuestionFeedback.vue";
import QuestionStem from "@/components/QuestionStem.vue";
import QuestionTutor from "@/components/QuestionTutor.vue";

const route = useRoute();
const router = useRouter();
const result = ref<ExerciseResult | null>(null);
const error = ref("");
const errorHint = ref("");
const loadingResult = ref(false);
const exportWord = ref(true);
const exportPdf = ref(true);
const exporting = ref(false);
const exportError = ref("");
const exportKey = ref("");
const exportKeyFormats = ref("");

const selectedFormats = computed<ExportFormat[]>(() => {
  const formats: ExportFormat[] = [];
  if (exportWord.value) formats.push("docx");
  if (exportPdf.value) formats.push("pdf");
  return formats;
});
const canExport = computed(
  () => Boolean(result.value) && selectedFormats.value.length > 0 && !exporting.value,
);
const accuracyPercent = computed(() => {
  if (!result.value || result.value.total <= 0) return 0;
  return Math.round((result.value.correct_count / result.value.total) * 100);
});
const ringOffset = computed(() => {
  const circumference = 2 * Math.PI * 26;
  return circumference - (circumference * accuracyPercent.value) / 100;
});

function freshKey(): string {
  const uuid = globalThis.crypto?.randomUUID?.();
  if (uuid) return uuid.replaceAll("-", "");
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`.slice(0, 64);
}

async function exportBook(): Promise<void> {
  if (!result.value || !canExport.value) return;
  const formats = selectedFormats.value;
  const signature = formats.join(",");
  exporting.value = true;
  exportError.value = "";
  if (!exportKey.value || exportKeyFormats.value !== signature) {
    exportKey.value = freshKey();
    exportKeyFormats.value = signature;
  }
  try {
    await createWorkbookExport("exercise", result.value.exercise_id, formats, exportKey.value);
    await router.push("/workbooks");
  } catch (reason) {
    exportError.value =
      reason instanceof ApiError ? reason.message : "创建导出任务失败，请稍后重试";
  } finally {
    exporting.value = false;
  }
}
function formatSubmitted(answer: ExerciseResult["items"][number]["submitted_answer"]): string {
  if (answer.keys.length) return answer.keys.join("、");
  if (answer.blanks.some((value) => value.trim())) return answer.blanks.join("、");
  if (answer.judge_value !== null) return answer.judge_value ? "正确" : "错误";
  if (answer.text?.trim()) return answer.text;
  return "未作答";
}

function formatCorrect(answer: Record<string, unknown>): string {
  if (Array.isArray(answer.correct_keys)) return answer.correct_keys.join("、");
  if (typeof answer.judge_value === "boolean") return answer.judge_value ? "正确" : "错误";
  if (Array.isArray(answer.blank_answers)) {
    return answer.blank_answers
      .map((group) => (Array.isArray(group) ? group.join(" / ") : String(group)))
      .join("；");
  }
  return "—";
}

function formatTime(value: string): string {
  return new Date(value).toLocaleString("zh-CN");
}
async function loadResult(): Promise<void> {
  loadingResult.value = true;
  error.value = "";
  errorHint.value = "";
  try {
    result.value = await getExerciseResult(String(route.params.id));
  } catch (reason) {
    result.value = null;
    error.value = "结果加载失败";
    if (reason instanceof ApiError && reason.status === 409) {
      errorHint.value = "这份练习尚未提交，或者结果仍在生成中。请先完成作答并提交整卷，再回来查看结果。";
    } else if (reason instanceof ApiError && reason.status === 404) {
      errorHint.value = "未找到这份练习记录，可能已被清理或不属于当前账号。";
    } else if (reason instanceof ApiError && reason.message) {
      errorHint.value = reason.message;
    } else {
      errorHint.value = "请检查网络连接后重试，若问题持续可返回练习记录稍后再看。";
    }
  } finally {
    loadingResult.value = false;
  }
}

onMounted(() => {
  void loadResult();
});
</script>

<template>
  <section class="exercise-workspace">
    <p class="section-label">练习结果</p><h1>作答结果</h1>
    <section v-if="error" class="kb-card result-error-card" role="alert">
      <span class="result-error-card__mark" aria-hidden="true">!</span>
      <div class="result-error-card__copy">
        <h2>{{ error }}</h2>
        <p>{{ errorHint }}</p>
      </div>
      <div class="inline-actions result-error-card__actions">
        <RouterLink class="secondary-action" to="/history">返回练习记录</RouterLink>
        <button
          class="primary-action"
          type="button"
          :disabled="loadingResult"
          @click="loadResult"
        >
          {{ loadingResult ? "正在重试…" : "重试" }}
        </button>
      </div>
    </section>
    <template v-if="result">
      <section class="kb-card result-summary">
        <div class="result-ring" aria-hidden="true">
          <svg viewBox="0 0 64 64">
            <defs>
              <linearGradient id="resultRingGradient" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#3f66f6" />
                <stop offset="55%" stop-color="#8a4df4" />
                <stop offset="100%" stop-color="#ef3ca8" />
              </linearGradient>
            </defs>
            <circle class="result-ring__track" cx="32" cy="32" r="26" />
            <circle
              class="result-ring__value"
              cx="32"
              cy="32"
              r="26"
              :stroke-dasharray="2 * Math.PI * 26"
              :stroke-dashoffset="ringOffset"
              transform="rotate(-90 32 32)"
            />
          </svg>
          <strong>{{ result.correct_count }} / {{ result.total }}</strong>
        </div>
        <div class="result-summary__meta">
          <p class="section-label">本次正确率 {{ accuracyPercent }}%</p>
          <span class="result-summary__title">正确题数 · 共 {{ result.total }} 题</span>
          <small>开始 {{ formatTime(result.started_at) }} · 提交 {{ formatTime(result.submitted_at) }}</small>
        </div>
        <RouterLink class="secondary-action" to="/history">返回练习记录</RouterLink>
      </section>
      <section class="kb-card export-entry-card" aria-labelledby="result-export-title">
        <div class="workspace-section-heading">
          <div>
            <p class="section-label">导出练习册</p>
            <h2 id="result-export-title">选择导出格式</h2>
          </div>
          <span class="tag indigo">双卷异步生成</span>
        </div>
        <fieldset class="export-format-fieldset">
          <legend>导出格式</legend>
          <label class="preset-check">
            <input v-model="exportWord" type="checkbox" name="result_export_docx" />
            <span>Word（.docx）</span>
          </label>
          <label class="preset-check">
            <input v-model="exportPdf" type="checkbox" name="result_export_pdf" />
            <span>PDF</span>
          </label>
        </fieldset>
        <p v-if="selectedFormats.length === 0" class="field-error" role="alert">
          请至少选择一种导出格式。
        </p>
        <p v-if="exportError" class="form-notice" role="alert">{{ exportError }}</p>
        <div class="inline-actions">
          <button
            class="primary-action"
            type="button"
            :disabled="!canExport"
            @click="exportBook"
          >
            {{ exporting ? "正在创建导出任务…" : "导出练习册" }}
          </button>
        </div>
      </section>
      <section v-if="result.mastery_changes?.length" class="kb-card mastery-changes">
        <h2>本次掌握度变化</h2>
        <p v-for="change in result.mastery_changes" :key="`${change.knowledge_point_id}-${change.bloom_level}-${change.before_value}`">
          {{ change.knowledge_point_name }} · {{ change.bloom_level }}：{{ Math.round(change.before_value * 100) }}% → {{ Math.round(change.after_value * 100) }}%
        </p>
      </section>
      <article v-for="item in result.items" :key="item.item_id" class="kb-card result-item" :class="{ 'result-item--wrong': !item.is_correct }">
        <header><span class="tag" :class="item.is_correct ? 'green' : 'red'">{{ item.is_correct ? "回答正确" : "回答错误" }}</span><span>第 {{ item.seq }} 题 · 得分 {{ item.score.toFixed(2) }}</span></header>
        <QuestionStem :stem="item.stem" />
        <ol class="ready-question__options"><li v-for="option in item.options" :key="option.key" class="ready-question__option"><span>{{ option.key }}</span><p>{{ option.text }}</p></li></ol>
        <p>你的答案：{{ formatSubmitted(item.submitted_answer) }}</p>
        <p>正确答案：{{ formatCorrect(item.correct_answer) }}</p>
        <p>解析：{{ item.analysis }}</p>
        <p>错因提示：{{ item.error_cause_hint || "—" }}</p>
        <AttributionPanel :attribution="item.attribution" />
        <small>耗时 {{ item.duration_ms ? `${Math.round(item.duration_ms / 1000)} 秒` : "未记录" }}</small>
        <QuestionTutor
          :key="item.item_id"
          :exercise-id="result.exercise_id"
          :question-id="item.question_id"
        />
        <QuestionFeedback
          :key="`feedback-${item.item_id}`"
          :exercise-id="result.exercise_id"
          :question-id="item.question_id"
        />
      </article>
    </template>
  </section>
</template>
