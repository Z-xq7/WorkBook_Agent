<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import ConfirmDialog from "@/components/ConfirmDialog.vue";
import EmptyState from "@/components/EmptyState.vue";

import { ApiError } from "@/api/http";
import { listTree, type KnowledgeTree } from "@/api/knowledge";
import {
  copyAdminPresetPaper,
  deleteAdminPresetPaper,
  listAdminPresetPapers,
  offlineAdminPresetPaper,
  PRESET_KIND_LABELS,
  PRESET_KIND_OPTIONS,
  PRESET_STATUS_LABELS,
  publishAdminPresetPaper,
  validateAdminPresetPaper,
  type PresetKind,
  type PresetPaperAdminPage,
  type PresetPaperAdminSummary,
  type PresetStatus,
} from "@/api/presetPapers";
import { presetRatioText } from "@/utils/presetDisplay";

const PAGE_SIZE = 20;
const STATUS_OPTIONS: { value: PresetStatus; label: string }[] = [
  { value: "draft", label: "草稿" },
  { value: "published", label: "已上架" },
  { value: "maintenance", label: "待维护" },
  { value: "offline", label: "已下架" },
];

const router = useRouter();
const route = useRoute();
const routeStatus = typeof route.query.status === "string" ? route.query.status : "";
const initialStatus: PresetStatus | "" = STATUS_OPTIONS.some(
  (option) => option.value === routeStatus,
)
  ? (routeStatus as PresetStatus)
  : "";
const tree = ref<KnowledgeTree>({ subjects: [], relations: [] });
const subjectId = ref("");
const kind = ref<PresetKind | "">("");
const status = ref<PresetStatus | "">(initialStatus);
const searchInput = ref("");
const appliedSearch = ref("");
const page = ref(1);
const loading = ref(true);
const error = ref("");
const data = ref<PresetPaperAdminPage | null>(null);
const busy = ref<{ id: string; action: string } | null>(null);
const statusMessage = ref("");
const actionError = ref("");
const actionIssues = ref<string[]>([]);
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
    status.value === "" &&
    appliedSearch.value === "",
);

function statusClass(value: PresetStatus): string {
  if (value === "published") {
    return "green";
  }
  if (value === "maintenance") {
    return "amber";
  }
  if (value === "draft") {
    return "indigo";
  }
  return "";
}

const PRESET_KIND_ICONS: Record<PresetKind, string[]> = {
  kp_drill: [
    "M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17z",
    "M12 7v5l3 2",
  ],
  chapter: [
    "M4.5 5.5h6v6h-6z",
    "M13.5 5.5h6v6h-6z",
    "M4.5 13.5h6v5h-6z",
    "M13.5 13.5h6v5h-6z",
  ],
  type_drill: [
    "M5 5.5l3 3 5-5 3 3",
    "M5 13l3 3 5-5 3 3",
    "M5 19.5h14",
  ],
  mock: [
    "M6 3.5h9l3.5 3.5v13.5H6z",
    "M9 11h6",
    "M9 14.5h6",
    "M9 18h4",
  ],
};

function kindIcon(value: PresetKind): string[] {
  return PRESET_KIND_ICONS[value];
}

function formatLastValidated(value: string | null): string {
  if (!value) {
    return "尚未校验";
  }
  return new Date(value).toLocaleString("zh-CN");
}

function isBusy(id: string): boolean {
  return busy.value?.id === id;
}

function actionLabel(id: string, action: string, label: string): string {
  return busy.value?.id === id && busy.value.action === action
    ? "处理中…"
    : label;
}

function clearFeedback(): void {
  statusMessage.value = "";
  actionError.value = "";
  actionIssues.value = [];
}

