<script setup lang="ts">
import { computed, ref, watch } from "vue";
import CourseContextField from "@/components/CourseContextField.vue";

import {
  OBJECTIVE_QUESTION_TYPES,
  QUESTION_TYPE_LABELS,
} from "@/api/generation";
import type { ObjectiveQuestionType } from "@/api/generation";
import { BLOOM_OPTIONS } from "@/api/knowledge";
import type {
  BloomLevel,
  Chapter,
  Difficulty,
  Subject,
} from "@/api/knowledge";
import type { GenerationInput } from "@/stores/generation";
import { useOptionalUserSettings } from "@/stores/userSettings";
import type { PracticeBlueprintSummary } from "./practiceBlueprint";

const props = defineProps<{
  subjects: Subject[];
  chapters: Chapter[];
  selectedSubjectId: string | null;
  loading: boolean;
  creating: boolean;
  serverError: string;
  conflictTaskId?: string | null;
  initialPointId?: string | null;
}>();

const emit = defineEmits<{
  submit: [input: GenerationInput];
  blueprint: [summary: PracticeBlueprintSummary];
  "select-subject": [subjectId: string];
  "view-existing": [];
}>();

type QuestionCounts = Record<ObjectiveQuestionType, number>;

const DIFFICULTY_OPTIONS: Array<{
  value: Difficulty | "auto";
  label: string;
  level: number;
}> = [
  { value: "auto", label: "自动", level: 0 },
  { value: "basic", label: "基础", level: 1 },
  { value: "intermediate", label: "提高", level: 2 },
  { value: "advanced", label: "进阶", level: 3 },
];
const TOTAL_QUESTION_LIMIT = 20;
const QUESTION_TYPE_ICONS: Record<ObjectiveQuestionType, string[]> = {
  single_choice: ["M7 12h10", "M12 7v10", "M5 5h14v14H5z"],
  multiple_choice: ["M5 6l2 2 4-4", "M5 14l2 2 4-4", "M13 7h6", "M13 15h6"],
  judge: ["m5 12 4 4 9-9"],
  fill_blank: ["M5 17 10 6l5 11", "M7 13h6", "M17 11h3", "M17 15h3"],
  code_fill: ["m8 8-4 4 4 4", "m16 8 4 4-4 4", "m14 5-4 14"],
  short_answer: ["M5 6h14", "M5 10h14", "M5 14h9", "M5 18h6"],
  coding: ["m8 8-4 4 4 4", "m16 8 4 4-4 4", "M5 19h14"],
};

const userSettings = useOptionalUserSettings();
const countDefaultsTouched = ref(false);
const difficultyDefaultsTouched = ref(false);
const selectedSubjectId = ref(props.selectedSubjectId ?? "");
const selectedPointIds = ref<string[]>([]);
const selectedCounts = ref<QuestionCounts>({
  single_choice: 15,
  multiple_choice: 0,
  judge: 0,
  fill_blank: 0,
  code_fill: 0,
  short_answer: 0,
  coding: 0,
});
const selectedDifficulty = ref<Difficulty | "auto">("auto");
const selectedBloomLevels = ref<BloomLevel[]>([]);
const localError = ref("");
const pointQuery = ref("");
const showMoreQuestionTypes = ref(false);
const expandedChapters = ref<Set<string>>(new Set());

const CORE_QUESTION_TYPES = OBJECTIVE_QUESTION_TYPES.slice(0, 5);
const MORE_QUESTION_TYPES = OBJECTIVE_QUESTION_TYPES.slice(5);
const hiddenMoreTypeCount = computed(
  () =>
    MORE_QUESTION_TYPES.filter((type) => selectedCounts.value[type] <= 0).length,
);

function defaultSelectedCounts(): QuestionCounts {
  const configured = userSettings?.preferences.default_question_type_counts;
  if (configured) {
    return { ...configured };
  }
  return {
    single_choice: userSettings?.preferences.default_question_count ?? 15,
    multiple_choice: 0,
    judge: 0,
    fill_blank: 0,
    code_fill: 0,
    short_answer: 0,
    coding: 0,
  };
}

function applyPreferenceDefaults(): void {
  if (!userSettings?.loaded) return;
  if (!countDefaultsTouched.value) {
    selectedCounts.value = defaultSelectedCounts();
  }
  if (!difficultyDefaultsTouched.value) {
    selectedDifficulty.value = userSettings.preferences.default_difficulty;
  }
}

