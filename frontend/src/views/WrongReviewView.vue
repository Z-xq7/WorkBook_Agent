<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import type { AttributionResult } from "@/api/attribution";
import type { GenerationTaskCreated } from "@/api/generation";
import { ApiError } from "@/api/http";
import {
  createWrongQuestionsExport,
  type ExportFormat,
} from "@/api/workbookExports";
import {
  diagnoseWrong,
  finishReview,
  listWrong,
  removeWrong,
  setFavorite,
  todayReviews,
  updateWrongCause,
  type ErrorCause,
  type ReviewItem,
  type ReviewResult,
  type SubmittedAnswer,
  type WrongQuestion,
  type WrongQuestionQuery,
  type WrongStatus,
} from "@/api/wrongReview";
import { useOptionalPetStore } from "@/stores/pagePet";
import { bloomLabel } from "@/utils/displayLabels";
import {
  PET_ASK_WRONG_LABEL,
  buildWrongAskPrompt,
  type PetAskContext,
} from "@/utils/petAsk";
import {
  REFERENCE_GRADE_HINT_CODING,
  REFERENCE_GRADE_HINT_TEXT,
  REFERENCE_GRADE_RULE,
} from "@/utils/referenceGradeCopy";
import AppDateInput from "@/components/AppDateInput.vue";
import AttributionPanel from "@/components/attribution/AttributionPanel.vue";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import EmptyState from "@/components/EmptyState.vue";
import QuestionStem from "@/components/QuestionStem.vue";
import QuestionTutor from "@/components/QuestionTutor.vue";
import VariantGenerationDialog from "@/components/wrong-review/VariantGenerationDialog.vue";

type Tab = "wrong" | "today";
interface WrongFilters {
  status: WrongStatus;
  errorCause: ErrorCause | "";
  favorite: "" | "favorite" | "unfavorite";
  from: string;
  to: string;
  search: string;
}

const pageSize = 20;
const router = useRouter();
const route = useRoute();
const pet = useOptionalPetStore();
const tab = ref<Tab>(route.query.tab === "today" ? "today" : "wrong");
const filtersOpen = ref(false);
const wrong = ref<WrongQuestion[]>([]);
const wrongTotal = ref<number | null>(null);
const wrongPage = ref(1);
const selectedWrongId = ref("");
const selectedWrong = computed(
  () =>
    wrong.value.find((item) => item.id === selectedWrongId.value) ??
    wrong.value[0] ??
    null,
);
const detailRef = ref<HTMLElement | null>(null);
const askContext = computed<PetAskContext | null>(() => {
  const item = selectedWrong.value;
  if (!item) return null;
  const correctRaw = item.correct_answer ?? {};
  const correctAnswer =
    isReferenceType(item.type)
      ? referenceAnswerOf(correctRaw) ||
        referencePointsOf(correctRaw).join("；")
      : formatCorrectAnswer(correctRaw);
  return {
    label: PET_ASK_WRONG_LABEL,
    prompt: buildWrongAskPrompt({
      typeLabel: typeLabels[item.type] ?? item.type,
      stem: item.stem,
      options: item.options ?? [],
      myAnswer: item.last_submitted_answer
        ? formatSubmittedAnswer(item.last_submitted_answer)
        : "",
      correctAnswer,
      analysis: item.analysis ?? "",
      errorCauseLabel: item.error_cause
        ? causeLabels[item.error_cause] ?? item.error_cause
        : "",
    }),
  };
});

const reviews = ref<ReviewItem[]>([]);
const todayCount = ref<number | null>(null);
const loading = ref(false);
const error = ref("");
const notice = ref("");
const busy = ref<Record<string, boolean>>({});
const submitting = ref<Record<string, boolean>>({});
const answers = ref<Record<string, SubmittedAnswer>>({});
const startedAt = ref<Record<string, number>>({});
const idempotencyKeys = ref<Record<string, string>>({});
const results = ref<Record<string, ReviewResult>>({});
const cardErrors = ref<Record<string, string>>({});
const filters = ref<WrongFilters>({
  status: "active",
  errorCause: "",
  favorite: "",
  from: "",
  to: "",
  search: "",
});
const variantWrong = ref<WrongQuestion | null>(null);
const diagnosing = ref<Record<string, boolean>>({});
const diagnosisErrors = ref<Record<string, string>>({});
const liveAttributions = ref<Record<string, AttributionResult>>({});
let loadSequence = 0;

const MAX_EXPORT_SELECTION = 200;
const selectedWrongIds = ref<string[]>([]);
const exportFormatDocx = ref(false);
const exportFormatPdf = ref(true);
const exportFormatMarkdown = ref(false);
const exportSubmitting = ref(false);
const exportError = ref("");
const exportKey = ref("");
const exportKeySignature = ref("");
const selectedCount = computed(() => selectedWrongIds.value.length);
const exportFormats = computed<ExportFormat[]>(() => {
  const formats: ExportFormat[] = [];
  if (exportFormatDocx.value) formats.push("docx");
  if (exportFormatPdf.value) formats.push("pdf");
  if (exportFormatMarkdown.value) formats.push("markdown");
  return formats;
});
const allPageSelected = computed(
  () =>
    wrong.value.length > 0 &&
    wrong.value.every((item) => selectedWrongIds.value.includes(item.id)),
);
const selectAllBlockedByLimit = computed(() => {
  if (allPageSelected.value) return false;
  const unselectedOnPage = wrong.value.filter(
    (item) => !selectedWrongIds.value.includes(item.id),
  ).length;
  return selectedWrongIds.value.length + unselectedOnPage > MAX_EXPORT_SELECTION;
});
const canSelectMore = computed(
  () => selectedWrongIds.value.length < MAX_EXPORT_SELECTION,
);
const canExportWrong = computed(
  () =>
    selectedWrongIds.value.length > 0 &&
    exportFormats.value.length > 0 &&
    !exportSubmitting.value,
);

watch([exportFormatDocx, exportFormatPdf, exportFormatMarkdown], () => {
  exportError.value = "";
});

function isSelected(id: string): boolean {
  return selectedWrongIds.value.includes(id);
}

function toggleSelected(id: string): void {
  if (selectedWrongIds.value.includes(id)) {
    selectedWrongIds.value = selectedWrongIds.value.filter(
      (value) => value !== id,
    );
    return;
  }
  if (selectedWrongIds.value.length >= MAX_EXPORT_SELECTION) return;
  selectedWrongIds.value = [...selectedWrongIds.value, id];
}

function clearSelection(): void {
  selectedWrongIds.value = [];
}

