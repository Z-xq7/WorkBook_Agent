<script setup lang="ts">
import { computed, ref, watch } from "vue";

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

const props = defineProps<{
  subjects: Subject[];
  chapters: Chapter[];
  selectedSubjectId: string | null;
  loading: boolean;
  creating: boolean;
  serverError: string;
  conflictTaskId: string | null;
}>();

const emit = defineEmits<{
  submit: [input: GenerationInput];
  "select-subject": [subjectId: string];
  "view-existing": [];
}>();

type QuestionCounts = Record<ObjectiveQuestionType, number>;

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

const canSubmit = computed(
  () =>
    Boolean(selectedSubjectId.value) &&
    selectedPointIds.value.length > 0 &&
    countsValid.value &&
    countRangeValid.value &&
    !props.creating,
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
    }
  },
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

    <form v-else class="generation-form" novalidate @submit.prevent="submit">
      <label class="knowledge-field" for="generation-subject">
        <span>课程</span>
        <select
          id="generation-subject"
          v-model="selectedSubjectId"
          name="subject"
          :disabled="creating"
          @change="changeSubject"
        >
          <option v-for="subject in subjects" :key="subject.id" :value="subject.id">
            {{ subject.name }}
          </option>
        </select>
      </label>

      <fieldset class="generation-points-fieldset">
        <legend>考点范围</legend>
        <p class="field-hint">可多选，题目会按考点顺序轮流生成。</p>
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
              <h3>{{ chapter.name }}</h3>
              <div class="generation-point-grid">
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
        </template>
      </fieldset>

      <fieldset class="generation-counts-fieldset">
        <legend>题型与题量</legend>
        <p class="field-hint">
          题目会按题型顺序与考点顺序轮流生成。简答题与代码编写题由 AI 给出参考评分，代码编写题不执行代码。
        </p>
        <div class="generation-count-grid">
          <label
            v-for="type in OBJECTIVE_QUESTION_TYPES"
            :key="type"
            class="knowledge-field generation-count-field"
            :for="`generation-count-${type}`"
          >
            <span>{{ QUESTION_TYPE_LABELS[type] }}</span>
            <span class="generation-count-input">
              <input
                :id="`generation-count-${type}`"
                v-model.number="selectedCounts[type]"
                type="number"
                :name="`count-${type}`"
                min="0"
                max="20"
                step="1"
                :disabled="creating"
                @input="countDefaultsTouched = true"
              />
              <span>题</span>
            </span>
          </label>
        </div>
        <p
          class="field-hint generation-count-summary"
          :class="{ 'generation-count-summary--invalid': !countsValid || !countRangeValid }"
          data-testid="generation-count-summary"
          role="status"
        >
          合计 {{ totalCount }} 题（需 5–20 题）<template v-if="!countsValid">；每种题型数量需为 0 到 20 的整数</template>
        </p>
      </fieldset>

      <div class="generation-form-row generation-form-row--single">
        <label class="knowledge-field" for="generation-difficulty">
          <span>难度</span>
          <select
            id="generation-difficulty"
            v-model="selectedDifficulty"
            name="difficulty"
            :disabled="creating"
            @change="difficultyDefaultsTouched = true"
          >
            <option value="auto">自动</option>
            <option value="basic">基础</option>
            <option value="intermediate">提高</option>
            <option value="advanced">进阶</option>
          </select>
        </label>
      </div>

      <fieldset class="generation-bloom-fieldset">
        <legend>认知层次（可选）</legend>
        <p class="field-hint">
          {{
            selectedPoints.length === 0
              ? "选择考点后显示共同支持的层次。"
              : "不勾选时自动使用各考点支持的首个层次。"
          }}
        </p>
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

      <p v-if="localError" class="form-notice" role="alert">{{ localError }}</p>
      <p v-if="serverError" class="form-notice" role="alert">{{ serverError }}</p>
      <button
        v-if="conflictTaskId"
        class="secondary-action generation-conflict-action"
        type="button"
        data-testid="view-existing-task"
        @click="emit('view-existing')"
      >
        查看当前任务
      </button>

      <button
        class="primary-action generation-submit"
        type="submit"
        :disabled="!canSubmit"
      >
        {{ creating ? "正在创建…" : "生成练习" }}
      </button>
      <p class="helper-copy">系统会逐题生成并校验，通过后立即展示题目。</p>

      <aside class="generation-summary" aria-label="本次出题概览">
        <h3>本次出题概览</h3>
        <dl class="generation-summary__stats">
          <div>
            <dt>课程</dt>
            <dd>{{ subjects.find((subject) => subject.id === selectedSubjectId)?.name ?? "未选择" }}</dd>
          </div>
          <div>
            <dt>考点</dt>
            <dd>{{ selectedPointIds.length }} 个</dd>
          </div>
          <div>
            <dt>题量</dt>
            <dd>{{ totalCount }} 题</dd>
          </div>
          <div>
            <dt>难度</dt>
            <dd>
              {{
                selectedDifficulty === "auto"
                  ? "自动"
                  : selectedDifficulty === "basic"
                    ? "基础"
                    : selectedDifficulty === "intermediate"
                      ? "提高"
                      : "进阶"
              }}
            </dd>
          </div>
        </dl>
        <div class="generation-summary__types">
          <span v-for="type in OBJECTIVE_QUESTION_TYPES" :key="type">
            {{ QUESTION_TYPE_LABELS[type] }}
            <strong>{{ selectedCounts[type] || 0 }}</strong>
          </span>
        </div>
        <p class="generation-summary__note">
          生成后会自动逐题校验，通过后立即展示题目，可逐题审核再加入练习。
        </p>
      </aside>
    </form>
  </section>
</template>