applyPreferenceDefaults();
if (userSettings) {
  watch(
    () => [
      userSettings.loaded,
      userSettings.preferences.default_question_count,
      userSettings.preferences.default_difficulty,
      userSettings.preferences.default_question_type_counts,
    ],
    () => {
      applyPreferenceDefaults();
    },
  );
}

const chapterOptions = computed(() =>
  props.chapters.filter(
    (chapter) =>
      chapter.is_active && (chapter.knowledge_points?.length ?? 0) > 0,
  ),
);

watch(
  chapterOptions,
  (chapters) => {
    const next = new Set(expandedChapters.value);
    const first = chapters[0]?.id;
    if (first && next.size === 0) next.add(first);
    expandedChapters.value = next;
  },
  { immediate: true },
);

function toggleChapter(chapterId: string): void {
  const next = new Set(expandedChapters.value);
  if (next.has(chapterId)) next.delete(chapterId);
  else next.add(chapterId);
  expandedChapters.value = next;
}

function chapterPointIds(chapter: Chapter): string[] {
  return (chapter.knowledge_points ?? [])
    .filter((point) => point.is_active)
    .map((point) => point.id);
}

function chapterSelected(chapter: Chapter): boolean {
  const ids = chapterPointIds(chapter);
  return ids.every((id) => selectedPointIds.value.includes(id));
}

function toggleChapterSelection(chapter: Chapter): void {
  const ids = chapterPointIds(chapter);
  if (chapterSelected(chapter)) {
    selectedPointIds.value = selectedPointIds.value.filter((id) => !ids.includes(id));
  } else {
    selectedPointIds.value = [...new Set([...selectedPointIds.value, ...ids])];
  }
}

const normalizedPointQuery = computed(() => pointQuery.value.trim().toLowerCase());

const filteredChapters = computed(() => {
  const keyword = normalizedPointQuery.value;
  if (!keyword) return chapterOptions.value;
  return chapterOptions.value
    .map((chapter) => {
      const activePoints = (chapter.knowledge_points ?? []).filter(
        (point) => point.is_active,
      );
      if (chapter.name.toLowerCase().includes(keyword)) {
        return { ...chapter, knowledge_points: activePoints };
      }
      return {
        ...chapter,
        knowledge_points: activePoints.filter(
          (point) =>
            point.name.toLowerCase().includes(keyword) ||
            point.code.toLowerCase().includes(keyword),
        ),
      };
    })
    .filter((chapter) => (chapter.knowledge_points?.length ?? 0) > 0);
});

const filteredPointCount = computed(() =>
  filteredChapters.value.reduce(
    (total, chapter) => total + (chapter.knowledge_points?.length ?? 0),
    0,
  ),
);

const selectedPoints = computed(() =>
  chapterOptions.value
    .flatMap((chapter) => chapter.knowledge_points ?? [])
    .filter((point) => point.is_active && selectedPointIds.value.includes(point.id)),
);

const allowedBloomLevels = computed<BloomLevel[]>(() => {
  if (selectedPoints.value.length === 0) {
    return [];
  }
  return BLOOM_OPTIONS.map((option) => option.value).filter((level) =>
    selectedPoints.value.every((point) => point.bloom_levels.includes(level)),
  );
});

const countsValid = computed(() =>
  OBJECTIVE_QUESTION_TYPES.every((type) => {
    const value = selectedCounts.value[type];
    return (
      typeof value === "number" &&
      Number.isInteger(value) &&
      value >= 0 &&
      value <= 20
    );
  }),
);

const totalCount = computed(() =>
  OBJECTIVE_QUESTION_TYPES.reduce((total, type) => {
    const value = selectedCounts.value[type];
    return typeof value === "number" && Number.isFinite(value) ? total + value : total;
  }, 0),
);

const countRangeValid = computed(
  () => totalCount.value >= 5 && totalCount.value <= 20,
);

function countPercent(type: ObjectiveQuestionType): number {
  if (totalCount.value <= 0) return 0;
  return Math.round((selectedCounts.value[type] / totalCount.value) * 100);
}

function maxCountFor(type: ObjectiveQuestionType): number {
  const others = OBJECTIVE_QUESTION_TYPES.reduce((total, candidate) => {
    if (candidate === type) return total;
    const value = selectedCounts.value[candidate];
    return total + (typeof value === "number" && Number.isFinite(value) ? value : 0);
  }, 0);
  return Math.max(0, TOTAL_QUESTION_LIMIT - others);
}

function normalizeCount(type: ObjectiveQuestionType): void {
  const raw = selectedCounts.value[type];
  const value = typeof raw === "number" && Number.isFinite(raw) ? Math.round(raw) : 0;
  selectedCounts.value[type] = Math.max(0, Math.min(maxCountFor(type), value));
  countDefaultsTouched.value = true;
}

