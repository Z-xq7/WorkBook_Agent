<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";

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

function applySearch(): void {
  appliedSearch.value = searchInput.value.trim();
  page.value = 1;
  void load();
}

function changeFilter(): void {
  page.value = 1;
  void load();
}

function changePage(next: number): void {
  page.value = next;
  void load();
}

watch([subjectId, kind, difficulty], changeFilter);

onMounted(() => {
  void loadTree();
  void load();
});
</script>

<template>
  <section class="preset-shelf workspace-view" aria-labelledby="preset-shelf-title">
    <p class="section-label">预置练习册</p>
    <h1 id="preset-shelf-title">预置练习册书架</h1>
    <p class="workspace-lead">
      成套预置、秒开不调用模型；可按需追加我的薄弱题。
    </p>

    <form class="preset-filters" role="search" @submit.prevent="applySearch">
      <label class="knowledge-field" for="preset-filter-subject">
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
      <label class="knowledge-field" for="preset-filter-kind">
        <span>卷种</span>
        <select id="preset-filter-kind" v-model="kind" name="kind">
          <option value="">全部卷种</option>
          <option
            v-for="option in PRESET_KIND_OPTIONS"
            :key="option.value"
            :value="option.value"
          >
            {{ option.label }}
          </option>
        </select>
      </label>
      <label class="knowledge-field" for="preset-filter-difficulty">
        <span>难度</span>
        <select
          id="preset-filter-difficulty"
          v-model="difficulty"
          name="difficulty"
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
      <label class="knowledge-field preset-filters__search" for="preset-search">
        <span>搜索预置卷</span>
        <input
          id="preset-search"
          v-model="searchInput"
          type="search"
          name="search"
          maxlength="64"
          placeholder="输入标题关键词"
        />
      </label>
      <button class="secondary-action preset-filters__submit" type="submit">
        搜索
      </button>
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
          <p class="section-label">
            {{ PRESET_KIND_LABELS[paper.kind] ?? paper.kind }}
          </p>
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
          <p class="preset-card__meta">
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
