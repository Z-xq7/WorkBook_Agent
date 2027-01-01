<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import EmptyState from "@/components/EmptyState.vue";

import { ApiError } from "@/api/http";
import { listTree, type KnowledgeTree } from "@/api/knowledge";
import {
  listPresetPapers,
  PRESET_DIFFICULTY_LABELS,
  PRESET_DIFFICULTY_ORDER,
  PRESET_KIND_LABELS,
  PRESET_KIND_OPTIONS,
  type PresetDifficulty,
  type PresetKind,
  type PresetPaperPage,
} from "@/api/presetPapers";
import { presetProgressText, presetRatioText } from "@/utils/presetDisplay";

const PAGE_SIZE = 12;

const tree = ref<KnowledgeTree>({ subjects: [], relations: [] });
const subjectId = ref("");
const kind = ref<PresetKind | "">("");
const difficulty = ref<PresetDifficulty | "">("");
const searchInput = ref("");
const appliedSearch = ref("");
const page = ref(1);
const loading = ref(true);
const error = ref("");
const data = ref<PresetPaperPage | null>(null);
let loadSerial = 0;

const activeSubjects = computed(() =>
  tree.value.subjects.filter((subject) => subject.is_active),
);

const totalPages = computed(() =>
  Math.max(1, Math.ceil((data.value?.total ?? 0) / (data.value?.size ?? PAGE_SIZE))),
);
const libraryEmpty = computed(
  () =>
    Boolean(data.value) &&
    data.value?.total === 0 &&
    subjectId.value === "" &&
    kind.value === "" &&
    difficulty.value === "" &&
    appliedSearch.value === "",
);

async function loadTree(): Promise<void> {
  try {
    tree.value = await listTree();
  } catch {
    tree.value = { subjects: [], relations: [] };
  }
}

async function load(): Promise<void> {
  const current = ++loadSerial;
  loading.value = true;
  error.value = "";
  try {
    const result = await listPresetPapers({
      subject_id: subjectId.value,
      kind: kind.value,
      difficulty: difficulty.value,
      search: appliedSearch.value,
      page: page.value,
      size: PAGE_SIZE,
    });
    if (current !== loadSerial) {
      return;
    }
    data.value = result;
  } catch (reason) {
    if (current !== loadSerial) {
      return;
    }
    error.value =
      reason instanceof ApiError ? reason.message : "预置练习册加载失败";
  } finally {
    if (current === loadSerial) {
      loading.value = false;
    }
  }
}

let searchTimer: number | undefined;
const SEARCH_DEBOUNCE_MS = 300;

function runSearch(): void {
  if (searchTimer !== undefined) {
    window.clearTimeout(searchTimer);
    searchTimer = undefined;
  }
  const next = searchInput.value.trim();
  if (next === appliedSearch.value && page.value === 1) return;
  appliedSearch.value = next;
  page.value = 1;
  void load();
}

function applySearch(): void {
  runSearch();
}

function changeFilter(): void {
  page.value = 1;
  void load();
}

function changePage(next: number): void {
  page.value = next;
  void load();
}


function ratioWidth(ratio: Record<string, number>, key: string): string {
  return `${Math.max(0, Math.min(100, ratio[key] ?? 0))}%`;
}

watch([subjectId, kind, difficulty], changeFilter);

// 搜索输入即搜：300ms 防抖后自动请求，不再依赖单独的“搜索”按钮。
watch(searchInput, () => {
  if (searchTimer !== undefined) window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => {
    searchTimer = undefined;
    runSearch();
  }, SEARCH_DEBOUNCE_MS);
});

onMounted(() => {
  void loadTree();
  void load();
});

onBeforeUnmount(() => {
  if (searchTimer !== undefined) window.clearTimeout(searchTimer);
});
</script>

