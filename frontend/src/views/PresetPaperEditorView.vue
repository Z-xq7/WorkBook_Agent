<script setup lang="ts">
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import {
  OBJECTIVE_QUESTION_TYPES,
  QUESTION_TYPE_LABELS,
  type ObjectiveQuestionType,
} from "@/api/generation";
import { ApiError } from "@/api/http";
import { listTree, type KnowledgeTree } from "@/api/knowledge";
import {
  copyAdminPresetPaper,
  createAdminPresetPaper,
  getAdminPresetPaper,
  listAdminQuestions,
  PRESET_ADD_WAY_LABELS,
  PRESET_BLOOM_LABELS,
  PRESET_DEFAULT_RATIO,
  PRESET_DEFAULT_TARGETS,
  PRESET_DIFFICULTY_LABELS,
  PRESET_DIFFICULTY_ORDER,
  PRESET_EST_MAX,
  PRESET_EST_MIN,
  PRESET_INTRO_MAX,
  PRESET_KIND_LABELS,
  PRESET_KIND_OPTIONS,
  PRESET_MAX_ITEMS,
  PRESET_SORT_MAX,
  PRESET_STATUS_LABELS,
  PRESET_TARGET_MAX,
  PRESET_TARGET_MIN,
  PRESET_TITLE_MAX,
  updateAdminPresetPaper,
  validateAdminPresetPaper,
  type AdminQuestionCandidate,
  type PresetAdminPoint,
  type PresetDifficulty,
  type PresetKind,
  type PresetPaperAdminDetail,
  type PresetPaperSaveRequest,
  type PresetValidationIssue,
  type PresetValidationReport,
} from "@/api/presetPapers";
import {
  presetAvailabilityReasonLabel,
  presetDuplicateReasonLabel,
} from "@/utils/presetDisplay";
import PaperPreview from "@/components/workbook/PaperPreview.vue";

interface SelectedItem {
  question_id: string;
  question_version: number;
  add_way: string;
  type: string | null;
  stem: string;
  difficulty: PresetDifficulty | null;
  primary_knowledge_point: PresetAdminPoint | null;
}

interface CountCheck {
  passed: boolean;
  actual: number;
  target: number;
}

interface CoverageCheck {
  passed: boolean;
  rule: string;
  hit_count: number;
  required_hit_count: number;
}

interface DifficultyCheck {
  passed: boolean;
  target: Record<string, number>;
  actual: Record<string, number>;
}

interface DuplicatePair {
  left_question_id: string;
  right_question_id: string;
  reason: string;
}

interface DuplicatesCheck {
  passed: boolean;
  pairs: DuplicatePair[];
}

interface AvailabilityProblem {
  seq: number;
  question_id: string;
  reason: string;
}

interface AvailabilityCheck {
  passed: boolean;
  issues: AvailabilityProblem[];
}

interface ScopeCheck {
  passed: boolean;
  reason?: string | null;
}

const CANDIDATE_PAGE_SIZE = 10;
const MAX_ITEMS = PRESET_MAX_ITEMS;

const route = useRoute();
const router = useRouter();

const tree = ref<KnowledgeTree>({ subjects: [], relations: [] });
const treeError = ref("");
const loadingDetail = ref(false);
const loadError = ref("");

const detail = ref<PresetPaperAdminDetail | null>(null);
const validation = ref<PresetValidationReport | null>(null);

const title = ref("");
const subjectId = ref("");
const kind = ref<PresetKind>("kp_drill");
const intro = ref("");
const targetCountInput = ref(
  String(PRESET_DEFAULT_TARGETS.kp_drill),
);
const estMinutesInput = ref(
  String(PRESET_DEFAULT_TARGETS.kp_drill * 2),
);
const sortNoInput = ref("0");
const questionType = ref<ObjectiveQuestionType | "">("");
const chapterId = ref("");
const knowledgePointId = ref("");
const ratioBasicInput = ref(
  String(PRESET_DEFAULT_RATIO.basic),
);
const ratioIntermediateInput = ref(
  String(PRESET_DEFAULT_RATIO.intermediate),
);
const ratioAdvancedInput = ref(
  String(PRESET_DEFAULT_RATIO.advanced),
);

const targetTouched = ref(false);
const estTouched = ref(false);
const titleTouched = ref(false);

const selectedItems = ref<SelectedItem[]>([]);
const saving = ref(false);
const validating = ref(false);
const copying = ref(false);
const saveError = ref("");
const itemErrorIds = ref<string[]>([]);
const versionConflict = ref(false);
const statusMessage = ref("");
const baselineSnapshot = ref("");

const candidateKpId = ref("");
const candidateType = ref<ObjectiveQuestionType | "">("");
const candidateDifficulty = ref<PresetDifficulty | "">("");
const candidateSearchInput = ref("");
const candidateSearchApplied = ref("");
const candidatePage = ref(1);
const candidateTotal = ref(0);
const candidates = ref<AdminQuestionCandidate[]>([]);
const candidateLoading = ref(false);
const candidateError = ref("");
const draggingIndex = ref<number | null>(null);
let candidateSerial = 0;

const paperId = computed(() =>
  typeof route.params.id === "string" ? route.params.id : "",
);
const isNew = computed(() => paperId.value === "");
const readonly = computed(
  () => Boolean(detail.value && detail.value.status === "published"),
);
const formLocked = computed(
  () => readonly.value || saving.value || validating.value || copying.value,
);
const isLocked = computed(() => formLocked.value || loadingDetail.value);

const activeSubjects = computed(() =>
  tree.value.subjects.filter((subject) => subject.is_active),
);

const currentSubject = computed(
  () =>
    activeSubjects.value.find((subject) => subject.id === subjectId.value) ??
    null,
);

const activeChapters = computed(() =>
  (currentSubject.value?.chapters ?? []).filter((chapter) => chapter.is_active),
);

const activePointGroups = computed(() =>
  activeChapters.value
    .map((chapter) => ({
      chapter,
      points: (chapter.knowledge_points ?? []).filter(
        (point) => point.is_active,
      ),
    }))
    .filter((group) => group.points.length > 0),
);

const ratioLocked = computed(() => kind.value === "mock");

const targetCount = computed<number | null>(() =>
  parseIntegerInRange(targetCountInput.value, PRESET_TARGET_MIN, PRESET_TARGET_MAX),
);
const estMinutes = computed<number | null>(() =>
  parseIntegerInRange(estMinutesInput.value, PRESET_EST_MIN, PRESET_EST_MAX),
);
const sortNo = computed<number | null>(() =>
  parseIntegerInRange(sortNoInput.value, 0, PRESET_SORT_MAX),
);

/** 更多卷面设置默认收起；其中字段非法时保持展开，避免隐藏错误提示。 */
const moreSettingsOpen = ref(false);
const moreSettingsInvalid = computed(
  () => estMinutes.value === null || sortNo.value === null,
);
function onMoreToggle(event: Event): void {
  const target = event.target as HTMLDetailsElement;
  if (moreSettingsInvalid.value) {
    target.open = true;
    moreSettingsOpen.value = true;
    return;
  }
  moreSettingsOpen.value = target.open;
}

