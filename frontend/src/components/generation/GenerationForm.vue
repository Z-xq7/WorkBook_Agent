<script setup lang="ts">
import { computed, ref, watch } from "vue";

import { BLOOM_OPTIONS } from "@/api/knowledge";
import type {
  BloomLevel,
  Chapter,
  Difficulty,
  Subject,
} from "@/api/knowledge";
import type { GenerationInput } from "@/stores/generation";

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

const selectedSubjectId = ref(props.selectedSubjectId ?? "");
const selectedPointIds = ref<string[]>([]);
const selectedCount = ref(1);
const selectedDifficulty = ref<Difficulty | "auto">("auto");
const selectedBloomLevels = ref<BloomLevel[]>([]);
const localError = ref("");

const chapterOptions = computed(() =>
  props.chapters.filter(
    (chapter) =>
      chapter.is_active && (chapter.knowledge_points?.length ?? 0) > 0,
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

const canSubmit = computed(
  () =>
    Boolean(selectedSubjectId.value) &&
    selectedPointIds.value.length > 0 &&
    selectedCount.value >= 1 &&
    selectedCount.value <= 5 &&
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
    localError.value = "请选择课程和至少一个考点";
    return;
  }
  const orderedBloom = BLOOM_OPTIONS.map((option) => option.value).filter(
    (level) => selectedBloomLevels.value.includes(level),
  );
  emit("submit", {
    subjectId: selectedSubjectId.value,
    knowledgePointIds: [...selectedPointIds.value].sort(),
    singleChoiceCount: selectedCount.value,
    difficulty: selectedDifficulty.value,
    bloomLevels: orderedBloom,
  });
}
</script>

<template>
  <section class="generation-card generation-form-card" aria-labelledby="generation-form-title">
    <header class="workspace-section-heading">
      <div>
        <p class="section-label">生成条件</p>
        <h2 id="generation-form-title">选择练习范围</h2>
      </div>
      <span class="tag indigo">单选题</span>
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
        <div v-for="chapter in chapterOptions" :key="chapter.id" class="generation-chapter">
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
      </fieldset>

      <div class="generation-form-row">
        <label class="knowledge-field" for="generation-count">
          <span>题量</span>
          <select
            id="generation-count"
            v-model.number="selectedCount"
            name="count"
            :disabled="creating"
          >
            <option v-for="count in 5" :key="count" :value="count">{{ count }} 题</option>
          </select>
        </label>
        <label class="knowledge-field" for="generation-difficulty">
          <span>难度</span>
          <select
            id="generation-difficulty"
            v-model="selectedDifficulty"
            name="difficulty"
            :disabled="creating"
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
    </form>
  </section>
</template>