<template>
  <section class="preset-shelf workspace-view" aria-labelledby="preset-shelf-title">
    <div class="preset-shelf__head">
      <div>
        <h1 id="preset-shelf-title">预置练习册</h1>
        <p class="page-positioning">零成本秒开，按专项直接领取</p>
      </div>
      <span
        v-if="activeSubjects.length === 1 && !libraryEmpty"
        class="preset-course-name"
      >{{ activeSubjects[0]!.name }}</span>
      <label
        v-else-if="activeSubjects.length > 1 && !libraryEmpty"
        class="preset-course-select"
        for="preset-filter-subject"
      >
        <span>课程</span>
        <select id="preset-filter-subject" v-model="subjectId" name="subject_id">
          <option value="">全部课程</option>
          <option
            v-for="subject in activeSubjects"
            :key="subject.id"
            :value="subject.id"
          >
            {{ subject.name }}
          </option>
        </select>
      </label>
    </div>

    <form
      v-if="!libraryEmpty"
      class="preset-filterbar"
      role="search"
      @submit.prevent="applySearch"
    >
      <div class="preset-kind-tabs" role="tablist" aria-label="卷种">
        <button
          type="button"
          role="tab"
          :aria-selected="kind === ''"
          :class="{ active: kind === '' }"
          @click="kind = ''"
        >
          全部
        </button>
        <button
          v-for="option in PRESET_KIND_OPTIONS"
          :key="option.value"
          type="button"
          role="tab"
          :aria-selected="kind === option.value"
          :class="{ active: kind === option.value }"
          @click="kind = option.value"
        >
          {{ option.label }}
        </button>
      </div>
      <div class="preset-difficulty-chips" role="group" aria-label="难度">
        <button
          type="button"
          :class="{ active: difficulty === '' }"
          @click="difficulty = ''"
        >
          全部难度
        </button>
        <button
          v-for="key in PRESET_DIFFICULTY_ORDER"
          :key="key"
          type="button"
          :class="{ active: difficulty === key }"
          @click="difficulty = key"
        >
          {{ PRESET_DIFFICULTY_LABELS[key] }}
        </button>
      </div>
      <label class="preset-search-box" for="preset-search">
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4 4" /></svg>
        <input
          id="preset-search"
          v-model="searchInput"
          type="search"
          name="search"
          maxlength="64"
          aria-label="搜索预置卷"
          placeholder="搜索预置卷标题"
        />
      </label>
      <label class="visually-hidden" for="preset-filter-kind">卷种</label>
      <select id="preset-filter-kind" v-model="kind" name="kind" class="visually-hidden" tabindex="-1" aria-hidden="true">
        <option value="">全部卷种</option>
        <option v-for="option in PRESET_KIND_OPTIONS" :key="option.value" :value="option.value">
          {{ option.label }}
        </option>
      </select>
      <label class="visually-hidden" for="preset-filter-difficulty">难度</label>
      <select id="preset-filter-difficulty" v-model="difficulty" name="difficulty" class="visually-hidden" tabindex="-1" aria-hidden="true">
        <option value="">全部难度</option>
        <option v-for="key in PRESET_DIFFICULTY_ORDER" :key="key" :value="key">
          {{ PRESET_DIFFICULTY_LABELS[key] }}
        </option>
      </select>
    </form>

    <p v-if="loading" class="loading-line" role="status">
      正在加载预置练习册…
    </p>

    <div v-else-if="error" class="preset-state">
      <p class="form-notice" role="alert">{{ error }}</p>
      <button class="secondary-action" type="button" @click="load">
        重新加载
      </button>
    </div>

    <template v-else-if="data">
      <EmptyState
        v-if="data.items.length === 0"
        class="preset-empty"
        title="暂无可练的预置卷"
        description="当前条件下暂无可练预置卷。"
      >
        <RouterLink class="secondary-action" to="/workbook/new">
          前往自动组卷
        </RouterLink>
      </EmptyState>

      <div v-else class="preset-card-grid">
        <article
          v-for="paper in data.items"
          :key="paper.id"
          class="preset-card"
        >
          <header class="preset-card__top">
            <span class="preset-card__icon" :class="`preset-card__icon--${paper.kind}`" aria-hidden="true">
              <svg
                v-if="paper.kind === 'chapter'"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z" />
                <path d="M4 18.5A2.5 2.5 0 0 1 6.5 16H20" />
              </svg>
              <svg
                v-else-if="paper.kind === 'mock'"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <circle cx="12" cy="9" r="5" />
                <path d="M9 13.5L8 21l4-2 4 2-1-7.5" />
              </svg>
              <svg
                v-else-if="paper.kind === 'type_drill'"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <path d="M4 20h4L20 8l-4-4L4 16z" />
                <path d="M13.5 6.5l4 4" />
              </svg>
              <svg
                v-else
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <circle cx="12" cy="12" r="8" />
                <circle cx="12" cy="12" r="3.5" />
              </svg>
            </span>
            <p class="section-label">
              {{ PRESET_KIND_LABELS[paper.kind] ?? paper.kind }}
            </p>
          </header>
          <h2>
            <RouterLink :to="`/preset-papers/${paper.id}`">
              {{ paper.title }}
            </RouterLink>
          </h2>
          <p class="preset-card__meta">{{ paper.subject.name }}</p>
          <p v-if="paper.intro" class="preset-card__intro">{{ paper.intro }}</p>
          <p class="preset-card__meta">
            共 {{ paper.target_count }} 题 · 预计 {{ paper.est_minutes }} 分钟
          </p>
          <div class="preset-card__difficulty">
            <span
              v-for="key in PRESET_DIFFICULTY_ORDER"
              :key="key"
              class="preset-card__seg"
              :class="`preset-card__seg--${key}`"
              :style="{ width: ratioWidth(paper.difficulty_ratio, key) }"
            ></span>
          </div>
          <p class="preset-card__meta preset-card__ratio">
            {{ presetRatioText(paper.difficulty_ratio) }}
          </p>
          <p class="preset-progress">{{ presetProgressText(paper) }}</p>
          <div class="preset-card__actions">
            <RouterLink
              class="secondary-action"
              :to="`/preset-papers/${paper.id}`"
            >
              查看详情
            </RouterLink>
            <RouterLink
              v-if="paper.active_exercise_id"
              class="primary-action"
              :to="`/exercises/${paper.active_exercise_id}`"
            >
              继续作答
            </RouterLink>
            <RouterLink
              v-else
              class="primary-action"
              :to="`/preset-papers/${paper.id}`"
            >
              开始练习
            </RouterLink>
          </div>
        </article>
      </div>

      <div v-if="data.total > data.size" class="pagination">
        <span>第 {{ page }} / {{ totalPages }} 页 · 共 {{ data.total }} 份</span>
        <div class="inline-actions">
          <button
            class="secondary-action"
            type="button"
            :disabled="page <= 1"
            @click="changePage(page - 1)"
          >
            上一页
          </button>
          <button
            class="secondary-action"
            type="button"
            :disabled="page >= totalPages"
            @click="changePage(page + 1)"
          >
            下一页
          </button>
        </div>
      </div>
    </template>
  </section>
</template>
