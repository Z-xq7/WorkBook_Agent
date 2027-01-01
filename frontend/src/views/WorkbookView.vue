<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";

import {
  OBJECTIVE_QUESTION_TYPES,
  QUESTION_TYPE_LABELS,
  type ObjectiveQuestionType,
} from "@/api/generation";
import { ApiError } from "@/api/http";
import { listTree } from "@/api/knowledge";
import type { BloomLevel, Difficulty, KnowledgeTree } from "@/api/knowledge";
import {
  createWorkbookExercise,
  listWorkbookCandidates,
  previewWorkbook,
  type PaperCandidateItem,
  type PaperCandidateRequest,
  type PaperPreview,
  type PaperPreviewRequest,
  type PaperStrategy,
} from "@/api/workbooks";
import { useOptionalUserSettings } from "@/stores/userSettings";
import QuestionStem from "@/components/QuestionStem.vue";
import CourseContextField from "@/components/CourseContextField.vue";
import PaperPreviewPanel from "@/components/workbook/PaperPreview.vue";

type ScopeMode = "all" | "chapter" | "point";

const DEFAULT_TOTAL_COUNT = 15;
const TOTAL_COUNT_MIN = 5;
const TOTAL_COUNT_MAX = 30;
const CANDIDATE_PAGE_SIZE = 20;

const STRATEGY_OPTIONS: {
  value: PaperStrategy;
  label: string;
  description: string;
  icon: string[];
}[] = [
  {
    value: "mastery_driven",
    label: "掌握度驱动",
    description: "优先补薄弱考点，并兼顾题目难度",
    icon: [
      "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z",
      "M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10Z",
      "M12 13a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z",
    ],
  },
  {
    value: "difficulty_gradient",
    label: "难度梯度",
    description: "从基础到综合按 50 / 35 / 15 配比",
    icon: ["M4 19h16", "M5 19v-5h4v5", "M10 19V9h4v10", "M15 19V4h4v15"],
  },
  {
    value: "random",
    label: "随机组卷",
    description: "在所选范围内随机抽题",
    icon: [
      "M4 7h3c4 0 6 10 10 10h3",
      "m17 14 3 3-3 3",
      "M4 17h3c1.5 0 2.8-1.4 4-3.5",
      "M13 9.5C14.2 8.4 15.5 7 17 7h3",
      "m17 4 3 3-3 3",
    ],
  },
];

const STRATEGY_LABELS: Record<PaperStrategy, string> = {
  mastery_driven: "掌握度驱动",
  difficulty_gradient: "难度梯度",
  random: "随机组卷",
};

const DIFFICULTY_LABELS: Record<Difficulty, string> = {
  basic: "基础",
  intermediate: "提高",
  advanced: "综合",
};

const DIFFICULTY_ORDER: Difficulty[] = ["basic", "intermediate", "advanced"];

const BLOOM_LABELS: Record<BloomLevel, string> = {
  remember: "记忆",
  understand: "理解",
  apply: "应用",
  analyze: "分析",
};

const SOURCE_LABELS: Record<string, string> = {
  shared: "共享题库",
  personal: "个人题库",
};

const router = useRouter();
const tree = ref<KnowledgeTree>({ subjects: [], relations: [] });
const treeLoading = ref(false);
const treeError = ref("");

const selectedSubjectId = ref("");
const scopeMode = ref<ScopeMode>("all");
const selectedChapterIds = ref<string[]>([]);
const selectedPointIds = ref<string[]>([]);
const strategy = ref<PaperStrategy>("mastery_driven");
const selectedStrategyOption = computed(
  () => STRATEGY_OPTIONS.find((option) => option.value === strategy.value) ?? STRATEGY_OPTIONS[0]!,
);
const userSettings = useOptionalUserSettings();
const totalCountTouched = ref(false);
const totalCountInput = ref<number | string>(DEFAULT_TOTAL_COUNT);

function applyDefaultTotalCount(): void {
  if (totalCountTouched.value || !userSettings?.loaded) return;
  totalCountInput.value = userSettings.preferences.default_question_count;
}

applyDefaultTotalCount();
if (userSettings) {
  watch(
    () => [
      userSettings.loaded,
      userSettings.preferences.default_question_count,
    ],
    () => {
      applyDefaultTotalCount();
    },
  );
}

const previewing = ref(false);
const confirming = ref(false);
const updatingPreview = ref(false);
const previewError = ref("");
const confirmError = ref("");
const adjustError = ref("");
const preview = ref<PaperPreview | null>(null);
const lastRequest = ref<PaperPreviewRequest | null>(null);
const idempotencyKey = ref("");
const manualAdjusted = ref(false);

const candidatesOpen = ref(false);
const candidatesLoading = ref(false);
const candidatesError = ref("");
const candidates = ref<PaperCandidateItem[]>([]);
const candidateTotal = ref(0);
const candidatePage = ref(1);
const candidateKpId = ref("");
const candidateDifficulty = ref<"" | Difficulty>("");
const candidateType = ref<"" | ObjectiveQuestionType>("");
const candidateKeyword = ref("");
const appliedFilters = ref({
  knowledgePointId: "",
  difficulty: "" as "" | Difficulty,
  type: "" as "" | ObjectiveQuestionType,
  keyword: "",
});
let candidateRequestSerial = 0;
let selectionSerial = 0;

const activeSubjects = computed(() =>
  tree.value.subjects.filter((subject) => subject.is_active),
);

const currentSubject = computed(
  () =>
    activeSubjects.value.find(
      (subject) => subject.id === selectedSubjectId.value,
    ) ?? null,
);

const chapterOptions = computed(() =>
  (currentSubject.value?.chapters ?? []).filter(
    (chapter) =>
      chapter.is_active &&
      (chapter.knowledge_points ?? []).some((point) => point.is_active),
  ),
);

const pointGroups = computed(() =>
  chapterOptions.value.map((chapter) => ({
    chapter,
    points: (chapter.knowledge_points ?? []).filter((point) => point.is_active),
  })),
);

const expandedPointChapters = ref<Set<string>>(new Set());
const pointQuery = ref("");
const normalizedPointQuery = computed(() => pointQuery.value.trim().toLowerCase());

