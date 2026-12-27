<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import {
  getExerciseResult,
  retryReferenceGrades,
  type ExerciseResult,
  type ReferenceGrade,
} from "@/api/exercises";
import { ApiError } from "@/api/http";
import {
  createWorkbookExport,
  type ExportFormat,
} from "@/api/workbookExports";
import AttributionPanel from "@/components/attribution/AttributionPanel.vue";
import QuestionFeedback from "@/components/QuestionFeedback.vue";
import QuestionStem from "@/components/QuestionStem.vue";
import QuestionTutor from "@/components/QuestionTutor.vue";
import { useOptionalUserSettings } from "@/stores/userSettings";
import { bloomLabel } from "@/utils/displayLabels";

const route = useRoute();
const router = useRouter();
const result = ref<ExerciseResult | null>(null);
const error = ref("");
const errorHint = ref("");
const loadingResult = ref(false);
const userSettings = useOptionalUserSettings();
const exportTouched = ref(false);
const exportWord = ref(true);
const exportPdf = ref(true);

function applyDefaultExportFormats(): void {
  if (exportTouched.value || !userSettings?.loaded) return;
  const formats = userSettings.preferences.default_export_formats;
  exportWord.value = formats.includes("docx");
  exportPdf.value = formats.includes("pdf");
}

applyDefaultExportFormats();
if (userSettings) {
  watch(
    () => [
      userSettings.loaded,
      userSettings.preferences.default_export_formats,
    ],
    () => {
      applyDefaultExportFormats();
    },
  );
}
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
const referencePendingCount = computed(() => result.value?.reference_pending ?? 0);
const referenceFailedCount = computed(() => result.value?.reference_failed ?? 0);
const gradedTotal = computed(() => {
  if (!result.value) return 0;
  return Math.max(
    0,
    result.value.total - referencePendingCount.value - referenceFailedCount.value,
  );
});
const accuracyPercent = computed(() => {
  if (!result.value || gradedTotal.value <= 0) return 0;
  return Math.round((result.value.correct_count / gradedTotal.value) * 100);
});
const ringOffset = computed(() => {
  const circumference = 2 * Math.PI * 26;
  return circumference - (circumference * accuracyPercent.value) / 100;
});

const pollMessage = ref("");
const retryError = ref("");
const retrying = ref(false);
let pollTimer: ReturnType<typeof setTimeout> | null = null;
let pollAttempts = 0;
let pollSerial = 0;
const POLL_INTERVAL_MS = 1500;
const MAX_POLL_ATTEMPTS = 40;

function clearPoll(): void {
  if (pollTimer) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
}

function schedulePoll(): void {
  clearPoll();
  if (!result.value || referencePendingCount.value <= 0) return;
  if (pollAttempts >= MAX_POLL_ATTEMPTS) {
    pollMessage.value = "AI 参考评分仍在生成，可稍后刷新查看";
    return;
  }
  pollTimer = setTimeout(() => {
    void pollReferenceGrades();
  }, POLL_INTERVAL_MS);
}

async function pollReferenceGrades(): Promise<void> {
  if (!result.value) return;
  const serial = ++pollSerial;
  pollAttempts += 1;
  try {
    const next = await getExerciseResult(String(route.params.id));
    if (serial !== pollSerial) return;
    result.value = next;
    if ((next.reference_pending ?? 0) > 0) {
      schedulePoll();
    } else {
      pollMessage.value = "";
      pollAttempts = 0;
    }
  } catch {
    if (serial === pollSerial) {
      pollMessage.value = "自动刷新失败，可点击刷新结果重试";
    }
  }
}

async function retryReference(): Promise<void> {
  if (!result.value || retrying.value) return;
  retrying.value = true;
  retryError.value = "";
  try {
    const response = await retryReferenceGrades(result.value.exercise_id);
    pollAttempts = 0;
    pollMessage.value = "";
    result.value = {
      ...result.value,
      reference_pending: response.reference_pending,
      reference_failed: response.reference_failed,
    };
    if (response.reference_pending > 0) {
      clearPoll();
      void pollReferenceGrades();
    }
  } catch (reason) {
    retryError.value =
      reason instanceof ApiError ? reason.message : "重试失败，请稍后重试";
  } finally {
    retrying.value = false;
  }
}