function issueMessages(reason: ApiError): string[] {
  const issues = reason.details?.issues;
  if (!Array.isArray(issues)) {
    return [];
  }
  return issues
    .map((issue) =>
      issue && typeof issue === "object" && "message" in issue
        ? String((issue as { message: unknown }).message)
        : "",
    )
    .filter((message) => message.length > 0);
}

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
    const result = await listAdminPresetPapers({
      subject_id: subjectId.value,
      kind: kind.value,
      status: status.value,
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
      reason instanceof ApiError ? reason.message : "预置卷列表加载失败";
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

async function copyPaper(paper: PresetPaperAdminSummary): Promise<void> {
  if (busy.value) {
    return;
  }
  clearFeedback();
  busy.value = { id: paper.id, action: "copy" };
  try {
    const created = await copyAdminPresetPaper(paper.id);
    await router.push(`/admin/preset-papers/${created.id}`);
  } catch (reason) {
    actionError.value =
      reason instanceof ApiError ? reason.message : "复制预置卷失败，请稍后重试";
  } finally {
    busy.value = null;
  }
}

async function validatePaper(paper: PresetPaperAdminSummary): Promise<void> {
  if (busy.value) {
    return;
  }
  clearFeedback();
  busy.value = { id: paper.id, action: "validate" };
  try {
    const result = await validateAdminPresetPaper(paper.id);
    const replaced = result.validity.replaced_count;
    const invalid = result.validity.invalid_count;
    if (replaced > 0 || invalid > 0) {
      statusMessage.value = `已更新 ${replaced} 道题，仍有 ${invalid} 道不可用题。`;
    } else if (result.validation.passed) {
      statusMessage.value = "校验完成，全部通过。";
    } else {
      statusMessage.value = `校验完成，发现 ${result.validation.issues.length} 个问题。`;
    }
    await load();
  } catch (reason) {
    actionError.value =
      reason instanceof ApiError ? reason.message : "校验失败，请稍后重试";
  } finally {
    busy.value = null;
  }
}

async function publishPaper(paper: PresetPaperAdminSummary): Promise<void> {
  if (busy.value) {
    return;
  }
  clearFeedback();
  busy.value = { id: paper.id, action: "publish" };
  try {
    await publishAdminPresetPaper(paper.id, paper.version);
    statusMessage.value = "已上架";
    await load();
  } catch (reason) {
    if (reason instanceof ApiError && reason.code === "PRESET_PAPER_INVALID") {
      const issues = issueMessages(reason);
      if (issues.length > 0) {
        actionIssues.value = issues;
      } else {
        actionError.value = reason.message;
      }
    } else if (
      reason instanceof ApiError &&
      reason.code === "PRESET_PAPER_VERSION_CONFLICT"
    ) {
      actionError.value = reason.message;
      await load();
    } else {
      actionError.value =
        reason instanceof ApiError ? reason.message : "上架失败，请稍后重试";
    }
  } finally {
    busy.value = null;
  }
}

async function offlinePaper(paper: PresetPaperAdminSummary): Promise<void> {
  if (busy.value) {
    return;
  }
  clearFeedback();
  busy.value = { id: paper.id, action: "offline" };
  try {
    await offlineAdminPresetPaper(paper.id, paper.version);
    statusMessage.value = "已下架";
    await load();
  } catch (reason) {
    if (
      reason instanceof ApiError &&
      reason.code === "PRESET_PAPER_VERSION_CONFLICT"
    ) {
      actionError.value = reason.message;
      await load();
    } else {
      actionError.value =
        reason instanceof ApiError ? reason.message : "下架失败，请稍后重试";
    }
  } finally {
    busy.value = null;
  }
}

const pendingDelete = ref<PresetPaperAdminSummary | null>(null);
const deleteBusy = ref(false);

function deletePaper(paper: PresetPaperAdminSummary): void {
  if (busy.value) {
    return;
  }
  pendingDelete.value = paper;
}

function cancelDeletePaper(): void {
  if (!deleteBusy.value) {
    pendingDelete.value = null;
  }
}

async function confirmDeletePaper(): Promise<void> {
  const paper = pendingDelete.value;
  if (!paper || deleteBusy.value) {
    return;
  }
  deleteBusy.value = true;
  clearFeedback();
  busy.value = { id: paper.id, action: "delete" };
  try {
    await deleteAdminPresetPaper(paper.id);
    statusMessage.value = "已删除";
    await load();
  } catch (reason) {
    actionError.value =
      reason instanceof ApiError ? reason.message : "删除失败，请稍后重试";
  } finally {
    busy.value = null;
    deleteBusy.value = false;
    pendingDelete.value = null;
  }
}

watch([subjectId, kind, status], changeFilter);

onMounted(() => {
  void loadTree();
  void load();
});
</script>

<template>
  <section class="preset-admin workspace-view" aria-labelledby="preset-admin-title">
    <div class="workspace-title-row">
      <div>
        <h1 id="preset-admin-title">预置卷管理</h1>
      </div>
      <div class="title-actions">
        <RouterLink
          v-if="!libraryEmpty"
          class="primary-action"
          to="/admin/preset-papers/new"
        >
          新建预置卷
        </RouterLink>
      </div>
    </div>

    <form
      v-if="!libraryEmpty"
      class="preset-filters preset-admin-tools"
      role="search"
      @submit.prevent="applySearch"
    >
      <div class="preset-status-tabs" role="tablist" aria-label="状态筛选">
        <button
          type="button"
          role="tab"
          :aria-selected="status === ''"
          :class="{ active: status === '' }"
          @click="status = ''"
        >
          全部
        </button>
        <button
          v-for="option in STATUS_OPTIONS"
          :key="option.value"
          type="button"
          role="tab"
          :aria-selected="status === option.value"
          :class="{ active: status === option.value }"
          @click="status = option.value"
        >
          {{ option.label }}
        </button>
      </div>
      <label class="knowledge-field" for="preset-admin-subject">
        <span class="visually-hidden">课程</span>
        <select id="preset-admin-subject" v-model="subjectId" name="subject_id" aria-label="课程">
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
      <label class="knowledge-field" for="preset-admin-kind">
        <span class="visually-hidden">卷种</span>
        <select id="preset-admin-kind" v-model="kind" name="kind" aria-label="卷种">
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
      <label
        class="knowledge-field preset-filters__search"
        for="preset-admin-search"
      >
        <span class="visually-hidden">搜索预置卷</span>
        <input
          id="preset-admin-search"
          v-model="searchInput"
          type="search"
          name="search"
          maxlength="64"
          placeholder="搜索预置卷标题"
          aria-label="搜索预置卷"
        />
      </label>
      <button class="secondary-action preset-filters__submit" type="submit">
        搜索
      </button>
      <label class="visually-hidden" for="preset-admin-status">状态</label>
      <select id="preset-admin-status" v-model="status" name="status" class="visually-hidden" tabindex="-1" aria-hidden="true">
        <option value="">全部状态</option>
        <option v-for="option in STATUS_OPTIONS" :key="option.value" :value="option.value">
          {{ option.label }}
        </option>
      </select>
    </form>

    <p v-if="statusMessage" class="preset-status-note" role="status">
      {{ statusMessage }}
    </p>

    <div
      v-if="actionError || actionIssues.length > 0"
      class="form-notice preset-action-error"
      role="alert"
    >
      <p v-if="actionError">{{ actionError }}</p>
      <ul v-if="actionIssues.length > 0" class="preset-issue-list">
        <li v-for="(issue, index) in actionIssues" :key="index">
          {{ issue }}
        </li>
      </ul>
    </div>

    <p v-if="loading" class="loading-line" role="status">
      正在加载预置卷…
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
        title="暂无预置卷"
        description="当前条件下暂无预置卷。"
      >
        <RouterLink class="primary-link" to="/admin/preset-papers/new">
          新建预置卷
        </RouterLink>
      </EmptyState>

      <div v-else class="preset-admin-list">
        <div class="preset-admin-list__head" aria-hidden="true">
          <span>预置卷</span>
          <span>题量 / 时长 / 难度配比</span>
          <span>版本与最近校验</span>
          <span>操作</span>
        </div>
        <article
          v-for="paper in data.items"
          :key="paper.id"
          class="preset-admin-card"
        >
          <div class="preset-admin-card__main">
            <span class="preset-admin-card__icon" :class="`preset-admin-card__icon--${paper.kind}`" aria-hidden="true">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.7"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <path
                  v-for="(path, index) in kindIcon(paper.kind)"
                  :key="index"
                  :d="path"
                />
              </svg>
            </span>
            <div class="preset-admin-card__title">
              <p class="preset-admin-card__eyebrow">
                {{ PRESET_KIND_LABELS[paper.kind] ?? paper.kind }} ·
                {{ paper.subject.name }}
              </p>
              <h2>{{ paper.title }}</h2>
            </div>
            <span class="tag" :class="statusClass(paper.status)">
              {{ PRESET_STATUS_LABELS[paper.status] ?? paper.status }}
            </span>
          </div>

          <dl class="preset-admin-card__meta">
            <div>
              <dt>题量</dt>
              <dd>
                {{ paper.target_count }} 题（已选 {{ paper.item_count }} 题）
              </dd>
            </div>
            <div>
              <dt>预估时长</dt>
              <dd>{{ paper.est_minutes }} 分钟</dd>
            </div>
            <div>
              <dt>难度配比</dt>
              <dd>{{ presetRatioText(paper.difficulty_ratio) }}</dd>
            </div>
            <div>
              <dt>版本</dt>
              <dd>v{{ paper.version }}</dd>
            </div>
            <div>
              <dt>排序</dt>
              <dd>{{ paper.sort_no }}</dd>
            </div>
            <div>
              <dt>最近校验</dt>
              <dd>{{ formatLastValidated(paper.last_validated_at) }}</dd>
            </div>
          </dl>

          <div class="preset-admin-card__actions">
            <RouterLink
              v-if="paper.status !== 'published'"
              class="secondary-action"
              :to="`/admin/preset-papers/${paper.id}`"
            >
              编辑
            </RouterLink>
            <button
              class="secondary-action"
              type="button"
              :disabled="isBusy(paper.id)"
              @click="copyPaper(paper)"
            >
              {{ actionLabel(paper.id, "copy", "复制改卷") }}
            </button>
            <button
              class="secondary-action"
              type="button"
              :disabled="isBusy(paper.id)"
              @click="validatePaper(paper)"
            >
              {{ actionLabel(paper.id, "validate", "校验") }}
            </button>
            <button
              v-if="paper.status !== 'published'"
              class="primary-action"
              type="button"
              :disabled="isBusy(paper.id)"
              @click="publishPaper(paper)"
            >
              {{ actionLabel(paper.id, "publish", "上架") }}
            </button>
            <button
              v-if="paper.status === 'published'"
              class="secondary-action"
              type="button"
              :disabled="isBusy(paper.id)"
              @click="offlinePaper(paper)"
            >
              {{ actionLabel(paper.id, "offline", "下架") }}
            </button>
            <button
              v-if="paper.status !== 'published'"
              class="quiet-button quiet-button--danger"
              type="button"
              :disabled="isBusy(paper.id)"
              @click="deletePaper(paper)"
            >
              {{ actionLabel(paper.id, "delete", "删除") }}
            </button>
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
    <ConfirmDialog
      :open="pendingDelete !== null"
      title="确定删除这份预置卷吗？"
      confirm-text="删除"
      cancel-text="取消"
      danger
      :busy="deleteBusy"
      @confirm="confirmDeletePaper"
      @cancel="cancelDeletePaper"
    >
      <p>删除后不可恢复，学生端将不再展示这份预置卷。</p>
    </ConfirmDialog>
  </section>
</template>