const ratioBasic = computed<number | null>(() =>
  parseIntegerInRange(ratioBasicInput.value, 0, 100),
);
const ratioIntermediate = computed<number | null>(() =>
  parseIntegerInRange(ratioIntermediateInput.value, 0, 100),
);
const ratioAdvanced = computed<number | null>(() =>
  parseIntegerInRange(ratioAdvancedInput.value, 0, 100),
);

const ratio = computed<Record<PresetDifficulty, number> | null>(() => {
  if (ratioLocked.value) {
    return { ...PRESET_DEFAULT_RATIO };
  }
  const basic = ratioBasic.value;
  const intermediate = ratioIntermediate.value;
  const advanced = ratioAdvanced.value;
  if (basic === null || intermediate === null || advanced === null) {
    return null;
  }
  if (basic + intermediate + advanced !== 100) {
    return null;
  }
  return { basic, intermediate, advanced };
});
const ratioValid = computed(() => ratio.value !== null);
const ratioError = computed(
  () =>
    !ratioLocked.value &&
    (ratioBasic.value === null ||
      ratioIntermediate.value === null ||
      ratioAdvanced.value === null ||
      ratio.value === null),
);

const titleValid = computed(() => {
  const trimmed = title.value.trim();
  return trimmed.length >= 1 && trimmed.length <= PRESET_TITLE_MAX;
});
const introValid = computed(() => intro.value.length <= PRESET_INTRO_MAX);

const scopeSelectionValid = computed(() => {
  if (kind.value === "kp_drill") {
    return knowledgePointId.value !== "";
  }
  if (kind.value === "chapter") {
    return chapterId.value !== "";
  }
  if (kind.value === "type_drill") {
    return questionType.value !== "";
  }
  return true;
});

const formValid = computed(
  () =>
    titleValid.value &&
    introValid.value &&
    subjectId.value !== "" &&
    targetCount.value !== null &&
    estMinutes.value !== null &&
    sortNo.value !== null &&
    scopeSelectionValid.value &&
    ratioValid.value &&
    selectedItems.value.length <= MAX_ITEMS,
);

const canSave = computed(
  () => formValid.value && !isLocked.value && !versionConflict.value,
);
const canValidate = computed(
  () => !isNew.value && !isLocked.value && Boolean(detail.value),
);
const hasLocalChanges = computed(() => {
  if (isNew.value || !detail.value) {
    return false;
  }
  const payload = buildPayload();
  return payload === null || JSON.stringify(payload) !== baselineSnapshot.value;
});

const atItemLimit = computed(() => selectedItems.value.length >= MAX_ITEMS);
const selectedTypeBreakdown = computed(() =>
  OBJECTIVE_QUESTION_TYPES.map((type) => ({
    label: QUESTION_TYPE_LABELS[type] ?? type,
    count: selectedItems.value.filter((item) => item.type === type).length,
  })),
);
const selectedDifficultyBreakdown = computed(() =>
  PRESET_DIFFICULTY_ORDER.map((difficulty) => ({
    label: PRESET_DIFFICULTY_LABELS[difficulty],
    count: selectedItems.value.filter(
      (item) => item.difficulty === difficulty,
    ).length,
  })),
);
const scopePreviewLabel = computed(() => {
  if (kind.value === "kp_drill") {
    const point =
      activePointGroups.value
        .flatMap((group) => group.points)
        .find((item) => item.id === knowledgePointId.value) ??
      detail.value?.knowledge_points.find(
        (item) => item.id === knowledgePointId.value,
      );
    return point ? `${point.name}（${point.code}）` : "尚未选择考点";
  }
  if (kind.value === "chapter") {
    const chapter = activeChapters.value.find(
      (item) => item.id === chapterId.value,
    );
    return chapter?.name ?? "尚未选择章节";
  }
  if (kind.value === "type_drill") {
    return questionType.value
      ? QUESTION_TYPE_LABELS[questionType.value] ?? questionType.value
      : "尚未选择题型";
  }
  return "全课程";
});
const previewStatusLabel = computed(() => {
  if (validation.value) {
    return validation.value.passed ? "校验通过" : "需要修正";
  }
  return selectedItems.value.length > 0 ? "草稿编排" : "尚未选题";
});
const previewStatusTone = computed<"neutral" | "success" | "warning">(() => {
  if (!validation.value) {
    return selectedItems.value.length > 0 ? "neutral" : "warning";
  }
  return validation.value.passed ? "success" : "warning";
});
const actionbarValidation = computed(() => {
  if (!validation.value) return "尚未校验";
  return validation.value.passed ? "校验通过" : "校验待修正";
});

const candidateTypeOptions = computed<ObjectiveQuestionType[]>(() => {
  if (kind.value === "type_drill" && questionType.value) {
    return [questionType.value];
  }
  return [...OBJECTIVE_QUESTION_TYPES];
});

const candidateTotalPages = computed(() =>
  Math.max(1, Math.ceil(candidateTotal.value / CANDIDATE_PAGE_SIZE)),
);

const countCheck = computed<CountCheck | null>(() => {
  const value = validation.value?.checks.count;
  return value && typeof value === "object" ? (value as CountCheck) : null;
});
const coverageCheck = computed<CoverageCheck | null>(() => {
  const value = validation.value?.checks.coverage;
  return value && typeof value === "object" ? (value as CoverageCheck) : null;
});
const difficultyCheck = computed<DifficultyCheck | null>(() => {
  const value = validation.value?.checks.difficulty;
  return value && typeof value === "object"
    ? (value as DifficultyCheck)
    : null;
});
const duplicatesCheck = computed<DuplicatesCheck | null>(() => {
  const value = validation.value?.checks.duplicates;
  return value && typeof value === "object"
    ? (value as DuplicatesCheck)
    : null;
});
const availabilityCheck = computed<AvailabilityCheck | null>(() => {
  const value = validation.value?.checks.availability;
  return value && typeof value === "object"
    ? (value as AvailabilityCheck)
    : null;
});
const scopeCheck = computed<ScopeCheck | null>(() => {
  const value = validation.value?.checks.scope;
  return value && typeof value === "object" ? (value as ScopeCheck) : null;
});

const duplicatePairs = computed<DuplicatePair[]>(
  () => duplicatesCheck.value?.pairs ?? [],
);
const availabilityProblems = computed<AvailabilityProblem[]>(
  () => availabilityCheck.value?.issues ?? [],
);
const validationIssues = computed<PresetValidationIssue[]>(
  () => validation.value?.issues ?? [],
);
const duplicateSummary = computed(() =>
  duplicatePairs.value
    .map(
      (pair) =>
        `${pairLabel(pair)}（${presetDuplicateReasonLabel(pair.reason)}）`,
    )
    .join("；"),
);
const availabilitySummary = computed(() =>
  availabilityProblems.value
    .map(
      (problem) =>
        `第 ${problem.seq} 题（${presetAvailabilityReasonLabel(problem.reason)}）`,
    )
    .join("；"),
);