function isReferenceType(type: string): boolean {
  return type === "short_answer" || type === "coding";
}

function referenceGrade(item: ExerciseResult["items"][number]): ReferenceGrade | null {
  return item.reference_grade ?? null;
}

function referencePoints(item: ExerciseResult["items"][number]): {
  text: string;
  hit: boolean | null;
  similarity: number | null;
}[] {
  const grade = referenceGrade(item);
  if (grade?.status === "completed" && grade.points.length) {
    return grade.points;
  }
  const raw = item.correct_answer.reference_points;
  if (Array.isArray(raw)) {
    return raw.map((text) => ({ text: String(text), hit: null, similarity: null }));
  }
  return [];
}

function referenceAnswer(item: ExerciseResult["items"][number]): string {
  const raw = item.correct_answer.reference_answer;
  return typeof raw === "string" ? raw : "";
}

function isWrongItem(item: ExerciseResult["items"][number]): boolean {
  if (!isReferenceType(item.type)) return !item.is_correct;
  const grade = referenceGrade(item);
  if (!grade) return false;
  if (grade.status === "unanswered") return true;
  if (grade.status !== "completed" || grade.score === null) return false;
  return grade.score < grade.pass_score;
}

function referenceBadgeText(item: ExerciseResult["items"][number]): string {
  const grade = referenceGrade(item);
  if (!grade) return "待评分";
  if (grade.status === "pending") return "AI 参考评分中";
  if (grade.status === "failed") return "参考评分失败";
  if (grade.status === "unanswered") return "未作答";
  return `AI 参考评分 ${grade.score ?? 0} / ${grade.max_score}`;
}

function referenceBadgeClass(item: ExerciseResult["items"][number]): string {
  const grade = referenceGrade(item);
  if (!grade || grade.status === "pending") return "indigo";
  if (grade.status === "failed") return "amber";
  if (grade.status === "unanswered") return "";
  return grade.score !== null && grade.score >= grade.pass_score ? "green" : "amber";
}

function referenceStanding(item: ExerciseResult["items"][number]): string {
  const grade = referenceGrade(item);
  if (!grade || grade.status !== "completed" || grade.score === null) return "";
  return grade.score >= grade.pass_score
    ? `参考达标（≥${grade.pass_score} 分）`
    : `参考待加强（<${grade.pass_score} 分）`;
}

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