const filteredPointGroups = computed(() => {
  const keyword = normalizedPointQuery.value;
  if (!keyword) return pointGroups.value;
  return pointGroups.value
    .map((group) => {
      const chapterMatches =
        group.chapter.name.toLowerCase().includes(keyword) ||
        group.chapter.code.toLowerCase().includes(keyword);
      const points = chapterMatches
        ? group.points
        : group.points.filter(
            (point) =>
              point.name.toLowerCase().includes(keyword) ||
              point.code.toLowerCase().includes(keyword),
          );
      return { chapter: group.chapter, points };
    })
    .filter((group) => group.points.length > 0);
});

const filteredPointCount = computed(() =>
  filteredPointGroups.value.reduce(
    (total, group) => total + group.points.length,
    0,
  ),
);

/** 默认展开第一个章节；切换课程或章节列表变化时清理已不存在的展开项。 */
watch(
  pointGroups,
  (groups) => {
    const ids = groups.map((group) => group.chapter.id);
    const next = new Set(
      [...expandedPointChapters.value].filter((id) => ids.includes(id)),
    );
    if (next.size === 0 && ids[0]) next.add(ids[0]);
    expandedPointChapters.value = next;
  },
  { immediate: true },
);

function togglePointChapter(chapterId: string): void {
  const next = new Set(expandedPointChapters.value);
  if (next.has(chapterId)) next.delete(chapterId);
  else next.add(chapterId);
  expandedPointChapters.value = next;
}

function pointChapterSelected(group: { points: { id: string }[] }): boolean {
  return (
    group.points.length > 0 &&
    group.points.every((point) => selectedPointIds.value.includes(point.id))
  );
}

function togglePointChapterSelection(group: {
  points: { id: string }[];
}): void {
  const ids = group.points.map((point) => point.id);
  if (pointChapterSelected(group)) {
    selectedPointIds.value = selectedPointIds.value.filter(
      (id) => !ids.includes(id),
    );
  } else {
    selectedPointIds.value = [...new Set([...selectedPointIds.value, ...ids])];
  }
}

const selectedPoints = computed(() =>
  pointGroups.value
    .flatMap((group) => group.points)
    .filter((point) => selectedPointIds.value.includes(point.id)),
);

function removeSelectedPoint(pointId: string): void {
  selectedPointIds.value = selectedPointIds.value.filter((id) => id !== pointId);
}

const totalCount = computed<number | null>(() => {
  const value = totalCountInput.value;
  if (
    typeof value === "number" &&
    Number.isInteger(value) &&
    value >= TOTAL_COUNT_MIN &&
    value <= TOTAL_COUNT_MAX
  ) {
    return value;
  }
  return null;
});

const totalCountValid = computed(() => totalCount.value !== null);

function adjustTotalCount(step: number): void {
  const current = totalCount.value ?? DEFAULT_TOTAL_COUNT;
  totalCountInput.value = Math.max(
    TOTAL_COUNT_MIN,
    Math.min(TOTAL_COUNT_MAX, current + step),
  );
  totalCountTouched.value = true;
}

const currentSubjectName = computed(
  () =>
    activeSubjects.value.find((subject) => subject.id === selectedSubjectId.value)
      ?.name ?? "未选择课程",
);
const previewTypeBreakdown = computed(() => {
  const counts = new Map<ObjectiveQuestionType, number>();
  for (const item of preview.value?.items ?? []) {
    counts.set(item.type, (counts.get(item.type) ?? 0) + 1);
  }
  return OBJECTIVE_QUESTION_TYPES.map((type) => ({
    label: QUESTION_TYPE_LABELS[type] ?? type,
    count: counts.get(type) ?? 0,
  }));
});
const previewDifficultyBreakdown = computed(() =>
  DIFFICULTY_ORDER.map((difficulty) => ({
    label: DIFFICULTY_LABELS[difficulty],
    count: preview.value?.report.difficulty.actual[difficulty] ?? 0,
  })),
);
const previewStatusLabel = computed(() => {
  if (previewing.value) return "正在组卷";
  if (!preview.value) return "当前配置";
  return preview.value.report.shortfall > 0 ? "存在缺口" : "已生成";
});
const previewStatusTone = computed<"neutral" | "success" | "warning">(() => {
  if (previewing.value) return "warning";
  if (!preview.value) return "neutral";
  return preview.value.report.shortfall > 0 ? "warning" : "success";
});
const scopeSummary = computed(() => {
  if (scopeMode.value === "chapter") {
    return `已选 ${selectedChapterIds.value.length} 个章节`;
  }
  if (scopeMode.value === "point") {
    return `已选 ${selectedPointIds.value.length} 个考点`;
  }
  return "全课程";
});

const scopeSelectionValid = computed(() => {
  if (scopeMode.value === "all") {
    return true;
  }
  if (scopeMode.value === "chapter") {
    return selectedChapterIds.value.length > 0;
  }
  return selectedPointIds.value.length > 0;
});

const scopeHint = computed(() => {
  if (scopeMode.value === "chapter" && selectedChapterIds.value.length === 0) {
    return "请至少选择 1 个章节。";
  }
  if (scopeMode.value === "point" && selectedPointIds.value.length === 0) {
    return "请至少选择 1 个考点。";
  }
  return "";
});

const formDisabled = computed(
  () => previewing.value || confirming.value || updatingPreview.value,
);

const canPreview = computed(
  () =>
    Boolean(selectedSubjectId.value) &&
    totalCountValid.value &&
    scopeSelectionValid.value &&
    !formDisabled.value,
);

const canConfirm = computed(
  () =>
    Boolean(preview.value && preview.value.items.length > 0) &&
    !confirming.value &&
    !previewing.value &&
    !updatingPreview.value,
);

const reachedTarget = computed(() => {
  if (!preview.value) return false;
  return preview.value.items.length >= preview.value.total_count;
});

const candidatePages = computed(() =>
  Math.max(1, Math.ceil(candidateTotal.value / CANDIDATE_PAGE_SIZE)),
);

const coveredInScopeCount = computed(
  () =>
    preview.value?.report.kp_allocations.filter(
      (item) => item.in_scope && item.actual > 0,
    ).length ?? 0,
);