function adjustCount(type: ObjectiveQuestionType, step: number): void {
  if (props.creating) return;
  const raw = selectedCounts.value[type];
  const current =
    typeof raw === "number" && Number.isFinite(raw) ? raw : 0;
  selectedCounts.value[type] = Math.max(
    0,
    Math.min(maxCountFor(type), current + step),
  );
  countDefaultsTouched.value = true;
}

function removeSelectedPoint(pointId: string): void {
  selectedPointIds.value = selectedPointIds.value.filter((id) => id !== pointId);
}

const mixAriaLabel = computed(() => {
  const parts = OBJECTIVE_QUESTION_TYPES
    .filter((type) => selectedCounts.value[type] > 0)
    .map((type) => `${QUESTION_TYPE_LABELS[type]} ${selectedCounts.value[type]} 题`);
  return parts.length > 0 ? `题型配比：${parts.join("，")}` : "当前尚未配置题量";
});

const canSubmit = computed(
  () =>
    Boolean(selectedSubjectId.value) &&
    selectedPointIds.value.length > 0 &&
    countsValid.value &&
    countRangeValid.value &&
    !props.creating,
);

const blueprintSummary = computed<PracticeBlueprintSummary>(() => ({
  subjectName:
    props.subjects.find((subject) => subject.id === selectedSubjectId.value)
      ?.name ?? "",
  selectedPointNames: selectedPoints.value.map((point) => point.name),
  totalCount: totalCount.value,
  typeCounts: OBJECTIVE_QUESTION_TYPES.map((type) => ({
    label: QUESTION_TYPE_LABELS[type],
    count: selectedCounts.value[type],
  })),
  difficultyLabel:
    DIFFICULTY_OPTIONS.find(
      (option) => option.value === selectedDifficulty.value,
    )?.label ?? "自动",
  bloomLabels: BLOOM_OPTIONS.filter((option) =>
    selectedBloomLevels.value.includes(option.value),
  ).map((option) => option.label),
  ready: canSubmit.value,
}));

watch(
  blueprintSummary,
  (summary) => {
    emit("blueprint", summary);
  },
  { immediate: true },
);

watch(
  () => props.selectedSubjectId,
  (value) => {
    const next = value ?? "";
    if (next !== selectedSubjectId.value) {
      selectedSubjectId.value = next;
      selectedPointIds.value = [];
      selectedBloomLevels.value = [];
      localError.value = "";
      applyInitialPoint();
    }
  },
);

function applyInitialPoint(): void {
  const pointId = props.initialPointId;
  if (!pointId) return;
  const chapter = chapterOptions.value.find((item) =>
    (item.knowledge_points ?? []).some(
      (point) => point.id === pointId && point.is_active,
    ),
  );
  if (!chapter) return;
  if (
    selectedPointIds.value.length === 1 &&
    selectedPointIds.value[0] === pointId
  ) {
    return;
  }
  selectedPointIds.value = [pointId];
  selectedBloomLevels.value = [];
  localError.value = "";
  expandedChapters.value = new Set([...expandedChapters.value, chapter.id]);
}

watch(
  () =>
    [
      props.initialPointId,
      props.selectedSubjectId,
      props.chapters,
    ] as const,
  () => {
    applyInitialPoint();
  },
  { immediate: true },
);

watch(allowedBloomLevels, (allowed) => {
  selectedBloomLevels.value = selectedBloomLevels.value.filter((level) =>
    allowed.includes(level),
  );
});

function changeSubject(): void {
  selectedPointIds.value = [];
  selectedBloomLevels.value = [];
  localError.value = "";
  emit("select-subject", selectedSubjectId.value);
}

function submit(): void {
  localError.value = "";
  if (!canSubmit.value || !selectedSubjectId.value) {
    localError.value =
      selectedPointIds.value.length === 0
        ? "请选择课程和至少一个考点"
        : "题型数量或总题量不符合要求";
    return;
  }
  const questionCounts: Partial<Record<ObjectiveQuestionType, number>> = {};
  for (const type of OBJECTIVE_QUESTION_TYPES) {
    const count = selectedCounts.value[type];
    if (typeof count === "number" && count > 0) {
      questionCounts[type] = count;
    }
  }
  const orderedBloom = BLOOM_OPTIONS.map((option) => option.value).filter(
    (level) => selectedBloomLevels.value.includes(level),
  );
  emit("submit", {
    subjectId: selectedSubjectId.value,
    knowledgePointIds: [...selectedPointIds.value].sort(),
    questionCounts,
    difficulty: selectedDifficulty.value,
    bloomLevels: orderedBloom,
  });
}
</script>