function parseIntegerInRange(
  raw: string | number,
  min: number,
  max: number,
): number | null {
  const text = String(raw).trim();
  if (!/^\d+$/.test(text)) {
    return null;
  }
  const value = Number(text);
  return value >= min && value <= max ? value : null;
}

function itemSeq(questionId: string): number {
  const index = selectedItems.value.findIndex(
    (item) => item.question_id === questionId,
  );
  return index >= 0 ? index + 1 : 0;
}

function pairLabel(pair: DuplicatePair): string {
  const left = itemSeq(pair.left_question_id);
  const right = itemSeq(pair.right_question_id);
  const leftText = left > 0 ? `第 ${left} 题` : pair.left_question_id;
  const rightText = right > 0 ? `第 ${right} 题` : pair.right_question_id;
  return `${leftText} / ${rightText}`;
}

function isSelected(questionId: string): boolean {
  return selectedItems.value.some((item) => item.question_id === questionId);
}

function clearSaveFeedback(): void {
  saveError.value = "";
  itemErrorIds.value = [];
  versionConflict.value = false;
  statusMessage.value = "";
}

function resetNewForm(): void {
  detail.value = null;
  validation.value = null;
  title.value = "";
  subjectId.value = activeSubjects.value[0]?.id ?? "";
  kind.value = "kp_drill";
  intro.value = "";
  targetCountInput.value = String(PRESET_DEFAULT_TARGETS.kp_drill);
  estMinutesInput.value = String(PRESET_DEFAULT_TARGETS.kp_drill * 2);
  sortNoInput.value = "0";
  questionType.value = "";
  chapterId.value = "";
  knowledgePointId.value = "";
  ratioBasicInput.value = String(PRESET_DEFAULT_RATIO.basic);
  ratioIntermediateInput.value = String(PRESET_DEFAULT_RATIO.intermediate);
  ratioAdvancedInput.value = String(PRESET_DEFAULT_RATIO.advanced);
  targetTouched.value = false;
  estTouched.value = false;
  titleTouched.value = false;
  selectedItems.value = [];
  baselineSnapshot.value = "";
  candidateKpId.value = "";
  candidateType.value = "";
  candidateDifficulty.value = "";
  candidateSearchInput.value = "";
  candidateSearchApplied.value = "";
  candidatePage.value = 1;
  clearSaveFeedback();
}

function applyDetail(result: PresetPaperAdminDetail): void {
  detail.value = result;
  validation.value = result.validation;
  title.value = result.title;
  subjectId.value = result.subject.id;
  kind.value = result.kind;
  intro.value = result.intro ?? "";
  targetCountInput.value = String(result.target_count);
  estMinutesInput.value = String(result.est_minutes);
  sortNoInput.value = String(result.sort_no);
  questionType.value =
    result.question_type &&
    OBJECTIVE_QUESTION_TYPES.includes(
      result.question_type as ObjectiveQuestionType,
    )
      ? (result.question_type as ObjectiveQuestionType)
      : "";
  chapterId.value = result.chapter?.id ?? "";
  knowledgePointId.value = result.knowledge_point_ids[0] ?? "";
  ratioBasicInput.value = String(result.difficulty_ratio.basic ?? 0);
  ratioIntermediateInput.value = String(
    result.difficulty_ratio.intermediate ?? 0,
  );
  ratioAdvancedInput.value = String(result.difficulty_ratio.advanced ?? 0);
  targetTouched.value = false;
  estTouched.value = false;
  titleTouched.value = false;
  selectedItems.value = result.items.map((item) => ({
    question_id: item.question_id,
    question_version: item.question_version,
    add_way: item.add_way,
    type: item.type,
    stem: item.stem,
    difficulty: item.difficulty,
    primary_knowledge_point: item.primary_knowledge_point,
  }));
  candidateType.value =
    result.kind === "type_drill" && result.question_type
      ? (result.question_type as ObjectiveQuestionType)
      : "";
  baselineSnapshot.value = snapshotPayload();
}

async function loadTree(): Promise<void> {
  treeError.value = "";
  try {
    tree.value = await listTree();
  } catch (reason) {
    tree.value = { subjects: [], relations: [] };
    treeError.value =
      reason instanceof ApiError
        ? reason.message
        : "课程知识体系加载失败，请稍后重试";
  }
}

async function loadDetail(id: string): Promise<void> {
  loadingDetail.value = true;
  loadError.value = "";
  try {
    const result = await getAdminPresetPaper(id);
    applyDetail(result);
  } catch (reason) {
    loadError.value =
      reason instanceof ApiError ? reason.message : "预置卷加载失败";
  } finally {
    loadingDetail.value = false;
  }
}

async function loadCandidates(targetPage = candidatePage.value): Promise<void> {
  if (!subjectId.value) {
    candidates.value = [];
    candidateTotal.value = 0;
    candidateLoading.value = false;
    return;
  }
  const current = ++candidateSerial;
  candidateLoading.value = true;
  candidateError.value = "";
  try {
    const result = await listAdminQuestions({
      subject_id: subjectId.value,
      knowledge_point_id: candidateKpId.value || undefined,
      question_type: candidateType.value || undefined,
      difficulty: candidateDifficulty.value || undefined,
      search: candidateSearchApplied.value || undefined,
      page: targetPage,
      size: CANDIDATE_PAGE_SIZE,
    });
    if (current !== candidateSerial) {
      return;
    }
    candidates.value = result.items;
    candidateTotal.value = result.total;
    candidatePage.value = result.page || targetPage;
  } catch (reason) {
    if (current !== candidateSerial) {
      return;
    }
    candidates.value = [];
    candidateTotal.value = 0;
    candidateError.value =
      reason instanceof ApiError ? reason.message : "候选题加载失败";
  } finally {
    if (current === candidateSerial) {
      candidateLoading.value = false;
    }
  }
}

async function initialize(): Promise<void> {
  loadError.value = "";
  loadingDetail.value = !isNew.value;
  await loadTree();
  if (treeError.value) {
    loadingDetail.value = false;
    return;
  }
  if (isNew.value) {
    resetNewForm();
    void loadCandidates(1);
  } else {
    await loadDetail(paperId.value);
    if (!loadError.value) {
      void loadCandidates(1);
    }
  }
}

async function reloadPaper(): Promise<void> {
  clearSaveFeedback();
  await loadDetail(paperId.value);
  if (!loadError.value) {
    void loadCandidates(1);
  }
}

function onSubjectChange(event: Event): void {
  subjectId.value = (event.target as HTMLSelectElement).value;
  chapterId.value = "";
  knowledgePointId.value = "";
  candidateKpId.value = "";
  candidatePage.value = 1;
  void loadCandidates(1);
}