const boostedAllocations = computed(
  () =>
    preview.value?.report.kp_allocations.filter(
      (item) => item.prerequisite_boosted,
    ) ?? [],
);

const hasGap = computed(() => {
  if (!preview.value) {
    return false;
  }
  return (
    preview.value.report.shortfall > 0 ||
    preview.value.report.uncovered_kps.length > 0
  );
});

function freshIdempotencyKey(): string {
  const uuid = globalThis.crypto?.randomUUID?.();
  if (uuid) {
    return uuid.replaceAll("-", "");
  }
  const suffix = Math.random().toString(36).slice(2).padEnd(16, "0");
  return `${Date.now().toString(36)}-${suffix}`;
}

function difficultySummary(
  counts: Record<Difficulty, number> | null,
): string {
  if (!counts) {
    return "—";
  }
  return DIFFICULTY_ORDER.map(
    (key) => `${DIFFICULTY_LABELS[key]} ${counts[key] ?? 0} 题`,
  ).join("、");
}

function resetCandidateFilters(): void {
  candidateKpId.value = "";
  candidateDifficulty.value = "";
  candidateType.value = "";
  candidateKeyword.value = "";
  appliedFilters.value = {
    knowledgePointId: "",
    difficulty: "",
    type: "",
    keyword: "",
  };
}

function closeCandidates(resetFilters = false): void {
  candidatesOpen.value = false;
  candidates.value = [];
  candidateTotal.value = 0;
  candidatePage.value = 1;
  candidatesError.value = "";
  candidatesLoading.value = false;
  candidateRequestSerial += 1;
  if (resetFilters) resetCandidateFilters();
}

function clearResult(): void {
  selectionSerial += 1;
  previewing.value = false;
  updatingPreview.value = false;
  preview.value = null;
  lastRequest.value = null;
  idempotencyKey.value = "";
  previewError.value = "";
  confirmError.value = "";
  adjustError.value = "";
  manualAdjusted.value = false;
  closeCandidates(true);
}

function onSubjectChange(): void {
  scopeMode.value = "all";
  selectedChapterIds.value = [];
  selectedPointIds.value = [];
  pointQuery.value = "";
  expandedPointChapters.value = new Set();
}

async function loadTree(): Promise<void> {
  treeLoading.value = true;
  treeError.value = "";
  try {
    const result = await listTree();
    const subjects = result.subjects.filter((subject) => subject.is_active);
    tree.value = result;
    if (!subjects.some((subject) => subject.id === selectedSubjectId.value)) {
      selectedSubjectId.value = subjects[0]?.id ?? "";
    }
  } catch (reason) {
    treeError.value =
      reason instanceof ApiError
        ? reason.message
        : "课程与考点加载失败，请稍后重试";
    tree.value = { subjects: [], relations: [] };
    selectedSubjectId.value = "";
  } finally {
    treeLoading.value = false;
  }
}

function buildRequest(): PaperPreviewRequest | null {
  if (!selectedSubjectId.value || totalCount.value === null) {
    return null;
  }
  return {
    subject_id: selectedSubjectId.value,
    strategy: strategy.value,
    total_count: totalCount.value,
    chapter_ids:
      scopeMode.value === "chapter" ? [...selectedChapterIds.value] : [],
    knowledge_point_ids:
      scopeMode.value === "point" ? [...selectedPointIds.value] : [],
  };
}

async function runPreview(): Promise<void> {
  if (!canPreview.value) {
    return;
  }
  const request = buildRequest();
  if (!request) {
    return;
  }
  const current = ++selectionSerial;
  previewing.value = true;
  previewError.value = "";
  confirmError.value = "";
  adjustError.value = "";
  try {
    const result = await previewWorkbook(request);
    if (current !== selectionSerial) return;
    preview.value = result;
    lastRequest.value = request;
    manualAdjusted.value = false;
    idempotencyKey.value = freshIdempotencyKey();
    closeCandidates(true);
  } catch (reason) {
    if (current !== selectionSerial) return;
    preview.value = null;
    lastRequest.value = null;
    idempotencyKey.value = "";
    previewError.value =
      reason instanceof ApiError
        ? reason.message
        : "组卷预览失败，请稍后重试";
  } finally {
    if (current === selectionSerial) {
      previewing.value = false;
    }
  }
}

async function applySelection(questionIds: string[]): Promise<boolean> {
  if (
    !preview.value ||
    !lastRequest.value ||
    previewing.value ||
    confirming.value ||
    updatingPreview.value
  ) {
    return false;
  }
  const request = lastRequest.value;
  const current = ++selectionSerial;
  updatingPreview.value = true;
  adjustError.value = "";
  confirmError.value = "";
  try {
    const result = await previewWorkbook({ ...request, question_ids: questionIds });
    if (current !== selectionSerial) return false;
    preview.value = result;
    manualAdjusted.value = true;
    idempotencyKey.value = freshIdempotencyKey();
    if (candidatesOpen.value) {
      candidateRequestSerial += 1;
      candidatesLoading.value = false;
    }
    return true;
  } catch (reason) {
    if (current !== selectionSerial) return false;
    adjustError.value =
      reason instanceof ApiError
        ? reason.message
        : "更新组卷预览失败，请稍后重试";
    return false;
  } finally {
    if (current === selectionSerial) {
      updatingPreview.value = false;
    }
  }
}

async function moveItem(index: number, offset: number): Promise<void> {
  if (!preview.value) return;
  const target = index + offset;
  if (target < 0 || target >= preview.value.items.length) return;
  const ids = preview.value.items.map((item) => item.question_id);
  const current = ids[index];
  const swap = ids[target];
  if (!current || !swap) return;
  ids[index] = swap;
  ids[target] = current;
  const ok = await applySelection(ids);
  if (ok && candidatesOpen.value) void loadCandidates(1);
}

async function removeItem(index: number): Promise<void> {
  if (!preview.value || preview.value.items.length <= 1) return;
  const ids = preview.value.items.map((item) => item.question_id);
  ids.splice(index, 1);
  const ok = await applySelection(ids);
  if (ok && candidatesOpen.value) void loadCandidates(1);
}