function toggleSelectPage(): void {
  if (allPageSelected.value) {
    const pageIds = new Set(wrong.value.map((item) => item.id));
    selectedWrongIds.value = selectedWrongIds.value.filter(
      (id) => !pageIds.has(id),
    );
    return;
  }
  if (selectAllBlockedByLimit.value) return;
  const additions = wrong.value
    .map((item) => item.id)
    .filter((id) => !selectedWrongIds.value.includes(id));
  selectedWrongIds.value = [...selectedWrongIds.value, ...additions];
}

async function exportSelected(): Promise<void> {
  if (!canExportWrong.value) return;
  const ids = [...selectedWrongIds.value];
  const formats = exportFormats.value;
  const signature = `${[...ids].sort().join(",")}|${formats.join(",")}`;
  exportSubmitting.value = true;
  exportError.value = "";
  if (!exportKey.value || exportKeySignature.value !== signature) {
    exportKey.value = newIdempotencyKey();
    exportKeySignature.value = signature;
  }
  try {
    await createWrongQuestionsExport(ids, formats, exportKey.value);
    clearSelection();
    exportKey.value = "";
    exportKeySignature.value = "";
    await router.push("/workbooks");
  } catch (reason) {
    exportError.value = errorMessage(reason, "创建导出任务失败，请稍后重试");
    if (
      reason instanceof ApiError &&
      reason.code === "WRONG_QUESTION_NOT_FOUND"
    ) {
      clearSelection();
      exportKey.value = "";
      exportKeySignature.value = "";
      await load();
    }
  } finally {
    exportSubmitting.value = false;
  }
}

const totalPages = computed(() =>
  Math.max(1, Math.ceil((wrongTotal.value ?? 0) / pageSize)),
);
const hasWrongFilters = computed(() =>
  Boolean(
    filters.value.status !== "active" ||
      filters.value.errorCause ||
      filters.value.favorite ||
      filters.value.from ||
      filters.value.to ||
      filters.value.search.trim(),
  ),
);
const statusLabels: Record<WrongStatus, string> = {
  active: "待复习",
  mastered: "已掌握",
  removed: "已移除",
};
const causeLabels: Record<ErrorCause, string> = {
  concept: "概念不清",
  review: "审题失误",
  calculation: "计算或语法错误",
  method: "方法未掌握",
};
const typeLabels: Record<string, string> = {
  single_choice: "单选题",
  multiple_choice: "多选题",
  judge: "判断题",
  fill_blank: "填空题",
  code_fill: "代码填空题",
  short_answer: "简答题",
  coding: "代码编写题",
};
function isReferenceType(type: string): boolean {
  return type === "short_answer" || type === "coding";
}
function errorMessage(reason: unknown, fallback: string): string {
  return reason instanceof ApiError ? reason.message : fallback;
}

function queryForPage(): WrongQuestionQuery {
  const query: WrongQuestionQuery = {
    page: wrongPage.value,
    size: pageSize,
    status: filters.value.status,
  };
  if (filters.value.errorCause) query.error_cause = filters.value.errorCause;
  if (filters.value.favorite === "favorite") query.favorite = true;
  if (filters.value.favorite === "unfavorite") query.favorite = false;
  if (filters.value.from) query.from = filters.value.from;
  if (filters.value.to) query.to = filters.value.to;
  const search = filters.value.search.trim();
  if (search) query.search = search;
  return query;
}

function prepareReview(item: ReviewItem): void {
  answers.value[item.plan_id] ??= {
    keys: [],
    judge_value: null,
    blanks:
      item.type === "fill_blank" || item.type === "code_fill"
        ? Array.from({ length: item.blank_count || 1 }, () => "")
        : [],
    text: null,
  };
}

