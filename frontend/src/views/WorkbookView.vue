<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";

import { QUESTION_TYPE_LABELS } from "@/api/generation";
import { ApiError } from "@/api/http";
import { listTree } from "@/api/knowledge";
import ModelSourceNotice from "@/components/ModelSourceNotice.vue";
import type { BloomLevel, Difficulty, KnowledgeTree } from "@/api/knowledge";
import {
  createWorkbookExercise,
  previewWorkbook,
  type PaperPreview,
  type PaperPreviewRequest,
  type PaperStrategy,
} from "@/api/workbooks";

type ScopeMode = "all" | "chapter" | "point";

const DEFAULT_TOTAL_COUNT = 15;
const TOTAL_COUNT_MIN = 5;
const TOTAL_COUNT_MAX = 30;

const STRATEGY_OPTIONS: {
  value: PaperStrategy;
  label: string;
  description: string;
}[] = [
  {
    value: "mastery_driven",
    label: "掌握度驱动",
    description:
      "薄弱考点优先分配题量，结合难度梯度、认知层次与前驱补强（推荐）",
  },
  {
    value: "difficulty_gradient",
    label: "难度梯度",
    description: "忽略掌握度，按基础 50%、提高 35%、综合 15% 配比选题",
  },
  {
    value: "random",
    label: "随机组卷",
    description: "在所选考点范围内随机抽题，不约束难度配比",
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
const totalCountInput = ref<number | string>(DEFAULT_TOTAL_COUNT);

const previewing = ref(false);
const confirming = ref(false);
const previewError = ref("");
const confirmError = ref("");
const preview = ref<PaperPreview | null>(null);
const lastRequest = ref<PaperPreviewRequest | null>(null);
const idempotencyKey = ref("");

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

const formDisabled = computed(() => previewing.value || confirming.value);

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
    !previewing.value,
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

function clearResult(): void {
  preview.value = null;
  lastRequest.value = null;
  idempotencyKey.value = "";
  previewError.value = "";
  confirmError.value = "";
}

function onSubjectChange(): void {
  scopeMode.value = "all";
  selectedChapterIds.value = [];
  selectedPointIds.value = [];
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
  previewing.value = true;
  previewError.value = "";
  confirmError.value = "";
  try {
    const result = await previewWorkbook(request);
    preview.value = result;
    lastRequest.value = request;
    idempotencyKey.value = freshIdempotencyKey();
  } catch (reason) {
    preview.value = null;
    lastRequest.value = null;
    idempotencyKey.value = "";
    previewError.value =
      reason instanceof ApiError
        ? reason.message
        : "组卷预览失败，请稍后重试";
  } finally {
    previewing.value = false;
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
        <p class="workspace-lead">
          从题库按策略选题，秒开且不调用模型；先预览组卷结果，再确认开始作答。
        </p>
      </div>
    </div>

    <ModelSourceNotice scope="generation" />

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
            <p class="section-label">组卷条件</p>
            <h2 id="workbook-form-title">配置组卷条件</h2>
          </div>
          <span class="tag indigo">不调用模型</span>
        </header>

        <label class="knowledge-field" for="workbook-subject">
          <span>课程</span>
          <select
            id="workbook-subject"
            v-model="selectedSubjectId"
            name="subject"
            :disabled="formDisabled"
            @change="onSubjectChange"
          >
            <option
              v-for="subject in activeSubjects"
              :key="subject.id"
              :value="subject.id"
            >
              {{ subject.name }}
            </option>
          </select>
        </label>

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
            <p class="field-hint">选择章节后，将使用所选章节下的全部启用考点。</p>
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
            <p class="field-hint">可按章节分组多选启用考点，题目只计入主考点。</p>
            <p v-if="pointGroups.length === 0" class="generation-empty-note">
              该课程还没有启用的考点。
            </p>
            <div
              v-for="group in pointGroups"
              :key="group.chapter.id"
              class="workbook-chapter-group"
            >
              <h3>{{ group.chapter.name }}</h3>
              <div class="workbook-check-grid">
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
              <span>
                <strong>{{ option.label }}</strong>
                <small>{{ option.description }}</small>
              </span>
            </label>
          </div>
        </fieldset>

        <label class="knowledge-field" for="workbook-total-count">
          <span>总题量</span>
          <span class="workbook-count-input">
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
            />
            <span>题</span>
          </span>
        </label>
        <p v-if="!totalCountValid" class="field-error" role="alert">
          总题量需为 5–30 的整数。
        </p>
        <p v-else class="field-hint">
          {{ TOTAL_COUNT_MIN }}–{{ TOTAL_COUNT_MAX }} 题，默认
          {{ DEFAULT_TOTAL_COUNT }} 题。
        </p>

        <button
          class="primary-action workbook-preview-button"
          type="submit"
          :disabled="!canPreview"
        >
          {{ previewing ? "正在组卷…" : "预览组卷" }}
        </button>
      </form>

      <div class="workbook-result-column">
        <p v-if="previewError" class="form-notice" role="alert">
          {{ previewError }}
        </p>
        <p v-if="confirmError" class="form-notice" role="alert">
          {{ confirmError }}
        </p>

        <section
          v-if="preview"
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
            <span class="helper-copy">
              题库可用 {{ preview.report.pool.available }} 题（共享
              {{ preview.report.pool.shared }}、我的私有
              {{ preview.report.pool.personal }}），已排除近 30 天已答
              {{ preview.report.pool.excluded_recent }} 题
            </span>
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
            <RouterLink
              v-if="hasGap && preview.items.length > 0"
              class="secondary-action"
              to="/generate"
            >
              前往智能出题
            </RouterLink>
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
              <p class="helper-copy">
                可调整课程、范围、策略或题量后重新预览；也可以前往智能出题生成新题。
              </p>
              <RouterLink class="primary-link" to="/generate">
                前往智能出题
              </RouterLink>
            </div>

            <ol
              v-else
              class="workbook-item-list"
              aria-label="组卷题目预览"
            >
              <li
                v-for="item in preview.items"
                :key="item.question_id"
                class="workbook-item"
              >
                <header class="workbook-item__head">
                  <span class="workbook-item__number">第 {{ item.seq }} 题</span>
                  <div class="workbook-item__tags">
                    <span class="tag">
                      {{ QUESTION_TYPE_LABELS[item.type] ?? item.type }}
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
                </header>
                <p class="workbook-item__kp">
                  主考点：{{ item.knowledge_point_name }}（{{
                    item.knowledge_point_code
                  }}）
                </p>
                <h3>{{ item.stem }}</h3>
                <ol v-if="item.options.length > 0" class="workbook-item__options">
                  <li v-for="option in item.options" :key="option.key">
                    <span>{{ option.key }}</span>
                    <p>{{ option.text }}</p>
                  </li>
                </ol>
                <p v-else class="helper-copy">
                  {{
                    item.type === "judge"
                      ? "判断题，进入作答后选择正确或错误。"
                      : "填空题，进入作答后填写答案。"
                  }}
                </p>
              </li>
            </ol>
          </section>

          <div class="workbook-confirm-bar">
            <div>
              <p class="section-label">确认成卷</p>
              <p class="helper-copy">
                确认后按当前题序创建练习并进入作答页，不会重新调用模型。
              </p>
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

        <section v-else-if="!previewError" class="kb-card workbook-placeholder">
          <p v-if="previewing" class="loading-line" role="status">
            正在组卷…
          </p>
          <template v-else>
            <strong>等待预览组卷</strong>
            <p class="helper-copy">
              设置左侧课程、范围、策略与题量后点击“预览组卷”，这里会展示组卷结果、约束校验与题目列表。
            </p>
          </template>
        </section>
      </div>
    </div>
  </section>
</template>