async function restoreAuto(): Promise<void> {
  if (
    !preview.value ||
    !lastRequest.value ||
    previewing.value ||
    confirming.value ||
    updatingPreview.value
  ) {
    return;
  }
  const request = lastRequest.value;
  const current = ++selectionSerial;
  updatingPreview.value = true;
  adjustError.value = "";
  confirmError.value = "";
  try {
    const result = await previewWorkbook({ ...request });
    if (current !== selectionSerial) return;
    preview.value = result;
    manualAdjusted.value = false;
    idempotencyKey.value = freshIdempotencyKey();
    closeCandidates(true);
  } catch (reason) {
    if (current !== selectionSerial) return;
    adjustError.value =
      reason instanceof ApiError
        ? reason.message
        : "恢复自动组卷失败，请稍后重试";
  } finally {
    if (current === selectionSerial) {
      updatingPreview.value = false;
    }
  }
}

function buildCandidateRequest(page: number): PaperCandidateRequest | null {
  if (!preview.value || !lastRequest.value) return null;
  const keyword = appliedFilters.value.keyword.trim();
  return {
    ...lastRequest.value,
    question_ids: preview.value.items.map((item) => item.question_id),
    knowledge_point_id: appliedFilters.value.knowledgePointId || null,
    difficulty: appliedFilters.value.difficulty || null,
    type: appliedFilters.value.type || null,
    keyword: keyword ? keyword : null,
    page,
    size: CANDIDATE_PAGE_SIZE,
  };
}

async function loadCandidates(page: number): Promise<void> {
  const request = buildCandidateRequest(page);
  if (!request) return;
  const serial = ++candidateRequestSerial;
  candidatesLoading.value = true;
  candidatesError.value = "";
  try {
    const result = await listWorkbookCandidates(request);
    if (serial !== candidateRequestSerial) return;
    candidates.value = result.items;
    candidateTotal.value = result.total;
    candidatePage.value = result.page;
  } catch (reason) {
    if (serial !== candidateRequestSerial) return;
    candidatesError.value =
      reason instanceof ApiError
        ? reason.message
        : "加载候选题失败，请稍后重试";
  } finally {
    if (serial === candidateRequestSerial) {
      candidatesLoading.value = false;
    }
  }
}

function toggleCandidates(): void {
  if (!preview.value) return;
  if (candidatesOpen.value) {
    closeCandidates();
    return;
  }
  candidatesOpen.value = true;
  void loadCandidates(1);
}

function queryCandidates(): void {
  appliedFilters.value = {
    knowledgePointId: candidateKpId.value,
    difficulty: candidateDifficulty.value,
    type: candidateType.value,
    keyword: candidateKeyword.value,
  };
  void loadCandidates(1);
}

function retryCandidates(): void {
  void loadCandidates(candidatePage.value);
}

function previousCandidatesPage(): void {
  if (candidatePage.value > 1) void loadCandidates(candidatePage.value - 1);
}

function nextCandidatesPage(): void {
  if (candidatePage.value < candidatePages.value) {
    void loadCandidates(candidatePage.value + 1);
  }
}

async function addCandidate(item: PaperCandidateItem): Promise<void> {
  if (!preview.value || reachedTarget.value) return;
  if (preview.value.items.some((row) => row.question_id === item.question_id)) {
    return;
  }
  const ids = [
    ...preview.value.items.map((row) => row.question_id),
    item.question_id,
  ];
  const ok = await applySelection(ids);
  if (ok) {
    void loadCandidates(1);
  }
}

async function confirmCreate(): Promise<void> {
  if (!canConfirm.value || !preview.value || !lastRequest.value) {
    return;
  }
  confirming.value = true;
  confirmError.value = "";
  const key = idempotencyKey.value || freshIdempotencyKey();
  idempotencyKey.value = key;
  try {
    const created = await createWorkbookExercise(
      {
        ...lastRequest.value,
        question_ids: preview.value.items.map((item) => item.question_id),
      },
      key,
    );
    await router.push({ path: `/exercises/${created.exercise_id}` });
  } catch (reason) {
    confirmError.value =
      reason instanceof ApiError
        ? reason.message
        : "创建组卷练习失败，请稍后重试";
    if (reason instanceof ApiError && reason.code === "PAPER_QUESTION_UNAVAILABLE") {
      preview.value = null;
      lastRequest.value = null;
      idempotencyKey.value = "";
    }
  } finally {
    confirming.value = false;
  }
}

watch(
  [
    selectedSubjectId,
    scopeMode,
    selectedChapterIds,
    selectedPointIds,
    strategy,
    totalCountInput,
  ],
  clearResult,
  { deep: true },
);

onMounted(() => {
  void loadTree();
});
</script>