function onKindChange(event: Event): void {
  kind.value = (event.target as HTMLSelectElement).value as PresetKind;
  if (kind.value !== "kp_drill") {
    knowledgePointId.value = "";
  }
  if (kind.value !== "chapter") {
    chapterId.value = "";
  }
  if (kind.value !== "type_drill") {
    questionType.value = "";
  }
  if (!targetTouched.value) {
    const nextTarget = PRESET_DEFAULT_TARGETS[kind.value];
    targetCountInput.value = String(nextTarget);
    if (!estTouched.value) {
      estMinutesInput.value = String(nextTarget * 2);
    }
  }
  if (kind.value === "mock") {
    ratioBasicInput.value = String(PRESET_DEFAULT_RATIO.basic);
    ratioIntermediateInput.value = String(PRESET_DEFAULT_RATIO.intermediate);
    ratioAdvancedInput.value = String(PRESET_DEFAULT_RATIO.advanced);
  }
  if (kind.value === "type_drill") {
    candidateType.value = questionType.value || "";
  } else {
    candidateType.value = "";
  }
  candidatePage.value = 1;
  void loadCandidates(1);
}

function onQuestionTypeChange(event: Event): void {
  questionType.value = (event.target as HTMLSelectElement).value as
    | ObjectiveQuestionType
    | "";
  if (kind.value === "type_drill") {
    candidateType.value = questionType.value;
  }
  candidatePage.value = 1;
  void loadCandidates(1);
}

function onTargetInput(event: Event): void {
  targetTouched.value = true;
  if (!estTouched.value) {
    const raw = (event.target as HTMLInputElement).value;
    const parsed = parseIntegerInRange(
      raw,
      PRESET_TARGET_MIN,
      PRESET_TARGET_MAX,
    );
    if (parsed !== null) {
      estMinutesInput.value = String(parsed * 2);
    }
  }
}

function onEstInput(): void {
  estTouched.value = true;
}

function applyCandidateFilter(): void {
  candidatePage.value = 1;
  void loadCandidates(1);
}

function applyCandidateSearch(): void {
  candidateSearchApplied.value = candidateSearchInput.value.trim();
  candidatePage.value = 1;
  void loadCandidates(1);
}

function changeCandidatePage(next: number): void {
  candidatePage.value = next;
  void loadCandidates(next);
}

function addCandidate(candidate: AdminQuestionCandidate): void {
  if (isLocked.value || atItemLimit.value || isSelected(candidate.question_id)) {
    return;
  }
  selectedItems.value = [
    ...selectedItems.value,
    {
      question_id: candidate.question_id,
      question_version: candidate.version,
      add_way: "manual",
      type: candidate.type,
      stem: candidate.stem,
      difficulty: candidate.difficulty,
      primary_knowledge_point: candidate.primary_knowledge_point,
    },
  ];
  clearSaveFeedback();
}

function moveItem(index: number, delta: number): void {
  if (isLocked.value) {
    return;
  }
  const target = index + delta;
  if (target < 0 || target >= selectedItems.value.length) {
    return;
  }
  const next = [...selectedItems.value];
  const [moved] = next.splice(index, 1);
  if (!moved) {
    return;
  }
  next.splice(target, 0, moved);
  selectedItems.value = next;
  clearSaveFeedback();
}

function removeItem(index: number): void {
  if (isLocked.value) {
    return;
  }
  selectedItems.value = selectedItems.value.filter(
    (_, position) => position !== index,
  );
  clearSaveFeedback();
}

function startItemDrag(index: number, event: DragEvent): void {
  if (isLocked.value) {
    event.preventDefault();
    return;
  }
  draggingIndex.value = index;
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", String(index));
  }
}

function dropItem(targetIndex: number): void {
  if (isLocked.value || draggingIndex.value === null) return;
  const sourceIndex = draggingIndex.value;
  draggingIndex.value = null;
  if (sourceIndex === targetIndex) return;
  const next = [...selectedItems.value];
  const [moved] = next.splice(sourceIndex, 1);
  if (!moved) return;
  next.splice(targetIndex, 0, moved);
  selectedItems.value = next;
  clearSaveFeedback();
}

function endItemDrag(): void {
  draggingIndex.value = null;
}

function buildPayload(): PresetPaperSaveRequest | null {
  const target = targetCount.value;
  const est = estMinutes.value;
  const ratioValue = ratio.value;
  const sort = sortNo.value;
  if (
    target === null ||
    est === null ||
    ratioValue === null ||
    sort === null
  ) {
    return null;
  }
  const kindValue = kind.value;
  return {
    title: title.value.trim(),
    subject_id: subjectId.value,
    kind: kindValue,
    intro: intro.value.trim() ? intro.value.trim() : null,
    target_count: target,
    question_type:
      kindValue === "type_drill" ? questionType.value || null : null,
    chapter_id: kindValue === "chapter" ? chapterId.value || null : null,
    knowledge_point_ids:
      kindValue === "kp_drill" && knowledgePointId.value
        ? [knowledgePointId.value]
        : [],
    difficulty_ratio: ratioValue,
    est_minutes: est,
    sort_no: sort,
    items: selectedItems.value.map((item) => ({
      question_id: item.question_id,
    })),
  };
}

function snapshotPayload(): string {
  const payload = buildPayload();
  return payload === null ? "" : JSON.stringify(payload);
}

function handleActionError(reason: unknown, fallback: string): void {
  if (reason instanceof ApiError) {
    if (reason.code === "PRESET_PAPER_VERSION_CONFLICT") {
      versionConflict.value = true;
      saveError.value = "该预置卷已被更新，请刷新后再编辑。";
      return;
    }
    saveError.value = reason.message;
    if (reason.code === "PRESET_PAPER_ITEM_INVALID") {
      const ids = reason.details?.question_ids;
      itemErrorIds.value = Array.isArray(ids) ? ids.map(String) : [];
    }
    return;
  }
  saveError.value = fallback;
}

async function saveDraft(): Promise<void> {
  if (!canSave.value) {
    return;
  }
  const payload = buildPayload();
  if (!payload) {
    return;
  }
  clearSaveFeedback();
  saving.value = true;
  try {
    if (isNew.value) {
      const created = await createAdminPresetPaper(payload);
      applyDetail(created);
      statusMessage.value = "草稿已保存。";
      await router.replace(`/admin/preset-papers/${created.id}`);
    } else {
      const updated = await updateAdminPresetPaper(paperId.value, {
        ...payload,
        expected_version: detail.value?.version ?? 1,
      });
      applyDetail(updated);
      statusMessage.value = "草稿已保存。";
    }
  } catch (reason) {
    handleActionError(reason, "保存草稿失败，请稍后重试");
  } finally {
    saving.value = false;
  }
}

const pendingValidateOverride = ref(false);
const validateConfirmBusy = ref(false);

async function runValidatePaper(): Promise<void> {
  clearSaveFeedback();
  validating.value = true;
  try {
    const result = await validateAdminPresetPaper(paperId.value);
    applyDetail(result);
    statusMessage.value =
      result.validity.replaced_count > 0
        ? `已更新 ${result.validity.replaced_count} 道题。`
        : "校验完成。";
  } catch (reason) {
    handleActionError(reason, "校验失败，请稍后重试");
  } finally {
    validating.value = false;
  }
}

function validatePaper(): void {
  if (!canValidate.value) {
    return;
  }
  if (hasLocalChanges.value) {
    pendingValidateOverride.value = true;
    return;
  }
  void runValidatePaper();
}