<template>
  <section class="generation-card generation-form-card" aria-labelledby="generation-form-title">
    <header class="workspace-section-heading">
      <div>
        <h2 id="generation-form-title">选择练习范围</h2>
      </div>
    </header>

    <p v-if="loading" class="loading-line" aria-live="polite">正在加载课程与考点…</p>
    <p v-else-if="subjects.length === 0" class="generation-empty-note">
      当前没有启用的课程，请联系管理员先在知识体系中建立课程和考点。
    </p>

    <form
      v-else
      id="generation-form"
      class="generation-form"
      novalidate
      @submit.prevent="submit"
    >
      <CourseContextField
        id="generation-subject"
        v-model="selectedSubjectId"
        :subjects="subjects"
        :disabled="creating"
        @change="changeSubject"
      />

      <fieldset class="generation-points-fieldset">
        <legend>考点范围</legend>
        <p v-if="chapterOptions.length === 0" class="generation-empty-note">
          该课程还没有启用的考点。
        </p>
        <template v-else>
          <div class="generation-point-search">
            <label class="generation-point-search__field">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">
                <circle cx="11" cy="11" r="6.5" />
                <path d="m16 16 4 4" />
              </svg>
              <input
                v-model="pointQuery"
                type="search"
                name="knowledge-point-search"
                aria-label="搜索考点"
                placeholder="搜索考点名称或编码"
                autocomplete="off"
                :disabled="creating"
              />
            </label>
            <span v-if="normalizedPointQuery" class="generation-point-search__count">
              匹配 {{ filteredPointCount }} 个考点
            </span>
          </div>
          <div class="generation-points-scroll" tabindex="-1">
            <p
              v-if="filteredChapters.length === 0"
              class="generation-empty-note"
            >
              没有匹配的考点，请换个关键词。
            </p>
            <div
              v-for="chapter in filteredChapters"
              :key="chapter.id"
              class="generation-chapter"
            >
              <div class="generation-chapter__head">
                <button
                  type="button"
                  :aria-expanded="normalizedPointQuery ? true : expandedChapters.has(chapter.id)"
                  @click="toggleChapter(chapter.id)"
                >
                  <svg aria-hidden="true" viewBox="0 0 24 24">
                    <path d="m8 10 4 4 4-4" />
                  </svg>
                  <strong>{{ chapter.name }}</strong>
                  <small>{{ chapterPointIds(chapter).length }} 个考点</small>
                </button>
                <label>
                  <input
                    type="checkbox"
                    :checked="chapterSelected(chapter)"
                    :disabled="creating"
                    @change="toggleChapterSelection(chapter)"
                  />
                  <span>全选本章</span>
                </label>
              </div>
              <div
                v-show="normalizedPointQuery || expandedChapters.has(chapter.id)"
                class="generation-point-grid"
              >
                <label
                  v-for="point in chapter.knowledge_points"
                  :key="point.id"
                  class="generation-point-option"
                  :class="{ 'generation-point-option--selected': selectedPointIds.includes(point.id) }"
                >
                  <input
                    v-model="selectedPointIds"
                    type="checkbox"
                    name="knowledge-point"
                    :value="point.id"
                    :disabled="creating"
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
              :disabled="creating"
              @click="removeSelectedPoint(point.id)"
            >
              {{ point.name }}
              <span aria-hidden="true">×</span>
            </button>
          </div>
        </template>
      </fieldset>

      <fieldset
        v-if="allowedBloomLevels.length > 0"
        class="generation-bloom-fieldset"
      >
        <legend>认知层次（可选）</legend>
        <div class="generation-bloom-options">
          <label
            v-for="option in BLOOM_OPTIONS.filter((item) => allowedBloomLevels.includes(item.value))"
            :key="option.value"
            class="generation-bloom-option"
          >
            <input
              v-model="selectedBloomLevels"
              type="checkbox"
              name="bloom"
              :value="option.value"
              :disabled="creating"
            />
            <span>{{ option.label }}</span>
          </label>
        </div>
      </fieldset>

      <fieldset class="generation-counts-fieldset">
        <legend>题型配比</legend>
        <p class="generation-mix-total" aria-live="polite">
          <strong>{{ totalCount }}</strong>
          <span>/ 20 题</span>
        </p>
        <div
          class="generation-mix-bar"
          role="img"
          :aria-label="mixAriaLabel"
        >
          <i
            v-for="type in OBJECTIVE_QUESTION_TYPES"
            v-show="selectedCounts[type] > 0"
            :key="type"
            :class="`generation-mix-bar__${type}`"
            :style="{ width: `${countPercent(type)}%` }"
          ></i>
          <span v-if="totalCount === 0" aria-hidden="true"></span>
        </div>
        <div class="generation-mix-scale" aria-hidden="true">
          <span>0</span>
          <span>20</span>
        </div>
        <div class="generation-count-grid">
          <div
            v-for="type in OBJECTIVE_QUESTION_TYPES"
            :key="type"
            v-show="showMoreQuestionTypes || CORE_QUESTION_TYPES.includes(type) || selectedCounts[type] > 0"
            class="generation-count-row"
            :class="`generation-count-row--${type}`"
          >
            <label :for="`generation-count-${type}`">
              <svg class="generation-count-icon" aria-hidden="true" viewBox="0 0 24 24">
                <path
                  v-for="(path, index) in QUESTION_TYPE_ICONS[type]"
                  :key="index"
                  :d="path"
                />
              </svg>
              <span>{{ QUESTION_TYPE_LABELS[type] }}</span>
            </label>
            <span class="generation-count-stepper">
              <button
                type="button"
                :aria-label="`减少${QUESTION_TYPE_LABELS[type]}数量`"
                :disabled="creating || selectedCounts[type] <= 0"
                @click="adjustCount(type, -1)"
              >−</button>
              <input
                :id="`generation-count-${type}`"
                v-model.number="selectedCounts[type]"
                type="number"
                :name="`count-${type}`"
                min="0"
                :max="maxCountFor(type)"
                step="1"
                :disabled="creating"
                @input="normalizeCount(type)"
              />
              <button
                type="button"
                :aria-label="`增加${QUESTION_TYPE_LABELS[type]}数量`"
                :disabled="creating || selectedCounts[type] >= maxCountFor(type)"
                @click="adjustCount(type, 1)"
              >+</button>
            </span>
          </div>
        </div>
        <button
          v-if="showMoreQuestionTypes || hiddenMoreTypeCount > 0"
          class="generation-more-types"
          :class="{ 'generation-more-types--open': showMoreQuestionTypes }"
          type="button"
          :aria-expanded="showMoreQuestionTypes"
          @click="showMoreQuestionTypes = !showMoreQuestionTypes"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="m8 10 4 4 4-4" />
          </svg>
          <span>{{ showMoreQuestionTypes ? "收起更多题型" : `更多题型（${hiddenMoreTypeCount}）` }}</span>
        </button>
        <p
          class="visually-hidden generation-count-summary"
          :class="{ 'generation-count-summary--invalid': !countsValid || !countRangeValid }"
          data-testid="generation-count-summary"
          role="status"
        >
          合计 {{ totalCount }} 题（需 5–20 题）<template v-if="!countsValid">；每种题型数量需为 0 到 20 的整数</template>
        </p>
      </fieldset>

      <fieldset class="generation-difficulty-fieldset">
        <legend>难度</legend>
        <select
          id="generation-difficulty"
          v-model="selectedDifficulty"
          class="visually-hidden"
          name="difficulty"
          tabindex="-1"
          aria-hidden="true"
          :disabled="creating"
          @change="difficultyDefaultsTouched = true"
        >
          <option value="auto">自动</option>
          <option value="basic">基础</option>
          <option value="intermediate">提高</option>
          <option value="advanced">进阶</option>
        </select>
        <div class="generation-difficulty-options">
          <label
            v-for="option in DIFFICULTY_OPTIONS"
            :key="option.value"
            class="generation-difficulty-option"
            :class="{ 'generation-difficulty-option--selected': selectedDifficulty === option.value }"
          >
            <input
              v-model="selectedDifficulty"
              type="radio"
              name="difficulty"
              :value="option.value"
              :disabled="creating"
              @change="difficultyDefaultsTouched = true"
            />
            <span>
              <strong>{{ option.label }}</strong>
              <span
                v-if="option.level > 0"
                class="generation-level-ticks"
                aria-hidden="true"
              >
                <i v-for="level in 3" :key="level" :class="{ active: option.level >= level }"></i>
              </span>
            </span>
          </label>
        </div>
      </fieldset>

      <p v-if="localError" class="form-notice" role="alert">{{ localError }}</p>
      <p v-if="serverError" class="form-notice" role="alert">{{ serverError }}</p>
    </form>
  </section>
</template>