<template>
  <section class="workbook-workspace" aria-labelledby="workbook-title">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">练习册生成</p>
        <h1 id="workbook-title">自动组卷</h1>
        <p class="page-positioning">按课程、考点与题型条件组卷</p>
      </div>
    </div>

    <p v-if="treeLoading" class="loading-line" role="status">
      正在加载组卷条件…
    </p>

    <div v-else-if="treeError" class="workbook-load-error">
      <p class="form-notice" role="alert">{{ treeError }}</p>
      <button class="secondary-action" type="button" @click="loadTree">
        重新加载
      </button>
    </div>

    <p v-else-if="activeSubjects.length === 0" class="generation-empty-note">
      当前没有启用的课程，请联系管理员先在知识体系中建立课程和考点。
    </p>

    <div v-else class="workbook-layout">
      <form
        class="kb-card workbook-form"
        aria-labelledby="workbook-form-title"
        novalidate
        @submit.prevent="runPreview"
      >
        <header class="workspace-section-heading">
          <div>
            <h2 id="workbook-form-title">配置组卷条件</h2>
          </div>
        </header>

        <CourseContextField
          id="workbook-subject"
          v-model="selectedSubjectId"
          :subjects="activeSubjects"
          :disabled="formDisabled"
          @change="onSubjectChange"
        />

        <fieldset class="workbook-fieldset">
          <legend>组卷范围</legend>
          <div class="workbook-scope-modes">
            <label
              class="workbook-radio-chip"
              :class="{ 'workbook-radio-chip--selected': scopeMode === 'all' }"
            >
              <input
                v-model="scopeMode"
                type="radio"
                name="workbook-scope-mode"
                value="all"
                :disabled="formDisabled"
              />
              <span>全课程</span>
            </label>
            <label
              class="workbook-radio-chip"
              :class="{
                'workbook-radio-chip--selected': scopeMode === 'chapter',
              }"
            >
              <input
                v-model="scopeMode"
                type="radio"
                name="workbook-scope-mode"
                value="chapter"
                :disabled="formDisabled"
              />
              <span>按章节</span>
            </label>
            <label
              class="workbook-radio-chip"
              :class="{
                'workbook-radio-chip--selected': scopeMode === 'point',
              }"
            >
              <input
                v-model="scopeMode"
                type="radio"
                name="workbook-scope-mode"
                value="point"
                :disabled="formDisabled"
              />
              <span>按考点</span>
            </label>
          </div>

          <div v-if="scopeMode === 'chapter'" class="workbook-scope-panel">
            <p v-if="chapterOptions.length === 0" class="generation-empty-note">
              该课程还没有启用的考点。
            </p>
            <div v-else class="workbook-check-grid">
              <label
                v-for="chapter in chapterOptions"
                :key="chapter.id"
                class="workbook-check-option"
                :class="{
                  'workbook-check-option--selected': selectedChapterIds.includes(
                    chapter.id,
                  ),
                }"
              >
                <input
                  v-model="selectedChapterIds"
                  type="checkbox"
                  name="workbook-chapter"
                  :value="chapter.id"
                  :disabled="formDisabled"
                />
                <span>
                  <strong>{{ chapter.name }}</strong>
                  <small>{{ chapter.code }}</small>
                </span>
              </label>
            </div>
            <p v-if="scopeHint" class="field-hint workbook-required-hint">
              {{ scopeHint }}
            </p>
          </div>

          <div v-else-if="scopeMode === 'point'" class="workbook-scope-panel">
            <p v-if="pointGroups.length === 0" class="generation-empty-note">
              该课程还没有启用的考点。
            </p>
            <template v-else>
              <div class="generation-point-search">
                <label class="generation-point-search__field">
                  <svg
                    viewBox="0 0 24 24"
                    width="16"
                    height="16"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="2"
                    stroke-linecap="round"
                    aria-hidden="true"
                  >
                    <circle cx="11" cy="11" r="6.5" />
                    <path d="m16 16 4 4" />
                  </svg>
                  <input
                    v-model="pointQuery"
                    type="search"
                    name="workbook-point-search"
                    aria-label="搜索考点"
                    placeholder="搜索考点名称或编码"
                    autocomplete="off"
                    :disabled="formDisabled"
                    @keydown.enter.prevent
                  />
                </label>
                <span
                  v-if="normalizedPointQuery"
                  class="generation-point-search__count"
                >
                  匹配 {{ filteredPointCount }} 个考点
                </span>
              </div>
              <div class="generation-points-scroll" tabindex="-1">
                <p
                  v-if="filteredPointGroups.length === 0"
                  class="generation-empty-note"
                >
                  没有匹配的考点，请换个关键词。
                </p>
                <div
                  v-for="group in filteredPointGroups"
                  :key="group.chapter.id"
                  class="generation-chapter"
                >
                  <div class="generation-chapter__head">
                    <button
                      type="button"
                      :aria-expanded="
                        normalizedPointQuery
                          ? true
                          : expandedPointChapters.has(group.chapter.id)
                      "
                      :disabled="formDisabled"
                      @click="togglePointChapter(group.chapter.id)"
                    >
                      <svg aria-hidden="true" viewBox="0 0 24 24">
                        <path d="m8 10 4 4 4-4" />
                      </svg>
                      <strong>{{ group.chapter.name }}</strong>
                      <small>{{ group.points.length }} 个考点</small>
                    </button>
                    <label>
                      <input
                        type="checkbox"
                        :checked="pointChapterSelected(group)"
                        :disabled="formDisabled"
                        @change="togglePointChapterSelection(group)"
                      />
                      <span>全选本章</span>
                    </label>
                  </div>
                  <div
                    v-show="
                      normalizedPointQuery ||
                      expandedPointChapters.has(group.chapter.id)
                    "
                    class="generation-point-grid"
                  >
                    <label
                      v-for="point in group.points"
                      :key="point.id"
                      class="workbook-check-option"
                      :class="{
                        'workbook-check-option--selected':
                          selectedPointIds.includes(point.id),
                      }"
                    >
                      <input
                        v-model="selectedPointIds"
                        type="checkbox"
                        name="workbook-point"
                        :value="point.id"
                        :disabled="formDisabled"
                      />
                      <span>
                        <strong>{{ point.name }}</strong>
                        <small>{{ point.code }}</small>
                      </span>
                    </label>
                  </div>
                </div>
              </div>
              <div
                v-if="selectedPoints.length > 0"
                class="generation-selected-points"
                aria-label="已选考点"
              >
                <strong>已选 {{ selectedPoints.length }} 个</strong>
                <button
                  v-for="point in selectedPoints"
                  :key="point.id"
                  type="button"
                  :aria-label="`移除考点 ${point.name}`"
                  :disabled="formDisabled"
                  @click="removeSelectedPoint(point.id)"
                >
                  {{ point.name }}
                  <span aria-hidden="true">×</span>
                </button>
              </div>
            </template>
            <p v-if="scopeHint" class="field-hint workbook-required-hint">
              {{ scopeHint }}
            </p>
          </div>
        </fieldset>

        <fieldset class="workbook-fieldset">
          <legend>组卷策略</legend>
          <div class="workbook-strategy-list">
            <label
              v-for="option in STRATEGY_OPTIONS"
              :key="option.value"
              class="workbook-strategy-option"
              :class="{
                'workbook-strategy-option--selected':
                  strategy === option.value,
              }"
            >
              <input
                v-model="strategy"
                type="radio"
                name="workbook-strategy"
                :value="option.value"
                :disabled="formDisabled"
              />
              <svg
                class="workbook-strategy-icon"
                viewBox="0 0 24 24"
                aria-hidden="true"
              >
                <path
                  v-for="(path, index) in option.icon"
                  :key="index"
                  :d="path"
                />
              </svg>
              <span>
                <strong>{{ option.label }}</strong>
              </span>
            </label>
          </div>
          <p class="workbook-strategy-note">{{ selectedStrategyOption.description }}</p>
        </fieldset>

        <div class="workbook-total-row">
          <div class="workbook-total-field">
            <label class="knowledge-field" for="workbook-total-count">
              <span>总题量</span>
              <span class="workbook-count-input workbook-total-stepper">
                <button
                  type="button"
                  aria-label="减少总题量"
                  :disabled="formDisabled || (totalCount ?? 0) <= TOTAL_COUNT_MIN"
                  @click="adjustTotalCount(-1)"
                >−</button>
                <input
                  id="workbook-total-count"
                  v-model.number="totalCountInput"
                  type="number"
                  name="total_count"
                  :min="TOTAL_COUNT_MIN"
                  :max="TOTAL_COUNT_MAX"
                  step="1"
                  :disabled="formDisabled"
                  :aria-invalid="!totalCountValid"
                  @input="totalCountTouched = true"
                />
                <button
                  type="button"
                  aria-label="增加总题量"
                  :disabled="formDisabled || (totalCount ?? TOTAL_COUNT_MAX) >= TOTAL_COUNT_MAX"
                  @click="adjustTotalCount(1)"
                >+</button>
              </span>
            </label>
            <p v-if="!totalCountValid" class="field-error" role="alert">
              总题量需为 5–30 的整数。
            </p>
          </div>
          <button
            class="primary-action workbook-preview-button"
            type="submit"
            :disabled="!canPreview"
          >
            {{ previewing ? "正在组卷…" : "预览组卷" }}
          </button>
        </div>

      </form>

      <div class="workbook-result-column">
        <p v-if="previewError" class="form-notice" role="alert">
          {{ previewError }}
        </p>
        <p v-if="confirmError" class="form-notice" role="alert">
          {{ confirmError }}
        </p>
        <p v-if="adjustError" class="form-notice" role="alert">
          {{ adjustError }}
        </p>

        <PaperPreviewPanel
          v-if="previewing || preview"
          :subject-name="
            preview?.subject.name ?? currentSubjectName
          "
          paper-kind="自动组卷"
          :count="
            preview?.report.actual_count ?? totalCount ?? 0
          "
          :target-count="
            preview?.report.target_count ?? totalCount
          "
          :type-breakdown="previewTypeBreakdown"
          :difficulty-breakdown="previewDifficultyBreakdown"
          :strategy-label="
            STRATEGY_LABELS[preview?.strategy ?? strategy]
          "
          :scope-label="scopeSummary"
          :status-label="previewStatusLabel"
          :status-tone="previewStatusTone"
          context="auto"
          :loading="previewing"
        />

        <div
          v-else
          class="kb-card workbook-preview-placeholder"
        >
          <span class="workbook-preview-placeholder__icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M6 3.5h9l4 4v13H6z" />
              <path d="M14.5 3.5v4h4" />
              <path d="M9 12h6M9 15.5h4" />
            </svg>
          </span>
          <strong>配置左侧条件后生成卷面预览</strong>
          <p>点击“预览组卷”后会展示真实题量、题型与难度配比。</p>
          <span class="workbook-preview-placeholder__plan">
            {{ totalCountValid ? `计划题量 ${totalCount} 题` : "计划题量待填写" }}
          </span>
        </div>

        <section
          v-if="previewing"
          class="kb-card workbook-preview-skeleton"
          role="status"
          aria-label="正在生成组卷预览"
        >
          <header class="workspace-section-heading">
            <div>
              <p class="section-label">组卷结果</p>
              <h2>正在生成组卷预览…</h2>
            </div>
          </header>
          <div class="workbook-skeleton-line workbook-skeleton-line--summary"></div>
          <div class="workbook-skeleton-grid">
            <span v-for="index in 4" :key="index" class="workbook-skeleton-block"></span>
          </div>
          <div class="workbook-skeleton-list">
            <span v-for="index in 3" :key="index" class="workbook-skeleton-line"></span>
          </div>
        </section>

        <section
          v-if="preview && !previewing"
          class="kb-card workbook-preview"
          aria-labelledby="workbook-preview-title"
        >
          <header class="workspace-section-heading">
            <div>
              <p class="section-label">组卷结果</p>
              <h2 id="workbook-preview-title">组卷预览</h2>
            </div>
            <span class="tag indigo">
              {{ STRATEGY_LABELS[preview.strategy] }}
            </span>
          </header>

          <div class="workbook-summary" aria-label="组卷概要">
            <span class="workbook-summary__stat">
              可组 {{ preview.report.actual_count }}/{{ preview.report.target_count }} 题
            </span>
            <span class="workbook-summary__offline">本次为题库组卷（离线模式）</span>
            <dl class="workbook-pool-metrics" aria-label="题库可用数量">
              <div>
                <dt>可用</dt>
                <dd>{{ preview.report.pool.available }} 题</dd>
              </div>
              <div>
                <dt>共享</dt>
                <dd>{{ preview.report.pool.shared }} 题</dd>
              </div>
              <div>
                <dt>我的</dt>
                <dd>{{ preview.report.pool.personal }} 题</dd>
              </div>
              <div>
                <dt>近 30 天已答</dt>
                <dd>{{ preview.report.pool.excluded_recent }} 题</dd>
              </div>
            </dl>
          </div>

          <div class="workbook-checks">
            <section class="workbook-check">
              <h3>题量</h3>
              <p>
                实际 {{ preview.report.actual_count }} 题 / 目标
                {{ preview.report.target_count }} 题
              </p>
              <p>
                {{
                  preview.report.shortfall > 0
                    ? `缺口 ${preview.report.shortfall} 题`
                    : "无缺口"
                }}
              </p>
            </section>

            <section class="workbook-check">
              <h3>难度配比</h3>
              <template v-if="preview.report.difficulty.enforced">
                <p>目标：{{ difficultySummary(preview.report.difficulty.target) }}</p>
                <p>实际：{{ difficultySummary(preview.report.difficulty.actual) }}</p>
                <p>
                  <span
                    class="tag"
                    :class="preview.report.difficulty.satisfied ? 'green' : 'amber'"
                  >
                    {{ preview.report.difficulty.satisfied ? "达标" : "有偏差" }}
                  </span>
                </p>
              </template>
              <template v-else>
                <p>随机策略不约束难度配比</p>
                <p>实际：{{ difficultySummary(preview.report.difficulty.actual) }}</p>
              </template>
            </section>

            <section class="workbook-check">
              <h3>考点覆盖</h3>
              <p>
                已覆盖 {{ coveredInScopeCount }}/{{
                  preview.scope.knowledge_point_count
                }}
                个所选考点
              </p>
              <ul
                v-if="preview.report.uncovered_kps.length > 0"
                class="workbook-covered-list"
              >
                <li
                  v-for="point in preview.report.uncovered_kps"
                  :key="point.knowledge_point_id"
                >
                  {{ point.kp_name }}（{{ point.kp_code }}）
                </li>
              </ul>
              <p v-else class="helper-copy">所选考点均有可用题目。</p>
            </section>

            <section class="workbook-check">
              <h3>卷内去重</h3>
              <p v-if="preview.report.dedup_skipped > 0">
                已跳过重复候选 {{ preview.report.dedup_skipped }} 题
              </p>
              <p v-else>卷内无重复</p>
            </section>
          </div>

          <section
            v-if="boostedAllocations.length > 0"
            class="workbook-note-block"
          >
            <h3>前驱补强</h3>
            <ul>
              <li
                v-for="item in boostedAllocations"
                :key="item.knowledge_point_id"
              >
                {{
                  item.in_scope
                    ? `${item.kp_name}（${item.kp_code}）`
                    : `已并入前驱考点：${item.kp_name}（${item.kp_code}）`
                }}
              </li>
            </ul>
          </section>

          <section
            v-if="preview.report.bloom_substitutions.length > 0"
            class="workbook-note-block"
          >
            <h3>层次替代</h3>
            <ul>
              <li
                v-for="item in preview.report.bloom_substitutions"
                :key="`${item.knowledge_point_id}-${item.target_level}`"
              >
                「{{ item.kp_name }}」目标层次题量不足，已用其他层次补足
                {{ item.fallback_count }} 题
              </li>
            </ul>
          </section>

          <section
            v-if="
              preview.report.warnings.length > 0 || hasGap
            "
            class="workbook-note-block workbook-gaps"
          >
            <h3>缺口提示</h3>
            <ul v-if="preview.report.warnings.length > 0">
              <li v-for="warning in preview.report.warnings" :key="warning">
                {{ warning }}
              </li>
            </ul>
            <div class="workbook-gap-actions">
              <RouterLink
                v-if="hasGap && preview.items.length > 0"
                class="secondary-action"
                to="/generate"
              >
                前往智能出题
              </RouterLink>
            </div>
          </section>

          <section class="workbook-items" aria-labelledby="workbook-items-title">
            <header class="workspace-section-heading">
              <div>
                <p class="section-label">题目预览</p>
                <h2 id="workbook-items-title">按题序排列</h2>
              </div>
              <span class="kb-count">共 {{ preview.items.length }} 题</span>
            </header>

            <div v-if="preview.items.length === 0" class="workbook-empty">
              <strong>当前条件下暂无可组题目</strong>
              <RouterLink class="primary-link" to="/generate">
                前往智能出题
              </RouterLink>
            </div>

            <p
              v-if="updatingPreview"
              class="loading-line workbook-updating"
              role="status"
            >
              正在更新组卷预览…
            </p>

            <ol
              v-if="preview.items.length > 0"
              class="workbook-item-list"
              aria-label="组卷题目预览"
            >
              <li
                v-for="(item, index) in preview.items"
                :key="item.question_id"
                class="workbook-item"
              >
                <header class="workbook-item__head">
                  <span class="workbook-item__number">第 {{ item.seq }} 题</span>
                  <div class="workbook-item__tags">
                    <span class="tag">
                      {{ QUESTION_TYPE_LABELS[item.type] ?? item.type }}
                    </span>
                    <span
                      v-if="item.type === 'short_answer' || item.type === 'coding'"
                      class="tag amber"
                    >
                      AI 参考评分
                    </span>
                    <span class="tag">
                      {{ DIFFICULTY_LABELS[item.difficulty] ?? item.difficulty }}
                    </span>
                    <span class="tag sky">
                      {{ BLOOM_LABELS[item.bloom_level] ?? item.bloom_level }}
                    </span>
                    <span
                      class="tag"
                      :class="item.source === 'personal' ? 'amber' : 'green'"
                    >
                      {{ SOURCE_LABELS[item.source] ?? item.source }}
                    </span>
                  </div>
                  <div class="workbook-item__actions">
                    <button
                      class="quiet-button"
                      type="button"
                      :aria-label="`上移第 ${item.seq} 题`"
                      :disabled="formDisabled || index === 0"
                      @click="moveItem(index, -1)"
                    >
                      上移
                    </button>
                    <button
                      class="quiet-button"
                      type="button"
                      :aria-label="`下移第 ${item.seq} 题`"
                      :disabled="formDisabled || index === preview.items.length - 1"
                      @click="moveItem(index, 1)"
                    >
                      下移
                    </button>
                    <button
                      class="quiet-button quiet-button--danger"
                      type="button"
                      :aria-label="`移除第 ${item.seq} 题`"
                      :disabled="formDisabled || preview.items.length <= 1"
                      @click="removeItem(index)"
                    >
                      移除
                    </button>
                  </div>
                </header>
                <p class="workbook-item__kp">
                  主考点：{{ item.knowledge_point_name }}（{{
                    item.knowledge_point_code
                  }}）
                </p>
                <div class="workbook-item__stem">
                  <QuestionStem :stem="item.stem" />
                </div>
                <ol v-if="item.options.length > 0" class="workbook-item__options">
                  <li v-for="option in item.options" :key="option.key">
                    <span>{{ option.key }}</span>
                    <p>{{ option.text }}</p>
                  </li>
                </ol>
                <div v-else class="workbook-item__answer-shape" aria-hidden="true">
                  <template v-if="item.type === 'judge'">
                    <span>正确</span>
                    <span>错误</span>
                  </template>
                  <template v-else>
                    <i></i><i></i><i></i>
                  </template>
                </div>
              </li>
            </ol>

            <template v-if="preview.items.length > 0">
              <div class="workbook-item-toolbar">
                <button
                  class="secondary-action"
                  type="button"
                  :disabled="formDisabled"
                  :aria-expanded="candidatesOpen"
                  @click="toggleCandidates"
                >
                  添加题目
                </button>
                <button
                  v-if="manualAdjusted"
                  class="secondary-action"
                  type="button"
                  :disabled="formDisabled"
                  @click="restoreAuto"
                >
                  恢复自动组卷
                </button>
              </div>

              <section
                v-if="candidatesOpen"
                class="workbook-candidate-panel"
                aria-label="添加题目"
              >
                <header class="workbook-candidate-panel__head">
                  <h3>添加题目</h3>
                </header>

                <div class="workbook-candidate-filters">
                  <label for="candidate-kp">
                    <span>主考点</span>
                    <select id="candidate-kp" v-model="candidateKpId">
                      <option value="">全部考点</option>
                      <option
                        v-for="kp in preview.report.kp_allocations"
                        :key="kp.knowledge_point_id"
                        :value="kp.knowledge_point_id"
                      >
                        {{ kp.kp_name }}（{{ kp.kp_code }}）
                      </option>
                    </select>
                  </label>
                  <label for="candidate-difficulty">
                    <span>难度</span>
                    <select id="candidate-difficulty" v-model="candidateDifficulty">
                      <option value="">全部难度</option>
                      <option
                        v-for="level in DIFFICULTY_ORDER"
                        :key="level"
                        :value="level"
                      >
                        {{ DIFFICULTY_LABELS[level] }}
                      </option>
                    </select>
                  </label>
                  <label for="candidate-type">
                    <span>题型</span>
                    <select id="candidate-type" v-model="candidateType">
                      <option value="">全部题型</option>
                      <option
                        v-for="type in OBJECTIVE_QUESTION_TYPES"
                        :key="type"
                        :value="type"
                      >
                        {{ QUESTION_TYPE_LABELS[type] ?? type }}
                      </option>
                    </select>
                  </label>
                  <label for="candidate-keyword">
                    <span>关键词</span>
                    <input
                      id="candidate-keyword"
                      v-model="candidateKeyword"
                      type="text"
                      maxlength="100"
                      placeholder="按题干关键词筛选"
                      @keyup.enter.prevent="queryCandidates"
                    />
                  </label>
                  <button
                    class="secondary-action"
                    type="button"
                    @click="queryCandidates"
                  >
                    查询
                  </button>
                </div>

                <p v-if="reachedTarget" class="field-hint" role="status">
                  已达目标题量 {{ preview.total_count }} 题，如需添加请先移除题目或调整总题量后重新预览。
                </p>
                <p v-if="candidatesLoading" class="loading-line" role="status">
                  正在加载候选题目…
                </p>
                <div v-else-if="candidatesError" class="workbook-candidate-error">
                  <p class="form-notice" role="alert">{{ candidatesError }}</p>
                  <button
                    class="secondary-action"
                    type="button"
                    @click="retryCandidates"
                  >
                    重试
                  </button>
                </div>
                <template v-else>
                  <p
                    v-if="candidates.length === 0"
                    class="helper-copy workbook-candidate-empty"
                  >
                    当前条件下没有可添加的题目
                  </p>
                  <ul v-else class="workbook-candidate-list">
                    <li
                      v-for="item in candidates"
                      :key="item.question_id"
                      class="workbook-candidate"
                    >
                      <div class="workbook-candidate__body">
                        <p class="workbook-item__kp">
                          主考点：{{ item.knowledge_point_name }}（{{
                            item.knowledge_point_code
                          }}）
                        </p>
                        <p class="workbook-candidate__stem" :title="item.stem">
                          {{ item.stem }}
                        </p>
                        <div class="workbook-item__tags">
                          <span class="tag">
                            {{ QUESTION_TYPE_LABELS[item.type] ?? item.type }}
                          </span>
                          <span
                            v-if="item.type === 'short_answer' || item.type === 'coding'"
                            class="tag amber"
                          >
                            AI 参考评分
                          </span>
                          <span class="tag">
                            {{ DIFFICULTY_LABELS[item.difficulty] ?? item.difficulty }}
                          </span>
                          <span class="tag sky">
                            {{ BLOOM_LABELS[item.bloom_level] ?? item.bloom_level }}
                          </span>
                          <span
                            class="tag"
                            :class="item.source === 'personal' ? 'amber' : 'green'"
                          >
                            {{ SOURCE_LABELS[item.source] ?? item.source }}
                          </span>
                        </div>
                      </div>
                      <button
                        class="secondary-action"
                        type="button"
                        :disabled="reachedTarget || formDisabled"
                        @click="addCandidate(item)"
                      >
                        添加
                      </button>
                    </li>
                  </ul>
                  <div class="workbook-candidate-pagination">
                    <button
                      class="quiet-button"
                      type="button"
                      :disabled="candidatePage <= 1 || candidatesLoading"
                      @click="previousCandidatesPage"
                    >
                      上一页
                    </button>
                    <span class="helper-copy">
                      第 {{ candidatePage }}/{{ candidatePages }} 页，共
                      {{ candidateTotal }} 题
                    </span>
                    <button
                      class="quiet-button"
                      type="button"
                      :disabled="candidatePage >= candidatePages || candidatesLoading"
                      @click="nextCandidatesPage"
                    >
                      下一页
                    </button>
                  </div>
                </template>
              </section>
            </template>
          </section>

          <div class="workbook-confirm-bar">
            <div>
              <strong>共 {{ preview.items.length }} 题</strong>
            </div>
            <button
              class="primary-action"
              type="button"
              :disabled="!canConfirm"
              @click="confirmCreate"
            >
              {{ confirming ? "正在创建…" : "确认创建并开始作答" }}
            </button>
          </div>
        </section>

      </div>
    </div>
  </section>
</template>