async function confirmValidateOverride(): Promise<void> {
  if (validateConfirmBusy.value) return;
  validateConfirmBusy.value = true;
  pendingValidateOverride.value = false;
  try {
    await runValidatePaper();
  } finally {
    validateConfirmBusy.value = false;
  }
}

function cancelValidateOverride(): void {
  if (!validateConfirmBusy.value) {
    pendingValidateOverride.value = false;
  }
}

async function copyPaper(): Promise<void> {
  if (!detail.value || copying.value) {
    return;
  }
  clearSaveFeedback();
  copying.value = true;
  try {
    const created = await copyAdminPresetPaper(detail.value.id);
    await router.push(`/admin/preset-papers/${created.id}`);
  } catch (reason) {
    handleActionError(reason, "复制预置卷失败，请稍后重试");
  } finally {
    copying.value = false;
  }
}

watch(
  () => route.params.id,
  (value) => {
    const id = typeof value === "string" ? value : "";
    if (!id || detail.value?.id === id) {
      return;
    }
    clearSaveFeedback();
    void loadDetail(id).then(() => {
      if (!loadError.value) {
        void loadCandidates(1);
      }
    });
  },
);

onMounted(() => {
  void initialize();
});
</script>

<template>
  <section class="preset-editor workspace-view" aria-labelledby="preset-editor-title">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">预置卷编排</p>
        <h1 id="preset-editor-title">
          预置卷编排
        </h1>
        <p v-if="!isNew && detail" class="workspace-lead">{{ detail.title }}</p>
      </div>
      <RouterLink class="secondary-action" to="/admin/preset-papers">
        返回列表
      </RouterLink>
    </div>

    <p v-if="loadingDetail" class="loading-line" role="status">
      正在加载预置卷…
    </p>

    <div v-else-if="treeError" class="preset-state">
      <p class="form-notice" role="alert">{{ treeError }}</p>
      <button class="secondary-action" type="button" @click="initialize">
        重新加载
      </button>
    </div>

    <div v-else-if="loadError" class="preset-state">
      <p class="form-notice" role="alert">{{ loadError }}</p>
      <div class="inline-actions">
        <RouterLink class="secondary-action" to="/admin/preset-papers">
          返回列表
        </RouterLink>
        <button class="secondary-action" type="button" @click="initialize">
          重新加载
        </button>
      </div>
    </div>

    <template v-else>
      <div v-if="readonly" class="preset-status-note" role="status">
        <p>该预置卷已上架，不可直接编辑；请先下架或复制改卷。</p>
        <button
          class="primary-action"
          type="button"
          :disabled="copying"
          @click="copyPaper"
        >
          {{ copying ? "处理中…" : "复制改卷" }}
        </button>
      </div>

      <p v-if="statusMessage" class="preset-status-note" role="status">
        {{ statusMessage }}
      </p>

      <div v-if="versionConflict" class="form-notice preset-conflict" role="alert">
        <p>该预置卷已被更新，请刷新后再编辑。</p>
        <button class="secondary-action" type="button" @click="reloadPaper">
          重新加载
        </button>
      </div>
      <p v-else-if="saveError" class="form-notice" role="alert">
        {{ saveError }}
        <span
          v-for="questionId in itemErrorIds"
          :key="questionId"
          class="tag"
        >
          {{ questionId }}
        </span>
      </p>

      <form
        id="preset-editor-form"
        class="kb-card preset-editor__form"
        aria-labelledby="preset-editor-form-title"
        novalidate
        @submit.prevent="saveDraft"
      >
        <header class="workspace-section-heading">
          <div>
            <h2 id="preset-editor-form-title">卷面信息</h2>
          </div>
          <span v-if="detail" class="tag indigo">
            {{ PRESET_STATUS_LABELS[detail.status] ?? detail.status }}
          </span>
        </header>

        <div class="preset-editor__essentials">
          <div class="preset-editor__field preset-editor__field--title">
            <label class="knowledge-field" for="preset-title">
              <span>标题</span>
              <input
                id="preset-title"
                v-model="title"
                type="text"
                name="title"
                :maxlength="PRESET_TITLE_MAX"
                :disabled="isLocked"
                :aria-invalid="!titleValid"
                @input="titleTouched = true"
              />
            </label>
            <p v-if="!titleValid && titleTouched" class="field-error" role="alert">
              标题须为 1 到 128 个非空白字符。
            </p>
          </div>

          <div class="preset-editor__field preset-editor__field--subject">
            <label class="knowledge-field" for="preset-subject">
              <span>课程</span>
              <select
                id="preset-subject"
                v-model="subjectId"
                name="subject_id"
                :disabled="isLocked"
                @change="onSubjectChange"
              >
                <option value="">请选择课程</option>
                <option
                  v-for="subject in activeSubjects"
                  :key="subject.id"
                  :value="subject.id"
                >
                  {{ subject.name }}
                </option>
              </select>
            </label>
            <p v-if="activeSubjects.length === 0" class="field-error" role="alert">
              当前没有启用课程，请先在知识体系中维护课程。
            </p>
          </div>

          <div class="preset-editor__field preset-editor__field--kind">
            <label class="knowledge-field" for="preset-kind">
              <span>卷种</span>
              <select
                id="preset-kind"
                v-model="kind"
                name="kind"
                :disabled="isLocked"
                @change="onKindChange"
              >
                <option
                  v-for="option in PRESET_KIND_OPTIONS"
                  :key="option.value"
                  :value="option.value"
                >
                  {{ option.label }}
                </option>
              </select>
            </label>
          </div>

          <div class="preset-editor__field preset-editor__field--target">
            <label class="knowledge-field" for="preset-target-count">
              <span>题量</span>
              <input
                id="preset-target-count"
                v-model="targetCountInput"
                type="number"
                name="target_count"
                :min="PRESET_TARGET_MIN"
                :max="PRESET_TARGET_MAX"
                step="1"
                :disabled="isLocked"
                :aria-invalid="targetCount === null"
                @input="onTargetInput"
              />
            </label>
            <p v-if="targetCount === null" class="field-error" role="alert">
              题量须为 5 到 30 的整数。
            </p>
          </div>

          <div class="preset-editor__field preset-editor__field--scope">
            <div v-if="kind === 'kp_drill'" class="preset-scope-field">
              <label class="knowledge-field" for="preset-knowledge-point">
                <span>考点</span>
                <select
                  id="preset-knowledge-point"
                  v-model="knowledgePointId"
                  name="knowledge_point_id"
                  :disabled="isLocked"
                >
                  <option value="">请选择考点</option>
                  <optgroup
                    v-for="group in activePointGroups"
                    :key="group.chapter.id"
                    :label="group.chapter.name"
                  >
                    <option
                      v-for="point in group.points"
                      :key="point.id"
                      :value="point.id"
                    >
                      {{ point.name }}（{{ point.code }}）
                    </option>
                  </optgroup>
                </select>
              </label>
              <p v-if="activePointGroups.length === 0" class="field-hint">
                当前课程暂无启用考点。
              </p>
            </div>

            <div v-else-if="kind === 'chapter'" class="preset-scope-field">
              <label class="knowledge-field" for="preset-chapter">
                <span>章节</span>
                <select
                  id="preset-chapter"
                  v-model="chapterId"
                  name="chapter_id"
                  :disabled="isLocked"
                >
                  <option value="">请选择章节</option>
                  <option
                    v-for="chapter in activeChapters"
                    :key="chapter.id"
                    :value="chapter.id"
                  >
                    {{ chapter.name }}（{{ chapter.code }}）
                  </option>
                </select>
              </label>
            </div>

            <div v-else-if="kind === 'type_drill'" class="preset-scope-field">
              <label class="knowledge-field" for="preset-question-type">
                <span>题型</span>
                <select
                  id="preset-question-type"
                  v-model="questionType"
                  name="question_type"
                  :disabled="isLocked"
                  @change="onQuestionTypeChange"
                >
                  <option value="">请选择题型</option>
                  <option
                    v-for="type in OBJECTIVE_QUESTION_TYPES"
                    :key="type"
                    :value="type"
                  >
                    {{ QUESTION_TYPE_LABELS[type] ?? type }}
                  </option>
                </select>
              </label>
            </div>

            <p v-else class="field-hint preset-scope-field">
              期末模拟固定基础 50%、提高 35%、综合 15%
            </p>
          </div>

          <fieldset class="preset-ratio-fieldset preset-editor__field preset-editor__field--ratio">
            <legend>难度配比</legend>
              <div class="preset-ratio-grid">
                <label class="knowledge-field" for="preset-ratio-basic">
                  <span>基础（%）</span>
                  <input
                    id="preset-ratio-basic"
                    v-model="ratioBasicInput"
                    type="number"
                    name="ratio_basic"
                    min="0"
                    max="100"
                    step="1"
                    :disabled="isLocked || ratioLocked"
                    :aria-invalid="ratioError"
                  />
                </label>
                <label class="knowledge-field" for="preset-ratio-intermediate">
                  <span>提高（%）</span>
                  <input
                    id="preset-ratio-intermediate"
                    v-model="ratioIntermediateInput"
                    type="number"
                    name="ratio_intermediate"
                    min="0"
                    max="100"
                    step="1"
                    :disabled="isLocked || ratioLocked"
                    :aria-invalid="ratioError"
                  />
                </label>
                <label class="knowledge-field" for="preset-ratio-advanced">
                  <span>综合（%）</span>
                  <input
                    id="preset-ratio-advanced"
                    v-model="ratioAdvancedInput"
                    type="number"
                    name="ratio_advanced"
                    min="0"
                    max="100"
                    step="1"
                    :disabled="isLocked || ratioLocked"
                    :aria-invalid="ratioError"
                  />
                </label>
              </div>
              <p v-if="ratioError" class="field-error" role="alert">
                三项配比须为非负整数且合计 100%。
              </p>
              <div
                v-else
                class="preset-ratio-bar"
                aria-hidden="true"
              >
                <i :style="{ width: `${ratio?.basic ?? 0}%` }"></i>
                <i :style="{ width: `${ratio?.intermediate ?? 0}%` }"></i>
                <i :style="{ width: `${ratio?.advanced ?? 0}%` }"></i>
              </div>
              <span v-if="!ratioError" class="visually-hidden">
                基础 {{ ratio?.basic ?? 0 }}% / 提高 {{ ratio?.intermediate ?? 0 }}% /
                综合 {{ ratio?.advanced ?? 0 }}%
              </span>
            </fieldset>
        </div>

        <details
          class="preset-editor__more"
          :open="moreSettingsOpen || moreSettingsInvalid"
          @toggle="onMoreToggle"
        >
          <summary>更多卷面设置</summary>
          <div class="preset-editor__more-grid">
            <div class="preset-editor__field preset-editor__more-intro">
              <label class="knowledge-field" for="preset-intro">
                <span>简介</span>
                <textarea
                  id="preset-intro"
                  v-model="intro"
                  name="intro"
                  :maxlength="PRESET_INTRO_MAX"
                  :disabled="isLocked"
                  placeholder="可选，最多 1000 字"
                />
              </label>
            </div>
            <div class="preset-editor__field">
              <label class="knowledge-field" for="preset-est-minutes">
                <span>预估时长（分钟）</span>
                <input
                  id="preset-est-minutes"
                  v-model="estMinutesInput"
                  type="number"
                  name="est_minutes"
                  :min="PRESET_EST_MIN"
                  :max="PRESET_EST_MAX"
                  step="1"
                  :disabled="isLocked"
                  :aria-invalid="estMinutes === null"
                  @input="onEstInput"
                />
              </label>
              <p v-if="estMinutes === null" class="field-error" role="alert">
                预估时长须为 1 到 600 的整数。
              </p>
            </div>
            <div class="preset-editor__field">
              <label class="knowledge-field" for="preset-sort-no">
                <span>排序值</span>
                <input
                  id="preset-sort-no"
                  v-model="sortNoInput"
                  type="number"
                  name="sort_no"
                  min="0"
                  :max="PRESET_SORT_MAX"
                  step="1"
                  :disabled="isLocked"
                  :aria-invalid="sortNo === null"
                />
              </label>
              <p v-if="sortNo === null" class="field-error" role="alert">
                排序值须为 0 到 9999 的整数。
              </p>
            </div>
          </div>
        </details>
      </form>

      <div class="preset-editor__layout">
        <div class="preset-editor__aside">
          <section
            class="kb-card preset-selected"
            aria-labelledby="preset-selected-title"
          >
            <header class="workspace-section-heading">
              <div>
                <p class="section-label">题目编排</p>
                <h2 id="preset-selected-title">已选题目</h2>
              </div>
              <span class="kb-count">
                已选 {{ selectedItems.length }} / {{ MAX_ITEMS }} 题
              </span>
            </header>

            <PaperPreview
              :subject-name="currentSubject?.name ?? '尚未选择课程'"
              :paper-kind="PRESET_KIND_LABELS[kind] ?? kind"
              :title="title || '未命名预置卷'"
              :count="selectedItems.length"
              :target-count="targetCount ?? 0"
              :type-breakdown="selectedTypeBreakdown"
              :difficulty-breakdown="selectedDifficultyBreakdown"
              strategy-label="预置题库编排"
              :scope-label="scopePreviewLabel"
              :status-label="previewStatusLabel"
              :status-tone="previewStatusTone"
              context="manual"
            />

            <p v-if="atItemLimit" class="field-error" role="alert">
              最多选 50 道题，请先移除部分题目。
            </p>

            <ol
              v-if="selectedItems.length > 0"
              class="preset-selected-list"
              aria-label="已选题目列表"
            >
              <li
                v-for="(item, index) in selectedItems"
                :key="`${item.question_id}-${index}`"
                class="preset-item"
                :class="{ 'preset-item--dragging': draggingIndex === index }"
                @dragover.prevent
                @drop.prevent="dropItem(index)"
              >
                <header class="preset-item__head">
                  <div class="preset-item__identity">
                    <button
                      class="preset-item__drag"
                      type="button"
                      draggable="true"
                      :aria-label="`拖动排序第 ${index + 1} 题`"
                      :title="`拖动排序第 ${index + 1} 题`"
                      :disabled="isLocked"
                      @dragstart="startItemDrag(index, $event)"
                      @dragend="endItemDrag"
                    >
                      <svg
                        viewBox="0 0 24 24"
                        width="16"
                        height="16"
                        fill="currentColor"
                        aria-hidden="true"
                      >
                        <circle cx="8" cy="7" r="1.4" />
                        <circle cx="16" cy="7" r="1.4" />
                        <circle cx="8" cy="12" r="1.4" />
                        <circle cx="16" cy="12" r="1.4" />
                        <circle cx="8" cy="17" r="1.4" />
                        <circle cx="16" cy="17" r="1.4" />
                      </svg>
                    </button>
                    <span class="preset-item__number">第 {{ index + 1 }} 题</span>
                  </div>
                  <div class="preset-item__tags">
                    <span v-if="item.type" class="tag">
                      {{ QUESTION_TYPE_LABELS[item.type] ?? item.type }}
                    </span>
                    <span
                      v-if="item.type === 'short_answer' || item.type === 'coding'"
                      class="tag amber"
                    >
                      AI 参考评分
                    </span>
                    <span v-if="item.difficulty" class="tag">
                      {{ PRESET_DIFFICULTY_LABELS[item.difficulty] ?? item.difficulty }}
                    </span>
                    <span class="tag amber">
                      {{ PRESET_ADD_WAY_LABELS[item.add_way] ?? item.add_way }}
                    </span>
                  </div>
                </header>
                <p class="preset-item__kp">
                  主考点：{{
                    item.primary_knowledge_point
                      ? `${item.primary_knowledge_point.name}（${item.primary_knowledge_point.code}）`
                      : "—"
                  }}
                </p>
                <p class="preset-item__stem" :title="item.stem">{{ item.stem }}</p>
                <div class="preset-item-actions">
                  <button
                    class="quiet-button"
                    type="button"
                    :disabled="isLocked || index === 0"
                    @click="moveItem(index, -1)"
                  >
                    上移
                  </button>
                  <button
                    class="quiet-button"
                    type="button"
                    :disabled="isLocked || index === selectedItems.length - 1"
                    @click="moveItem(index, 1)"
                  >
                    下移
                  </button>
                  <button
                    class="quiet-button quiet-button--danger"
                    type="button"
                    :disabled="isLocked"
                    @click="removeItem(index)"
                  >
                    移除
                  </button>
                </div>
              </li>
            </ol>
            <p v-else class="helper-copy">尚未加入题目，请从候选题中加入。</p>
          </section>

          <section
            v-if="validation"
            class="kb-card preset-validation"
            aria-labelledby="preset-validation-title"
          >
            <header class="workspace-section-heading">
              <div>
                <p class="section-label">校验报告</p>
                <h2 id="preset-validation-title">最近一次校验结果</h2>
              </div>
              <span class="tag" :class="validation.passed ? 'green' : 'amber'">
                {{ validation.passed ? "通过" : "未通过" }}
              </span>
            </header>

            <dl class="preset-validation__checks">
              <div v-if="countCheck">
                <dt>题量</dt>
                <dd>
                  实际 {{ countCheck.actual }} 题 / 目标 {{ countCheck.target }} 题
                  <span
                    class="tag"
                    :class="countCheck.passed ? 'green' : 'amber'"
                  >
                    {{ countCheck.passed ? "通过" : "未通过" }}
                  </span>
                </dd>
              </div>
              <div v-if="coverageCheck">
                <dt>覆盖率</dt>
                <dd>
                  命中 {{ coverageCheck.hit_count }} / 需求
                  {{ coverageCheck.required_hit_count }}
                  <span
                    class="tag"
                    :class="coverageCheck.passed ? 'green' : 'amber'"
                  >
                    {{ coverageCheck.passed ? "通过" : "未通过" }}
                  </span>
                </dd>
              </div>
              <div v-if="difficultyCheck">
                <dt>难度配比</dt>
                <dd>
                  实际 基础 {{ difficultyCheck.actual?.basic ?? 0 }} 题 / 提高
                  {{ difficultyCheck.actual?.intermediate ?? 0 }} 题 / 综合
                  {{ difficultyCheck.actual?.advanced ?? 0 }} 题；目标 基础
                  {{ difficultyCheck.target?.basic ?? 0 }}% / 提高
                  {{ difficultyCheck.target?.intermediate ?? 0 }}% / 综合
                  {{ difficultyCheck.target?.advanced ?? 0 }}%
                  <span
                    class="tag"
                    :class="difficultyCheck.passed ? 'green' : 'amber'"
                  >
                    {{ difficultyCheck.passed ? "通过" : "未通过" }}
                  </span>
                </dd>
              </div>
              <div v-if="duplicatesCheck">
                <dt>卷内去重</dt>
                <dd>
                  重复对 {{ duplicatePairs.length }} 组
                  <span
                    class="tag"
                    :class="duplicatesCheck.passed ? 'green' : 'amber'"
                  >
                    {{ duplicatesCheck.passed ? "通过" : "未通过" }}
                  </span>
                </dd>
              </div>
              <div v-if="availabilityCheck">
                <dt>可用性</dt>
                <dd>
                  不可用题 {{ availabilityProblems.length }} 题
                  <span
                    class="tag"
                    :class="availabilityCheck.passed ? 'green' : 'amber'"
                  >
                    {{ availabilityCheck.passed ? "通过" : "未通过" }}
                  </span>
                </dd>
              </div>
              <div v-if="scopeCheck">
                <dt>范围</dt>
                <dd>
                  {{ scopeCheck.passed ? "范围有效" : "范围失效" }}
                  <span class="tag" :class="scopeCheck.passed ? 'green' : 'amber'">
                    {{ scopeCheck.passed ? "通过" : "未通过" }}
                  </span>
                </dd>
              </div>
            </dl>

            <p v-if="duplicatePairs.length > 0" class="field-hint">
              重复对：{{ duplicateSummary }}
            </p>
            <p v-if="availabilityProblems.length > 0" class="field-hint">
              不可用题：{{ availabilitySummary }}
            </p>

            <div v-if="validationIssues.length > 0" class="preset-validation__issues">
              <h3>问题清单</h3>
              <ul class="preset-issue-list" role="alert">
                <li
                  v-for="(issue, index) in validationIssues"
                  :key="`${issue.code}-${index}`"
                >
                  {{ issue.message }}
                </li>
              </ul>
            </div>
          </section>
        </div>

        <aside
          class="kb-card preset-candidates"
          aria-labelledby="preset-candidates-title"
        >
          <header class="workspace-section-heading">
            <div>
              <p class="section-label">候选题</p>
              <h2 id="preset-candidates-title">从共享题库选题</h2>
            </div>
            <span class="kb-count">共 {{ candidateTotal }} 题</span>
          </header>

          <form
            class="preset-candidates__filters"
            role="search"
            @submit.prevent="applyCandidateSearch"
          >
            <label class="knowledge-field" for="preset-cand-kp">
              <span>考点</span>
              <select
                id="preset-cand-kp"
                v-model="candidateKpId"
                name="knowledge_point_id"
                :disabled="isLocked"
                @change="applyCandidateFilter"
              >
                <option value="">全部考点</option>
                <optgroup
                  v-for="group in activePointGroups"
                  :key="group.chapter.id"
                  :label="group.chapter.name"
                >
                  <option
                    v-for="point in group.points"
                    :key="point.id"
                    :value="point.id"
                  >
                    {{ point.name }}（{{ point.code }}）
                  </option>
                </optgroup>
              </select>
            </label>
            <label class="knowledge-field" for="preset-cand-type">
              <span>题型</span>
              <select
                id="preset-cand-type"
                v-model="candidateType"
                name="question_type"
                :disabled="
                  isLocked || (kind === 'type_drill' && Boolean(questionType))
                "
                @change="applyCandidateFilter"
              >
                <option value="">全部题型</option>
                <option
                  v-for="type in candidateTypeOptions"
                  :key="type"
                  :value="type"
                >
                  {{ QUESTION_TYPE_LABELS[type] ?? type }}
                </option>
              </select>
            </label>
            <label class="knowledge-field" for="preset-cand-difficulty">
              <span>难度</span>
              <select
                id="preset-cand-difficulty"
                v-model="candidateDifficulty"
                name="difficulty"
                :disabled="isLocked"
                @change="applyCandidateFilter"
              >
                <option value="">全部难度</option>
                <option
                  v-for="key in PRESET_DIFFICULTY_ORDER"
                  :key="key"
                  :value="key"
                >
                  {{ PRESET_DIFFICULTY_LABELS[key] }}
                </option>
              </select>
            </label>
            <label class="knowledge-field" for="preset-cand-search">
              <span>搜索题目</span>
              <input
                id="preset-cand-search"
                v-model="candidateSearchInput"
                type="search"
                name="search"
                maxlength="64"
                :disabled="isLocked"
                placeholder="输入题干关键词"
              />
            </label>
            <button
              class="secondary-action"
              type="submit"
              :disabled="isLocked"
            >
              搜索题目
            </button>
          </form>

          <p v-if="subjectId === ''" class="helper-copy">
            请先选择课程后再筛选候选题。
          </p>
          <p v-else-if="candidateLoading" class="loading-line" role="status">
            正在加载候选题…
          </p>
          <div v-else-if="candidateError" class="preset-state">
            <p class="form-notice" role="alert">{{ candidateError }}</p>
            <button
              class="secondary-action"
              type="button"
              @click="changeCandidatePage(candidatePage)"
            >
              重新加载
            </button>
          </div>
          <template v-else>
            <p v-if="candidates.length === 0" class="helper-copy">
              当前条件下暂无可用候选题。
            </p>
            <ul v-else class="preset-candidates__list">
              <li
                v-for="candidate in candidates"
                :key="candidate.question_id"
                class="preset-candidate"
              >
                <header class="preset-candidate__head">
                  <div class="preset-item__tags">
                    <span class="tag">
                      {{ QUESTION_TYPE_LABELS[candidate.type] ?? candidate.type }}
                    </span>
                    <span
                      v-if="candidate.type === 'short_answer' || candidate.type === 'coding'"
                      class="tag amber"
                    >
                      AI 参考评分
                    </span>
                    <span class="tag">
                      {{ PRESET_DIFFICULTY_LABELS[candidate.difficulty] ?? candidate.difficulty }}
                    </span>
                    <span class="tag sky">
                      {{ PRESET_BLOOM_LABELS[candidate.bloom_level] ?? candidate.bloom_level }}
                    </span>
                  </div>
                  <span class="preset-candidate__quality">
                    质量分
                    {{
                      candidate.quality_score === null
                        ? "—"
                        : candidate.quality_score.toFixed(2)
                    }}
                  </span>
                </header>
                <p class="preset-item__kp">
                  主考点：{{ candidate.primary_knowledge_point.name }}（{{
                    candidate.primary_knowledge_point.code
                  }}）
                </p>
                <p class="preset-candidate__stem" :title="candidate.stem">
                  {{ candidate.stem }}
                </p>
                <button
                  class="secondary-action"
                  type="button"
                  :disabled="
                    isLocked ||
                    atItemLimit ||
                    isSelected(candidate.question_id)
                  "
                  @click="addCandidate(candidate)"
                >
                  {{ isSelected(candidate.question_id) ? "已加入" : "加入" }}
                </button>
              </li>
            </ul>

            <div v-if="candidateTotal > CANDIDATE_PAGE_SIZE" class="pagination">
              <span>
                第 {{ candidatePage }} / {{ candidateTotalPages }} 页 · 共
                {{ candidateTotal }} 题
              </span>
              <div class="inline-actions">
                <button
                  class="secondary-action"
                  type="button"
                  :disabled="candidatePage <= 1"
                  @click="changeCandidatePage(candidatePage - 1)"
                >
                  上一页
                </button>
                <button
                  class="secondary-action"
                  type="button"
                  :disabled="candidatePage >= candidateTotalPages"
                  @click="changeCandidatePage(candidatePage + 1)"
                >
                  下一页
                </button>
              </div>
            </div>
          </template>
        </aside>
      </div>

      <div class="preset-editor__actionbar">
        <dl class="preset-editor__status">
          <div>
            <dt>题数</dt>
            <dd>{{ selectedItems.length }} / {{ targetCount ?? "—" }} 题</dd>
          </div>
          <div>
            <dt>预计时长</dt>
            <dd>{{ estMinutes ?? "—" }} 分钟</dd>
          </div>
          <div>
            <dt>校验</dt>
            <dd
              :class="{
                'is-success': validation?.passed,
                'is-warning': validation && !validation.passed,
              }"
            >
              {{ actionbarValidation }}
            </dd>
          </div>
        </dl>
        <div class="preset-editor__actions">
          <button
            class="primary-action"
            type="submit"
            form="preset-editor-form"
            :disabled="!canSave"
          >
            {{ saving ? "正在保存…" : "保存草稿" }}
          </button>
          <button
            v-if="!isNew"
            class="secondary-action"
            type="button"
            :disabled="!canValidate"
            @click="validatePaper"
          >
            {{ validating ? "正在校验…" : "校验并更新" }}
          </button>
          <p v-else class="field-hint">保存草稿后由系统校验。</p>
        </div>
      </div>
    </template>
    <ConfirmDialog
      :open="pendingValidateOverride"
      title="覆盖未保存的改动？"
      confirm-text="继续校验"
      cancel-text="返回编辑"
      danger
      :busy="validateConfirmBusy"
      @confirm="confirmValidateOverride"
      @cancel="cancelValidateOverride"
    >
      <p>当前有未保存的改动，校验并更新会用服务端结果覆盖本地内容。</p>
    </ConfirmDialog>
  </section>
</template>