async function load(): Promise<void> {
  const sequence = ++loadSequence;
  error.value = "";
  loading.value = true;
  try {
    if (tab.value === "wrong") {
      const [pageResult, todayResult] = await Promise.allSettled([
        listWrong(queryForPage()),
        todayReviews(),
      ]);
      if (sequence !== loadSequence) return;
      if (pageResult.status === "rejected") {
        throw pageResult.reason;
      }
      wrong.value = pageResult.value.items;
      wrongTotal.value = pageResult.value.total;
      if (todayResult.status === "fulfilled") {
        todayCount.value = todayResult.value.items.length;
      } else {
        todayCount.value = null;
        error.value = "今日复习数量暂不可用，错题本仍可正常浏览";
      }
    } else {
      const [todayResult, listResult] = await Promise.allSettled([
        todayReviews(),
        listWrong(queryForPage()),
      ]);
      if (sequence !== loadSequence) return;
      if (todayResult.status === "rejected") {
        throw todayResult.reason;
      }
      reviews.value = todayResult.value.items;
      todayCount.value = todayResult.value.items.length;
      reviews.value.forEach(prepareReview);
      if (listResult.status === "fulfilled") {
        wrong.value = listResult.value.items;
        wrongTotal.value = listResult.value.total;
      } else {
        wrongTotal.value = null;
      }
    }
  } catch (reason) {
    if (sequence === loadSequence) {
      error.value = errorMessage(reason, "错题复习加载失败");
    }
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}

async function switchTab(next: Tab): Promise<void> {
  if (tab.value === next) return;
  tab.value = next;
  notice.value = "";
  error.value = "";
  clearSelection();
  exportError.value = "";
  await load();
}

watch(
  () => route.query.tab,
  (value) => {
    const next: Tab = value === "today" ? "today" : "wrong";
    if (next !== tab.value) {
      void switchTab(next);
    }
  },
);

async function applyFilters(): Promise<void> {
  wrongPage.value = 1;
  notice.value = "";
  clearSelection();
  exportError.value = "";
  await load();
}

async function resetFilters(): Promise<void> {
  filters.value = {
    status: "active",
    errorCause: "",
    favorite: "",
    from: "",
    to: "",
    search: "",
  };
  wrongPage.value = 1;
  clearSelection();
  exportError.value = "";
  await load();
}

async function changePage(next: number): Promise<void> {
  if (next < 1 || next > totalPages.value || next === wrongPage.value) return;
  wrongPage.value = next;
  await load();
}

watch(wrong, (items) => {
  if (!items.some((item) => item.id === selectedWrongId.value)) {
    selectedWrongId.value = items[0]?.id ?? "";
  }
});

/** 桌面端左侧定位、右侧处理；窄屏选中后滚动到详情区。 */
function selectWrong(id: string): void {
  selectedWrongId.value = id;
  if (typeof window === "undefined" || window.innerWidth > 1080) return;
  void nextTick(() => {
    detailRef.value?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  });
}

function currentWrong(id: string): WrongQuestion | undefined {
  return wrong.value.find((entry) => entry.id === id);
}

async function updateFavorite(item: WrongQuestion): Promise<void> {
  if (busy.value[item.id]) return;
  busy.value[item.id] = true;
  error.value = "";
  notice.value = "";
  try {
    const result = await setFavorite(item.id, !item.is_favorite);
    const target = currentWrong(item.id);
    if (target) target.is_favorite = result.is_favorite;
    notice.value = result.is_favorite ? "已收藏该错题" : "已取消收藏";
  } catch (reason) {
    error.value = errorMessage(reason, "收藏状态保存失败");
  } finally {
    busy.value[item.id] = false;
  }
}

async function changeCause(item: WrongQuestion, event: Event): Promise<void> {
  const select = event.target as HTMLSelectElement;
  const next = (select.value || null) as ErrorCause | null;
  if (busy.value[item.id] || next === item.error_cause) return;
  busy.value[item.id] = true;
  error.value = "";
  notice.value = "";
  try {
    const result = await updateWrongCause(item.id, next);
    const target = currentWrong(item.id);
    if (target) target.error_cause = result.error_cause;
    notice.value = "错因标签已更新";
  } catch (reason) {
    select.value = item.error_cause ?? "";
    error.value = errorMessage(reason, "错因标签保存失败");
  } finally {
    busy.value[item.id] = false;
  }
}

const pendingRemove = ref<WrongQuestion | null>(null);

function removeItem(item: WrongQuestion): void {
  if (busy.value[item.id]) return;
  pendingRemove.value = item;
}

async function confirmRemove(): Promise<void> {
  const item = pendingRemove.value;
  pendingRemove.value = null;
  if (!item || busy.value[item.id]) return;
  busy.value[item.id] = true;
  error.value = "";
  notice.value = "";
  try {
    await removeWrong(item.id);
    selectedWrongIds.value = selectedWrongIds.value.filter(
      (value) => value !== item.id,
    );
    notice.value = "已从错题本移除";
    if (wrong.value.length === 1 && wrongPage.value > 1) {
      wrongPage.value -= 1;
    }
    await load();
  } catch (reason) {
    error.value = errorMessage(reason, "移出错题本失败");
  } finally {
    busy.value[item.id] = false;
  }
}

function answerFor(item: ReviewItem): SubmittedAnswer {
  prepareReview(item);
  return answers.value[item.plan_id]!;
}

function rotateIdempotencyKey(planId: string): void {
  delete idempotencyKeys.value[planId];
  delete cardErrors.value[planId];
}

function markStarted(item: ReviewItem): void {
  startedAt.value[item.plan_id] ??= Date.now();
  rotateIdempotencyKey(item.plan_id);
}

function toggleChoice(item: ReviewItem, key: string): void {
  if (submitting.value[item.plan_id] || results.value[item.plan_id]) return;
  const answer = answerFor(item);
  answer.keys =
    item.type === "multiple_choice"
      ? answer.keys.includes(key)
        ? answer.keys.filter((value) => value !== key)
        : [...answer.keys, key].sort()
      : [key];
  markStarted(item);
}

function chooseJudge(item: ReviewItem, value: boolean): void {
  if (submitting.value[item.plan_id] || results.value[item.plan_id]) return;
  answerFor(item).judge_value = value;
  markStarted(item);
}

function reviewJudged(item: ReviewItem): boolean {
  return Boolean(results.value[item.plan_id]);
}
function reviewCorrectKeys(item: ReviewItem): string[] {
  const raw = results.value[item.plan_id]?.correct_answer.correct_keys;
  return Array.isArray(raw)
    ? raw.filter((key): key is string => typeof key === "string")
    : [];
}
function reviewCorrectJudge(item: ReviewItem): boolean | null {
  const raw = results.value[item.plan_id]?.correct_answer.judge_value;
  return typeof raw === "boolean" ? raw : null;
}
function reviewOptionClass(
  item: ReviewItem,
  selected: boolean,
  correct: boolean,
): Record<string, boolean> {
  if (!reviewJudged(item)) return { selected };
  // 与作答页一致：判分后只区分正确与误选，不再保留选中蓝。
  return {
    "exercise-option--correct": correct,
    "exercise-option--wrong": selected && !correct,
  };
}
function reviewStateIconClass(
  item: ReviewItem,
  selected: boolean,
  correct: boolean,
): string {
  if (!reviewJudged(item)) return "";
  if (correct) return "exercise-option__state--correct";
  return selected ? "exercise-option__state--wrong" : "";
}
function reviewIconPath(
  item: ReviewItem,
  selected: boolean,
  correct: boolean,
): string {
  if (reviewJudged(item) && selected && !correct) {
    return "M7 7l10 10M17 7 7 17";
  }
  return "m6 12 4 4 8-9";
}

function setBlank(item: ReviewItem, index: number, value: string): void {
  if (submitting.value[item.plan_id] || results.value[item.plan_id]) return;
  const answer = answerFor(item);
  const blanks = Array.from(
    { length: item.blank_count || 1 },
    (_, position) => answer.blanks[position] ?? "",
  );
  blanks[index] = value;
  answer.blanks = blanks;
  markStarted(item);
}

function setText(item: ReviewItem, value: string): void {
  if (submitting.value[item.plan_id] || results.value[item.plan_id]) return;
  answerFor(item).text = value;
  markStarted(item);
}

function answerProblem(item: ReviewItem): string {
  const answer = answerFor(item);
  if (item.type === "judge") {
    return answer.judge_value === null ? "请选择判断结果" : "";
  }
  if (item.type === "single_choice" || item.type === "multiple_choice") {
    return answer.keys.length ? "" : "请先选择答案";
  }
  if (item.type === "fill_blank" || item.type === "code_fill") {
    return answer.blanks.length === item.blank_count &&
      answer.blanks.every((value) => value.trim())
      ? ""
      : "请填写全部空格";
  }
  if (item.type === "short_answer" || item.type === "coding") {
    return answer.text?.trim() ? "" : "请填写作答内容";
  }
  return "当前题型暂不支持复习作答";
}

function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID().replaceAll("-", "");
  }
  return `${Date.now()}${Math.random()}`.replaceAll(".", "").slice(0, 32);
}