const wrongCount = computed(() => {
  if (!result.value) return 0;
  return result.value.items.filter(isWrongItem).length;
});
const totalDuration = computed(() => {
  if (!result.value) return 0;
  return result.value.items.reduce((sum, item) => sum + (item.duration_ms ?? 0), 0);
});
const errorCauseRows = computed(() => {
  if (!result.value) return [];
  const counts = new Map<string, number>();
  for (const item of result.value.items) {
    if (!isWrongItem(item)) continue;
    const label = item.error_cause_hint?.trim() || "未归因";
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  const rows = [...counts.entries()].sort((a, b) => b[1] - a[1]);
  const max = rows[0]?.[1] ?? 0;
  return rows.map(([label, count]) => ({
    label,
    count,
    width: max > 0 ? Math.round((count / max) * 100) : 0,
  }));
});
function formatDuration(ms: number): string {
  if (ms <= 0) return "未记录";
  const seconds = Math.round(ms / 1000);
  const minutes = Math.floor(seconds / 60);
  return minutes > 0 ? `${minutes} 分 ${seconds % 60} 秒` : `${seconds} 秒`;
}
function formatTime(value: string): string {
  return new Date(value).toLocaleString("zh-CN");
}
async function loadResult(): Promise<void> {
  loadingResult.value = true;
  error.value = "";
  errorHint.value = "";
  clearPoll();
  pollSerial += 1;
  pollAttempts = 0;
  pollMessage.value = "";
  try {
    result.value = await getExerciseResult(String(route.params.id));
    if (referencePendingCount.value > 0) schedulePoll();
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
onBeforeUnmount(() => {
  clearPoll();
  pollSerial += 1;
});
</script>

<template>
  <section class="exercise-workspace result-workspace" aria-labelledby="result-title">
    <div class="workspace-title-row">
      <div>
        <h1 id="result-title">作答结果</h1>
        <p class="workspace-lead">查看本次作答表现、掌握度变化与逐题解析。</p>
      </div>
      <RouterLink class="secondary-action" to="/history">返回练习记录</RouterLink>
    </div>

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
      <div class="result-hero">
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
            <strong>{{ result.correct_count }} / {{ gradedTotal }}</strong>
          </div>
          <div class="result-summary__meta">
            <p class="result-summary__kicker">本次正确率</p>
            <strong class="result-summary__accuracy">{{ accuracyPercent }}%</strong>
            <span class="result-summary__title">
              答对 {{ result.correct_count }} 题 ·
              <template v-if="gradedTotal !== result.total">
                已评分 {{ gradedTotal }} 题 / 共 {{ result.total }} 题
              </template>
              <template v-else>共 {{ result.total }} 题</template>
            </span>
            <small>开始 {{ formatTime(result.started_at) }} · 提交 {{ formatTime(result.submitted_at) }}</small>
          </div>
          <dl class="result-stats">
            <div class="result-stats__item result-stats__item--good">
              <dt>答对</dt>
              <dd>{{ result.correct_count }}</dd>
            </div>
            <div class="result-stats__item result-stats__item--bad">
              <dt>答错</dt>
              <dd>{{ wrongCount }}</dd>
            </div>
            <div class="result-stats__item">
              <dt>累计用时</dt>
              <dd>{{ formatDuration(totalDuration) }}</dd>
            </div>
          </dl>
        </section>

        <aside class="kb-card export-entry-card" aria-labelledby="result-export-title">
          <div class="workspace-section-heading">
            <div>
              <p class="section-label">导出练习册</p>
              <h2 id="result-export-title">导出练习册</h2>
            </div>
          </div>
          <p class="export-entry-card__hint">选择格式后生成题目卷与答案卷，可稍后在导出记录中下载。</p>
          <fieldset class="export-format-fieldset">
            <legend>导出格式</legend>
            <label class="preset-check">
              <input v-model="exportWord" type="checkbox" name="result_export_docx" @change="exportTouched = true" />
              <span>Word（.docx）</span>
            </label>
            <label class="preset-check">
              <input v-model="exportPdf" type="checkbox" name="result_export_pdf" @change="exportTouched = true" />
              <span>PDF</span>
            </label>
          </fieldset>
          <p v-if="selectedFormats.length === 0" class="field-error" role="alert">
            请至少选择一种导出格式。
          </p>
          <p v-if="exportError" class="form-notice" role="alert">{{ exportError }}</p>
          <div class="export-entry-card__actions">
            <button
              class="primary-action"
              type="button"
              :disabled="!canExport"
              @click="exportBook"
            >
              {{ exporting ? "正在创建导出任务…" : "导出练习册" }}
            </button>
            <RouterLink class="secondary-action" to="/generate">再练一组</RouterLink>
          </div>
        </aside>
      </div>

      <section
        v-if="referencePendingCount > 0 || referenceFailedCount > 0 || pollMessage"
        class="kb-card reference-progress-card"
        aria-labelledby="reference-progress-title"
      >
        <div class="reference-progress-card__copy">
          <h2 id="reference-progress-title">主观题 AI 参考评分</h2>
          <p v-if="referencePendingCount > 0" role="status">
            还有 {{ referencePendingCount }} 道主观题正在生成 AI 参考评分，当前正确数暂不含待评分题。
          </p>
          <p v-if="referenceFailedCount > 0" role="alert">
            有 {{ referenceFailedCount }} 道主观题参考评分失败，可重新提交评分。
          </p>
          <p v-if="pollMessage" role="status">{{ pollMessage }}</p>
          <p v-if="retryError" class="form-notice" role="alert">{{ retryError }}</p>
        </div>
        <div class="reference-progress-card__actions">
          <button
            v-if="referenceFailedCount > 0"
            class="secondary-action"
            type="button"
            :disabled="retrying"
            @click="retryReference"
          >
            {{ retrying ? "正在重新排队…" : "重试 AI 参考评分" }}
          </button>
          <button
            class="quiet-button"
            type="button"
            :disabled="loadingResult"
            @click="loadResult"
          >
            {{ loadingResult ? "正在刷新…" : "刷新结果" }}
          </button>
        </div>
      </section>

      <div class="result-columns">
        <div class="result-columns__main">
          <section v-if="result.mastery_changes?.length" class="kb-card mastery-changes">
            <h2>本次掌握度变化</h2>
            <ul class="mastery-changes__list">
              <li v-for="change in result.mastery_changes" :key="`${change.knowledge_point_id}-${change.bloom_level}-${change.before_value}`">
                <div class="mastery-changes__head">
                  <strong>{{ change.knowledge_point_name }}</strong>
                  <span class="tag">{{ bloomLabel(change.bloom_level) }}</span>
                  <span class="mastery-changes__delta" :class="{ 'is-negative': change.after_value < change.before_value }">
                    {{ change.after_value >= change.before_value ? "+" : "" }}{{ Math.round((change.after_value - change.before_value) * 100) }}%
                  </span>
                </div>
                <div class="mastery-changes__row">
                  <span>{{ Math.round(change.before_value * 100) }}%</span>
                  <div class="mastery-changes__bar">
                    <i :style="{ width: `${Math.round(change.after_value * 100)}%` }"></i>
                  </div>
                  <strong>{{ Math.round(change.after_value * 100) }}%</strong>
                </div>
              </li>
            </ul>
          </section>

          <section class="kb-card result-items" aria-labelledby="result-items-title">
            <header class="result-items__head">
              <div>
                <h2 id="result-items-title">逐题解析</h2>
                <p>共 {{ result.total }} 题，展开可查看选项、解析与题内提示。</p>
              </div>
              <span class="tag" :class="wrongCount > 0 ? 'amber' : 'green'">
                {{ wrongCount > 0 ? `错题 ${wrongCount} 道` : "全部答对" }}
              </span>
            </header>

            <article
              v-for="item in result.items"
              :key="item.item_id"
              class="result-item"
              :class="{
                'result-item--wrong': isWrongItem(item),
                'result-item--reference': isReferenceType(item.type),
              }"
            >
              <header class="result-item__head">
                <template v-if="isReferenceType(item.type)">
                  <span class="tag" :class="referenceBadgeClass(item)">
                    {{ referenceBadgeText(item) }}
                  </span>
                  <span class="result-item__seq">
                    第 {{ item.seq }} 题
                    <template v-if="referenceStanding(item)"> · {{ referenceStanding(item) }}</template>
                  </span>
                </template>
                <template v-else>
                  <span class="tag" :class="item.is_correct ? 'green' : 'red'">{{ item.is_correct ? "回答正确" : "回答错误" }}</span>
                  <span class="result-item__seq">第 {{ item.seq }} 题 · 得分 {{ item.score.toFixed(2) }}</span>
                </template>
                <small>{{ item.duration_ms ? `耗时 ${Math.round(item.duration_ms / 1000)} 秒` : "未记录耗时" }}</small>
              </header>
              <div class="result-item__stem">
                <QuestionStem :stem="item.stem" />
              </div>
              <div v-if="isReferenceType(item.type)" class="result-item__answers result-item__answers--reference">
                <div class="result-answer result-answer--submitted">
                  <span>你的作答</span>
                  <template v-if="formatSubmitted(item.submitted_answer) !== '未作答'">
                    <pre
                      v-if="item.type === 'coding'"
                      class="result-code-block"
                    >{{ formatSubmitted(item.submitted_answer) }}</pre>
                    <strong v-else>{{ formatSubmitted(item.submitted_answer) }}</strong>
                  </template>
                  <strong v-else>未作答</strong>
                </div>
                <div class="result-answer result-answer--correct">
                  <span>参考要点与参考答案</span>
                  <ol
                    v-if="referencePoints(item).length"
                    class="reference-point-list"
                    aria-label="参考要点"
                  >
                    <li
                      v-for="(point, index) in referencePoints(item)"
                      :key="index"
                      :class="{ 'is-hit': point.hit === true, 'is-miss': point.hit === false }"
                    >
                      <span>{{ point.text }}</span>
                      <em v-if="point.hit !== null">
                        {{ point.hit ? "命中" : "未命中" }}
                        <template v-if="point.similarity !== null">
                          · 相似度 {{ point.similarity.toFixed(3) }}
                        </template>
                      </em>
                    </li>
                  </ol>
                  <pre
                    v-if="item.type === 'coding'"
                    class="result-code-block"
                  >{{ referenceAnswer(item) || "—" }}</pre>
                  <strong v-else class="reference-answer-text">{{ referenceAnswer(item) || "—" }}</strong>
                </div>
              </div>
              <div v-else class="result-item__answers">
                <p class="result-answer result-answer--submitted">
                  <span>你的答案</span>
                  <strong>{{ formatSubmitted(item.submitted_answer) }}</strong>
                </p>
                <p class="result-answer result-answer--correct">
                  <span>正确答案</span>
                  <strong>{{ formatCorrect(item.correct_answer) }}</strong>
                </p>
              </div>
              <div
                v-if="isReferenceType(item.type)"
                class="reference-grade-detail"
              >
                <p class="reference-ai-notice">AI 参考评分，非教师评分；代码编写题不执行代码。</p>
                <template v-if="referenceGrade(item)?.status === 'completed'">
                  <p>
                    <strong>参考评分：</strong>
                    {{ referenceGrade(item)?.score }} / {{ referenceGrade(item)?.max_score }}
                    （{{ referenceStanding(item) }}）
                  </p>
                  <p v-if="referenceGrade(item)?.reason">
                    <strong>评分理由：</strong>{{ referenceGrade(item)?.reason }}
                  </p>
                </template>
                <p
                  v-else-if="referenceGrade(item)?.status === 'pending'"
                  role="status"
                >
                  AI 参考评分生成中，请稍候…
                </p>
                <template v-else-if="referenceGrade(item)?.status === 'failed'">
                  <p class="form-notice" role="alert">
                    {{ referenceGrade(item)?.error || "AI 参考评分暂时不可用，请稍后重试" }}
                  </p>
                  <button
                    class="secondary-action"
                    type="button"
                    :disabled="retrying"
                    @click="retryReference"
                  >
                    {{ retrying ? "正在重新排队…" : "重试 AI 参考评分" }}
                  </button>
                </template>
                <p v-else>未作答，未生成 AI 参考评分。</p>
              </div>
              <details class="result-item__details">
                <summary>查看完整解析</summary>
                <div class="result-item__detail-body">
                  <ol v-if="item.options.length" class="ready-question__options">
                    <li v-for="option in item.options" :key="option.key" class="ready-question__option">
                      <span>{{ option.key }}</span><p>{{ option.text }}</p>
                    </li>
                  </ol>
                  <p class="result-detail-line"><strong>解析：</strong>{{ item.analysis }}</p>
                  <p class="result-detail-line"><strong>错因提示：</strong>{{ item.error_cause_hint || "—" }}</p>
                  <AttributionPanel :attribution="item.attribution" />
                </div>
              </details>
              <div class="result-item__tools">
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
              </div>
            </article>
          </section>
        </div>

        <aside class="result-columns__side">
          <section class="kb-card result-next-card">
            <h2>下一步建议</h2>
            <template v-if="wrongCount > 0">
              <p>本次有 {{ wrongCount }} 道错题，建议针对薄弱考点再练一组专项题。</p>
              <RouterLink class="primary-action" to="/recommendations">查看薄弱点推荐 →</RouterLink>
            </template>
            <template v-else>
              <p>本次全部答对，可以前往学情报告查看掌握度变化，或挑战新的知识点。</p>
              <RouterLink class="primary-action" to="/mastery">查看学情报告 →</RouterLink>
            </template>
          </section>

          <section v-if="errorCauseRows.length" class="kb-card result-cause-card">
            <h2>错因分布</h2>
            <ul>
              <li v-for="row in errorCauseRows" :key="row.label">
                <div class="result-cause-card__label">
                  <span>{{ row.label }}</span>
                  <strong>{{ row.count }} 题</strong>
                </div>
                <div class="result-cause-card__bar"><i :style="{ width: `${row.width}%` }"></i></div>
              </li>
            </ul>
          </section>
        </aside>
      </div>
    </template>
  </section>
</template>