async function submitReview(item: ReviewItem): Promise<void> {
  if (submitting.value[item.plan_id] || results.value[item.plan_id]) return;
  const problem = answerProblem(item);
  if (problem) {
    cardErrors.value[item.plan_id] = problem;
    return;
  }
  cardErrors.value[item.plan_id] = "";
  submitting.value[item.plan_id] = true;
  const key =
    idempotencyKeys.value[item.plan_id] ??
    (idempotencyKeys.value[item.plan_id] = newIdempotencyKey());
  const answer = answerFor(item);
  const payload: SubmittedAnswer = {
    keys: [...answer.keys],
    judge_value: answer.judge_value,
    blanks: answer.blanks.map((value) => value.trim()),
    text:
      item.type === "short_answer" || item.type === "coding"
        ? answer.text ?? null
        : null,
  };
  try {
    results.value[item.plan_id] = await finishReview(
      item.plan_id,
      key,
      payload,
      Math.max(0, Date.now() - (startedAt.value[item.plan_id] ?? Date.now())),
    );
    pet?.notifyReviewResult(results.value[item.plan_id]!);
  } catch (reason) {
    cardErrors.value[item.plan_id] = errorMessage(reason, "复习结果提交失败");
  } finally {
    submitting.value[item.plan_id] = false;
  }
}

function dismissReview(planId: string): void {
  reviews.value = reviews.value.filter((item) => item.plan_id !== planId);
  delete answers.value[planId];
  delete startedAt.value[planId];
  delete idempotencyKeys.value[planId];
  delete results.value[planId];
  delete cardErrors.value[planId];
  todayCount.value = reviews.value.length;
}

function formatCorrectAnswer(answer: Record<string, unknown>): string {
  const keys = answer.correct_keys;
  if (Array.isArray(keys) && keys.length) {
    return keys.map(String).join("、");
  }
  if (typeof answer.judge_value === "boolean") {
    return answer.judge_value ? "正确" : "错误";
  }
  const blanks = answer.blank_answers;
  if (Array.isArray(blanks) && blanks.length) {
    return blanks
      .map((group, index) => {
        const values = Array.isArray(group) ? group.map(String) : [String(group)];
        return `第 ${index + 1} 空：${values.join(" / ")}`;
      })
      .join("；");
  }
  const points = answer.reference_points;
  const referenceAnswer = answer.reference_answer;
  if (typeof referenceAnswer === "string" && referenceAnswer.trim()) {
    const pointText =
      Array.isArray(points) && points.length
        ? `参考要点：${points.map(String).join("；")}；`
        : "";
    return `${pointText}参考答案：${referenceAnswer}`;
  }
  if (Array.isArray(points) && points.length) {
    return points.map(String).join("；");
  }
  return "暂无";
}

function referenceAnswerOf(answer: Record<string, unknown>): string {
  return typeof answer.reference_answer === "string" ? answer.reference_answer : "";
}

function referencePointsOf(answer: Record<string, unknown>): string[] {
  return Array.isArray(answer.reference_points)
    ? answer.reference_points.map(String)
    : [];
}

function formatSubmittedAnswer(answer: SubmittedAnswer): string {
  if (answer.judge_value !== null) {
    return answer.judge_value ? "正确" : "错误";
  }
  if (answer.keys.length) return answer.keys.join("、");
  if (answer.blanks.some((value) => value.trim())) {
    return answer.blanks
      .map((value, index) => `第 ${index + 1} 空：${value || "未填写"}`)
      .join("；");
  }
  if (answer.text?.trim()) return answer.text;
  return "未作答";
}

function formatDate(value: string): string {
  const parts = value.split("-");
  if (parts.length !== 3) return value;
  return `${Number(parts[0])}年${Number(parts[1])}月${Number(parts[2])}日`;
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(date);
}

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function canGenerateVariant(item: WrongQuestion): boolean {
  return item.question_available && item.type in typeLabels;
}

function openVariantDialog(item: WrongQuestion): void {
  if (canGenerateVariant(item)) {
    variantWrong.value = item;
  }
}

async function variantCreated(created: GenerationTaskCreated): Promise<void> {
  variantWrong.value = null;
  await router.push({
    name: "generate",
    query: { task: created.task_id },
  });
}

async function diagnoseItem(item: WrongQuestion): Promise<void> {
  if (diagnosing.value[item.id]) return;
  diagnosing.value[item.id] = true;
  diagnosisErrors.value[item.id] = "";
  try {
    const attribution = await diagnoseWrong(item.id);
    liveAttributions.value[item.id] = attribution;
    const target = currentWrong(item.id);
    if (target) target.attribution = attribution;
  } catch (reason) {
    diagnosisErrors.value[item.id] = errorMessage(
      reason,
      "错因诊断失败，请稍后重试",
    );
  } finally {
    diagnosing.value[item.id] = false;
  }
}

watch(askContext, (context) => {
  pet?.setAskContext(context);
});

onMounted(() => {
  pet?.setAskContext(askContext.value);
  void load();
});

onBeforeUnmount(() => {
  pet?.setAskContext(null);
});
</script>

<template>
  <section class="exercise-workspace wrong-review-workspace" aria-labelledby="wrong-review-title">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">错题与间隔复习</p>
        <h1 id="wrong-review-title">错题复习</h1>
      </div>
    </div>

    <section class="wrong-review-hero" aria-label="今日复习概览">
      <ol class="wrong-review-timeline" aria-label="复习节奏">
        <li><strong>1</strong><span>次日</span></li>
        <li><strong>3</strong><span>3 天</span></li>
        <li><strong>7</strong><span>7 天</span></li>
        <li><strong>15</strong><span>15 天</span></li>
      </ol>
      <div class="wrong-review-hero__stats">
        <div>
          <strong>{{ todayCount ?? "…" }}</strong>
          <span>今日待复习</span>
        </div>
        <div>
          <strong>{{ wrongTotal ?? "—" }}</strong>
          <span>错题本记录</span>
        </div>
      </div>
      <button class="primary-action" type="button" @click="switchTab('today')">
        {{ todayCount ? `开始今日复习（${todayCount} 题）→` : "查看今日复习 →" }}
      </button>
    </section>

    <div class="wrong-toolbar">
      <div class="review-tabs wrong-review-tabs" role="tablist" aria-label="错题复习工作区">
        <button
          id="wrong-tab"
          type="button"
          role="tab"
          aria-controls="wrong-panel"
          :aria-selected="tab === 'wrong'"
          :class="{ active: tab === 'wrong' }"
          @click="switchTab('wrong')"
        >
          错题本<span>{{ wrongTotal ?? "—" }}</span>
        </button>
        <button
          id="today-review-tab"
          type="button"
          role="tab"
          aria-controls="today-review-panel"
          :aria-selected="tab === 'today'"
          :class="{ active: tab === 'today' }"
          @click="switchTab('today')"
        >
          今日复习<span>{{ todayCount ?? 0 }}</span>
        </button>
      </div>
      <template v-if="tab === 'wrong'">
        <span class="wrong-result-count" role="status">
          共找到 <strong>{{ wrongTotal ?? "—" }}</strong> 道错题
        </span>
        <button
          class="secondary-action wrong-filter-toggle"
          type="button"
          :aria-expanded="filtersOpen"
          aria-controls="wrong-filter-form"
          @click="filtersOpen = !filtersOpen"
        >
          {{ filtersOpen ? "收起筛选" : "筛选错题" }}
        </button>
      </template>
    </div>

    <p v-if="error" class="form-notice" role="alert">{{ error }}</p>
    <p v-if="notice" class="review-notice" role="status">{{ notice }}</p>
    <p v-if="loading" class="loading-line" role="status">正在加载错题数据…</p>

    <section
      v-if="tab === 'wrong'"
      id="wrong-panel"
      role="tabpanel"
      aria-labelledby="wrong-tab"
      class="wrong-review-panel"
    >
      <form
        v-show="filtersOpen"
        id="wrong-filter-form"
        class="kb-card wrong-filters"
        @submit.prevent="applyFilters"
      >
        <label class="knowledge-field wrong-filter-search">
          <span>搜索题目</span>
          <input
            v-model="filters.search"
            type="search"
            maxlength="100"
            aria-label="搜索错题"
            placeholder="输入题干关键词"
          />
        </label>
        <label class="knowledge-field">
          <span>错题状态</span>
          <select v-model="filters.status" aria-label="错题状态">
            <option value="active">待复习</option>
            <option value="mastered">已掌握</option>
            <option value="removed">已移除</option>
          </select>
        </label>
        <label class="knowledge-field">
          <span>错因</span>
          <select v-model="filters.errorCause" aria-label="错因筛选">
            <option value="">全部错因</option>
            <option v-for="(label, value) in causeLabels" :key="value" :value="value">
              {{ label }}
            </option>
          </select>
        </label>
        <label class="knowledge-field">
          <span>收藏</span>
          <select v-model="filters.favorite" aria-label="收藏筛选">
            <option value="">全部</option>
            <option value="favorite">仅看收藏</option>
            <option value="unfavorite">未收藏</option>
          </select>
        </label>
        <label class="knowledge-field">
          <span>开始日期</span>
          <AppDateInput v-model="filters.from" label="开始日期" />
        </label>
        <label class="knowledge-field">
          <span>结束日期</span>
          <AppDateInput v-model="filters.to" label="结束日期" />
        </label>
        <div class="wrong-filter-actions">
          <button class="primary-action" type="submit" :disabled="loading">筛选错题</button>
          <button
            class="secondary-action"
            type="button"
            :disabled="loading || !hasWrongFilters"
            @click="resetFilters"
          >
            重置条件
          </button>
        </div>
      </form>

      <section
        v-if="wrong.length"
        class="kb-card wrong-export-panel"
        :class="{ 'wrong-export-panel--active': selectedCount > 0 }"
        aria-labelledby="wrong-export-title"
      >
        <header class="wrong-export-panel__head">
          <div>
            <p class="section-label">导出错题集</p>
            <h2 id="wrong-export-title">勾选错题后导出</h2>
          </div>
          <div class="wrong-export-panel__selection">
            <span role="status">已选 <strong>{{ selectedCount }}</strong> 题</span>
            <button
              class="secondary-action"
              type="button"
              :disabled="wrong.length === 0 || (!allPageSelected && selectAllBlockedByLimit)"
              @click="toggleSelectPage"
            >
              {{ allPageSelected ? "取消全选本页" : "全选本页" }}
            </button>
            <button
              class="secondary-action"
              type="button"
              :disabled="selectedCount === 0"
              @click="clearSelection"
            >
              清空选择
            </button>
          </div>
        </header>
        <p
          v-if="selectedCount >= MAX_EXPORT_SELECTION"
          class="field-hint"
          role="status"
        >
          一次最多导出 200 道错题。
        </p>
        <fieldset class="export-format-fieldset">
          <legend>导出格式</legend>
          <label class="preset-check">
            <input v-model="exportFormatDocx" type="checkbox" name="wrong_export_docx" />
            <span>Word（.docx）</span>
          </label>
          <label class="preset-check">
            <input v-model="exportFormatPdf" type="checkbox" name="wrong_export_pdf" />
            <span>PDF</span>
          </label>
          <label class="preset-check">
            <input v-model="exportFormatMarkdown" type="checkbox" name="wrong_export_markdown" />
            <span>Markdown（.md）</span>
          </label>
        </fieldset>
        <p v-if="exportFormats.length === 0" class="field-error" role="alert">
          请至少选择一种导出格式。
        </p>
        <p v-if="exportError" class="form-notice" role="alert">{{ exportError }}</p>
        <div class="wrong-export-panel__actions">
          <button
            class="primary-action"
            type="button"
            :disabled="!canExportWrong"
            @click="exportSelected"
          >
            {{ exportSubmitting ? "正在创建导出任务…" : `导出所选错题（${selectedCount}）` }}
          </button>
        </div>
      </section>

      <div v-if="wrong.length" class="wrong-split">
        <aside class="wrong-list" aria-label="错题列表">
          <article
            v-for="item in wrong"
            :key="item.id"
            class="wrong-list-item"
            :class="{
              'wrong-list-item--selected': item.id === selectedWrong?.id,
              'wrong-list-item--unavailable': !item.question_available,
            }"
            :aria-current="item.id === selectedWrong?.id ? 'true' : undefined"
            @click="selectWrong(item.id)"
          >
            <label class="wrong-select" @click.stop>
              <input
                type="checkbox"
                :checked="isSelected(item.id)"
                :disabled="!isSelected(item.id) && !canSelectMore"
                :aria-label="`选择错题：${item.stem.slice(0, 30)}`"
                @change="toggleSelected(item.id)"
              />
              <span>选择</span>
            </label>
            <div class="wrong-list-item__body">
              <div class="wrong-list-item__tags">
                <span class="tag">{{ typeLabels[item.type] ?? item.type }}</span>
                <span class="tag red">错 {{ item.wrong_count }} 次</span>
                <span class="tag indigo">{{ statusLabels[item.status] }}</span>
                <span v-if="item.is_favorite" class="tag amber">已收藏</span>
                <span v-if="!item.question_available" class="tag">题目已下架</span>
              </div>
              <QuestionStem class="wrong-list-item__stem" :stem="item.stem" />
              <div class="wrong-list-item__meta">
                <span>已连续复习答对 {{ item.consecutive_correct }} / 2 次</span>
                <time :datetime="item.last_wrong_at">
                  最近答错 {{ formatTimestamp(item.last_wrong_at) }}
                </time>
              </div>
            </div>
          </article>
        </aside>

        <div ref="detailRef" class="wrong-detail-panel">
          <article
            v-for="item in selectedWrong ? [selectedWrong] : []"
            :key="item.id"
            class="kb-card wrong-card"
            :class="{ 'wrong-card--unavailable': !item.question_available }"
          >
            <header class="wrong-card__head">
              <div class="wrong-card__tags">
                <span class="tag">{{ typeLabels[item.type] ?? item.type }}</span>
                <span class="tag red">错 {{ item.wrong_count }} 次</span>
                <span class="tag indigo">{{ statusLabels[item.status] }}</span>
                <span v-if="item.is_favorite" class="tag amber">已收藏</span>
                <span v-if="!item.question_available" class="tag">题目已下架</span>
              </div>
              <time :datetime="item.last_wrong_at">
                最近答错 {{ formatTimestamp(item.last_wrong_at) }}
              </time>
            </header>

            <QuestionStem class="wrong-card__stem" :stem="item.stem" />
            <div class="wrong-card__meta">
              <span>已连续复习答对 {{ item.consecutive_correct }} / 2 次</span>
            </div>

            <details class="wrong-card__reason">
              <summary>归因与巩固建议</summary>
              <AttributionPanel
                :attribution="item.attribution ?? liveAttributions[item.id] ?? null"
                :allow-diagnose="true"
                :diagnosing="Boolean(diagnosing[item.id])"
                :error="diagnosisErrors[item.id]"
                @diagnose="diagnoseItem(item)"
              />
            </details>

            <details class="wrong-snapshot wrong-card__study">
              <summary>最近作答、解析与题内提示</summary>
              <div class="wrong-snapshot__body">
                <ol v-if="item.options.length" class="wrong-options">
                  <li v-for="option in item.options" :key="option.key">
                    <strong>{{ option.key }}</strong>
                    <span>{{ option.text }}</span>
                  </li>
                </ol>
                <dl class="wrong-answer-grid">
                  <div>
                    <dt>最近提交</dt>
                    <dd>{{ formatSubmittedAnswer(item.last_submitted_answer) }}</dd>
                  </div>
                  <div>
                    <dt>{{ isReferenceType(item.type) ? "参考答案" : "正确答案" }}</dt>
                    <dd v-if="isReferenceType(item.type)">
                      <ol
                        v-if="referencePointsOf(item.correct_answer).length"
                        class="reference-point-list"
                        aria-label="参考要点"
                      >
                        <li
                          v-for="(point, index) in referencePointsOf(item.correct_answer)"
                          :key="index"
                        >
                          <span>{{ point }}</span>
                        </li>
                      </ol>
                      <pre
                        v-if="item.type === 'coding'"
                        class="result-code-block"
                      >{{ referenceAnswerOf(item.correct_answer) || "—" }}</pre>
                      <span v-else class="reference-answer-text">{{ referenceAnswerOf(item.correct_answer) || "—" }}</span>
                    </dd>
                    <dd v-else>{{ formatCorrectAnswer(item.correct_answer) }}</dd>
                  </div>
                </dl>
                <div class="wrong-analysis">
                  <span>解析</span>
                  <p>{{ item.analysis || "暂无解析" }}</p>
                </div>
              </div>
              <QuestionTutor
                v-if="item.question_available"
                :key="`tutor-${item.id}`"
                :exercise-id="item.exercise_id"
                :question-id="item.question_id"
              />
            </details>

            <div class="wrong-card__actions">
              <label class="wrong-cause-field">
                <span>错因标签</span>
                <select
                  aria-label="修改错因"
                  :value="item.error_cause ?? ''"
                  :disabled="Boolean(busy[item.id])"
                  @change="changeCause(item, $event)"
                >
                  <option value="">未标记</option>
                  <option v-for="(label, value) in causeLabels" :key="value" :value="value">
                    {{ label }}
                  </option>
                </select>
              </label>
              <button
                class="secondary-action"
                type="button"
                :disabled="Boolean(busy[item.id])"
                @click="updateFavorite(item)"
              >
                {{ item.is_favorite ? "取消收藏" : "收藏" }}
              </button>
              <button
                v-if="canGenerateVariant(item)"
                class="secondary-action"
                type="button"
                :disabled="Boolean(busy[item.id])"
                @click="openVariantDialog(item)"
              >
                生成变式练习
              </button>
              <button
                class="quiet-button quiet-button--danger"
                type="button"
                :disabled="Boolean(busy[item.id])"
                @click="removeItem(item)"
              >
                移出错题本
              </button>
            </div>
          </article>
        </div>
      </div>

      <EmptyState
        v-else-if="!loading"
        class="kb-card wrong-empty"
        icon="check"
        :title="hasWrongFilters ? '当前条件下没有错题' : '这里暂时没有待复习错题'"
        :description="
          hasWrongFilters
            ? '可以调整筛选条件，或切换到其他错题状态继续查看。'
            : '正式练习中答错的题会自动进入错题本，并按间隔安排复习。'
        "
      >
        <button v-if="hasWrongFilters" class="secondary-action" type="button" @click="resetFilters">
          清除筛选条件
        </button>
        <RouterLink v-else class="secondary-action" to="/generate">去智能出题</RouterLink>
      </EmptyState>

      <div v-if="(wrongTotal ?? 0) > pageSize" class="pagination" aria-label="错题分页">
        <span>第 {{ wrongPage }} / {{ totalPages }} 页 · 共 {{ wrongTotal ?? 0 }} 道</span>
        <div class="inline-actions">
          <button
            class="secondary-action"
            type="button"
            :disabled="wrongPage <= 1 || loading"
            @click="changePage(wrongPage - 1)"
          >
            上一页
          </button>
          <button
            class="secondary-action"
            type="button"
            :disabled="wrongPage >= totalPages || loading"
            @click="changePage(wrongPage + 1)"
          >
            下一页
          </button>
        </div>
      </div>
    </section>

    <section
      v-else
      id="today-review-panel"
      role="tabpanel"
      aria-labelledby="today-review-tab"
      class="wrong-review-panel today-review-list"
    >
      <article
        v-for="item in reviews"
        :key="item.plan_id"
        class="kb-card wrong-card today-review-card"
        :class="{ 'today-review-card--done': Boolean(results[item.plan_id]) }"
      >
        <header class="wrong-card__head">
          <div class="wrong-card__tags">
            <span class="tag indigo">第 {{ item.round }} 轮</span>
            <span class="tag">{{ typeLabels[item.type] ?? item.type }}</span>
            <span v-for="code in item.knowledge_point_codes" :key="code" class="tag">
              {{ code }}
            </span>
          </div>
          <time :datetime="item.due_date">到期 {{ formatDate(item.due_date) }}</time>
        </header>

        <QuestionStem class="wrong-card__stem" :stem="item.stem" />

        <fieldset v-if="item.type === 'judge'" class="exercise-options">
          <legend class="visually-hidden">选择判断结果</legend>
          <label
            class="exercise-option"
            :class="
              reviewOptionClass(
                item,
                answerFor(item).judge_value === true,
                reviewCorrectJudge(item) === true,
              )
            "
          >
            <input
              type="radio"
              :name="`review-judge-${item.plan_id}`"
              :checked="answerFor(item).judge_value === true"
              :disabled="Boolean(results[item.plan_id])"
              @change="chooseJudge(item, true)"
            />
            <span><strong>正确</strong></span>
            <span
              v-if="
                answerFor(item).judge_value === true ||
                (reviewJudged(item) && reviewCorrectJudge(item) === true)
              "
              class="exercise-option__state"
              :class="
                reviewStateIconClass(
                  item,
                  answerFor(item).judge_value === true,
                  reviewCorrectJudge(item) === true,
                )
              "
              aria-hidden="true"
            >
              <svg viewBox="0 0 24 24">
                <path
                  :d="
                    reviewIconPath(
                      item,
                      answerFor(item).judge_value === true,
                      reviewCorrectJudge(item) === true,
                    )
                  "
                />
              </svg>
            </span>
          </label>
          <label
            class="exercise-option"
            :class="
              reviewOptionClass(
                item,
                answerFor(item).judge_value === false,
                reviewCorrectJudge(item) === false,
              )
            "
          >
            <input
              type="radio"
              :name="`review-judge-${item.plan_id}`"
              :checked="answerFor(item).judge_value === false"
              :disabled="Boolean(results[item.plan_id])"
              @change="chooseJudge(item, false)"
            />
            <span><strong>错误</strong></span>
            <span
              v-if="
                answerFor(item).judge_value === false ||
                (reviewJudged(item) && reviewCorrectJudge(item) === false)
              "
              class="exercise-option__state"
              :class="
                reviewStateIconClass(
                  item,
                  answerFor(item).judge_value === false,
                  reviewCorrectJudge(item) === false,
                )
              "
              aria-hidden="true"
            >
              <svg viewBox="0 0 24 24">
                <path
                  :d="
                    reviewIconPath(
                      item,
                      answerFor(item).judge_value === false,
                      reviewCorrectJudge(item) === false,
                    )
                  "
                />
              </svg>
            </span>
          </label>
        </fieldset>

        <fieldset v-else-if="item.options.length" class="exercise-options">
          <legend class="visually-hidden">选择答案</legend>
          <label
            v-for="option in item.options"
            :key="option.key"
            class="exercise-option"
            :class="
              reviewOptionClass(
                item,
                answerFor(item).keys.includes(option.key),
                reviewCorrectKeys(item).includes(option.key),
              )
            "
          >
            <input
              :type="item.type === 'multiple_choice' ? 'checkbox' : 'radio'"
              :name="`review-choice-${item.plan_id}`"
              :checked="answerFor(item).keys.includes(option.key)"
              :disabled="Boolean(results[item.plan_id])"
              @change="toggleChoice(item, option.key)"
            />
            <span><strong>{{ option.key }}</strong>{{ option.text }}</span>
            <span
              v-if="
                answerFor(item).keys.includes(option.key) ||
                (reviewJudged(item) && reviewCorrectKeys(item).includes(option.key))
              "
              class="exercise-option__state"
              :class="
                reviewStateIconClass(
                  item,
                  answerFor(item).keys.includes(option.key),
                  reviewCorrectKeys(item).includes(option.key),
                )
              "
              aria-hidden="true"
            >
              <svg viewBox="0 0 24 24">
                <path
                  :d="
                    reviewIconPath(
                      item,
                      answerFor(item).keys.includes(option.key),
                      reviewCorrectKeys(item).includes(option.key),
                    )
                  "
                />
              </svg>
            </span>
          </label>
        </fieldset>

        <fieldset
          v-else-if="item.type === 'fill_blank' || item.type === 'code_fill'"
          class="exercise-blank wrong-review-blanks"
        >
          <legend class="visually-hidden">填写答案</legend>
          <label v-for="index in item.blank_count || 1" :key="index">
            第 {{ index }} 空
            <input
              type="text"
              :aria-label="`第 ${index} 空`"
              :value="answerFor(item).blanks[index - 1] ?? ''"
              :disabled="Boolean(results[item.plan_id])"
              autocomplete="off"
              @input="setBlank(item, index - 1, ($event.target as HTMLInputElement).value)"
            />
          </label>
        </fieldset>

        <fieldset
          v-else-if="item.type === 'short_answer' || item.type === 'coding'"
          class="exercise-subjective wrong-review-subjective"
        >
          <legend class="visually-hidden">
            {{ item.type === "coding" ? "请编写代码作答" : "请填写简答题答案" }}
          </legend>
          <label>
            {{ item.type === "coding" ? "代码作答" : "你的回答" }}
            <textarea
              v-if="item.type === 'coding'"
              :value="answerFor(item).text ?? ''"
              aria-label="代码编写题作答"
              class="exercise-code-editor"
              rows="8"
              spellcheck="false"
              :disabled="Boolean(results[item.plan_id])"
              @input="setText(item, ($event.target as HTMLTextAreaElement).value)"
            />
            <textarea
              v-else
              :value="answerFor(item).text ?? ''"
              aria-label="简答题作答"
              class="exercise-text-answer"
              rows="5"
              :disabled="Boolean(results[item.plan_id])"
              @input="setText(item, ($event.target as HTMLTextAreaElement).value)"
            />
          </label>
          <p class="helper-copy">
            {{
              item.type === "coding"
                ? REFERENCE_GRADE_HINT_CODING
                : REFERENCE_GRADE_HINT_TEXT
            }}
          </p>
        </fieldset>

        <p v-else class="helper-copy">当前题型暂不支持在线复习作答。</p>

        <p v-if="cardErrors[item.plan_id]" class="form-notice" role="alert">
          {{ cardErrors[item.plan_id] }}
        </p>

        <div
          v-if="results[item.plan_id]"
          class="review-result"
          :class="{ 'review-result--wrong': !results[item.plan_id]!.is_correct }"
          role="status"
        >
          <header>
            <div>
              <p class="section-label">本次复习结果</p>
              <h3 v-if="results[item.plan_id]!.reference_grade?.status === 'completed'">
                AI 参考评分 {{ results[item.plan_id]!.reference_grade?.score }} /
                {{ results[item.plan_id]!.reference_grade?.max_score }}
              </h3>
              <h3 v-else>{{ results[item.plan_id]!.is_correct ? "回答正确" : "回答错误" }}</h3>
            </div>
            <span class="review-result__score">{{ percent(results[item.plan_id]!.score) }}</span>
          </header>

          <section
            v-if="results[item.plan_id]!.reference_grade"
            class="reference-grade-detail"
          >
            <p class="reference-ai-notice">AI 参考评分，非教师评分；代码编写题不执行代码。</p>
            <p class="reference-rule">{{ REFERENCE_GRADE_RULE }}</p>
            <p v-if="results[item.plan_id]!.reference_grade?.reason">
              <strong>评分理由：</strong>{{ results[item.plan_id]!.reference_grade?.reason }}
            </p>
            <ol
              v-if="results[item.plan_id]!.reference_grade?.points?.length"
              class="reference-point-list"
              aria-label="参考要点"
            >
              <li
                v-for="(point, index) in results[item.plan_id]!.reference_grade?.points"
                :key="index"
                :class="{ 'is-hit': point.hit, 'is-miss': !point.hit }"
              >
                <span>{{ point.text }}</span>
                <em>
                  {{ point.hit ? "命中" : "未命中" }} · 相似度
                  {{ point.similarity.toFixed(3) }}
                </em>
              </li>
            </ol>
          </section>

          <dl class="wrong-answer-grid">
            <div>
              <dt>{{ isReferenceType(item.type) ? "参考答案：" : "正确答案：" }}</dt>
              <dd v-if="isReferenceType(item.type)">
                <ol
                  v-if="referencePointsOf(results[item.plan_id]!.correct_answer).length"
                  class="reference-point-list"
                  aria-label="参考答案要点"
                >
                  <li
                    v-for="(point, index) in referencePointsOf(results[item.plan_id]!.correct_answer)"
                    :key="index"
                  >
                    <span>{{ point }}</span>
                  </li>
                </ol>
                <pre
                  v-if="item.type === 'coding'"
                  class="result-code-block"
                >{{ referenceAnswerOf(results[item.plan_id]!.correct_answer) || "—" }}</pre>
                <span v-else class="reference-answer-text">{{ referenceAnswerOf(results[item.plan_id]!.correct_answer) || "—" }}</span>
              </dd>
              <dd v-else>{{ formatCorrectAnswer(results[item.plan_id]!.correct_answer) }}</dd>
            </div>
            <div>
              <dt>下一轮安排</dt>
              <dd>
                {{
                  results[item.plan_id]!.wrong_status === "mastered"
                    ? "已掌握，已移出错题本"
                    : `下一轮复习：${results[item.plan_id]!.next_due_date}`
                }}
              </dd>
            </div>
          </dl>

          <div class="wrong-analysis">
            <span>解析</span>
            <p>{{ results[item.plan_id]!.analysis || "暂无解析" }}</p>
          </div>

          <details
            v-if="results[item.plan_id]!.attribution"
            class="wrong-card__reason"
          >
            <summary>归因与巩固建议</summary>
            <AttributionPanel
              :attribution="results[item.plan_id]!.attribution"
            />
          </details>

          <section
            v-if="results[item.plan_id]!.mastery_changes.length"
            class="review-mastery"
          >
            <h4>掌握度变化</h4>
            <div class="review-mastery__grid">
              <div
                v-for="change in results[item.plan_id]!.mastery_changes"
                :key="`${change.knowledge_point_id}-${change.bloom_level}`"
              >
                <strong>{{ change.knowledge_point_name }}</strong>
                <span>
                  {{ bloomLabel(change.bloom_level) }} ·
                  {{ percent(change.before_value) }} → {{ percent(change.after_value) }}
                </span>
                <small>滑窗正确率 {{ percent(change.window_rate) }}</small>
              </div>
            </div>
          </section>

          <QuestionTutor
            :key="`tutor-${item.plan_id}`"
            :exercise-id="results[item.plan_id]!.exercise_id"
            :question-id="item.question_id"
          />

          <button
            class="secondary-action"
            type="button"
            @click="dismissReview(item.plan_id)"
          >
            完成并收起
          </button>
        </div>

        <footer v-else class="wrong-review-card__foot">
          <p class="helper-copy">
            提交前不展示标准答案；确认作答后结果会保留在当前题卡中。
          </p>
          <button
            class="primary-action"
            type="button"
            :disabled="Boolean(submitting[item.plan_id])"
            @click="submitReview(item)"
          >
            {{
              submitting[item.plan_id]
                ? item.type === "short_answer" || item.type === "coding"
                  ? "AI 参考评分中…"
                  : "正在提交…"
                : "提交复习"
            }}
          </button>
        </footer>
      </article>

      <EmptyState
        v-if="!reviews.length && !loading"
        class="kb-card wrong-empty"
        icon="check"
        title="今天没有到期复习"
        description="完成今日安排后，下一轮计划会按答题结果自动生成。"
      >
        <RouterLink class="secondary-action" to="/generate">去智能出题</RouterLink>
      </EmptyState>
    </section>

    <VariantGenerationDialog
      v-if="variantWrong"
      :key="variantWrong.id"
      :wrong="variantWrong"
      @close="variantWrong = null"
      @created="variantCreated"
    />
  </section>
  <ConfirmDialog
    :open="pendingRemove !== null"
    title="移出错题本？"
    confirm-text="移出错题本"
    cancel-text="取消"
    danger
    :busy="Boolean(pendingRemove && busy[pendingRemove.id])"
    @confirm="confirmRemove"
    @cancel="pendingRemove = null"
  >
    <p>移出后该题不再进入复习计划，此操作不影响掌握度。</p>
  </ConfirmDialog>
</template>
