<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { listExercises, type ExerciseHistory } from "@/api/exercises";
import { ApiError } from "@/api/http";
import { createWorkbookExport, type ExportFormat } from "@/api/workbookExports";
import EmptyState from "@/components/EmptyState.vue";

const router = useRouter();
const route = useRoute();
const history = ref<ExerciseHistory | null>(null);
const status = ref("");
const exportingId = ref("");
const exportError = ref("");
const exportOpenId = ref("");
const exportSignatures = new Map<string, string>();
const exportKeys = new Map<string, string>();
const exportDocx = ref(false);
const exportPdf = ref(true);
const exportMarkdown = ref(false);
const exportFormats = computed<ExportFormat[]>(() => {
  const formats: ExportFormat[] = [];
  if (exportDocx.value) formats.push("docx");
  if (exportPdf.value) formats.push("pdf");
  if (exportMarkdown.value) formats.push("markdown");
  return formats;
});
const page = ref(1);
const error = ref("");

function normalizeDateQuery(value: unknown): string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return "";
  const parsed = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== value) {
    return "";
  }
  return value;
}

const dateFilter = ref(normalizeDateQuery(route.query.date));
const totalPages = computed(() => Math.max(1, Math.ceil((history.value?.total ?? 0) / 20)));
const statusLabels: Record<string, string> = {
  preparing: "准备中", ongoing: "作答中", submitted: "已提交", abandoned: "已放弃",
};
const sourceLabels: Record<string, string> = {
  generation: "智能生成",
  variant: "错题变式",
  wrong_review: "错题复习",
  workbook: "练习册",
  preset_paper: "预置练习册",
  recommendation: "薄弱点推荐",
};
async function load(): Promise<void> {
  error.value = "";
  try {
    history.value = await listExercises(status.value, page.value, 20, dateFilter.value);
  }
  catch (reason) { error.value = reason instanceof ApiError ? reason.message : "练习记录加载失败"; }
}
function changeStatus(): void { page.value = 1; void load(); }

function clearDate(): void {
  dateFilter.value = "";
  page.value = 1;
  void router.replace({ path: "/history" });
  void load();
}

watch(
  () => route.query.date,
  (value) => {
    const next = normalizeDateQuery(value);
    if (next === dateFilter.value) return;
    dateFilter.value = next;
    page.value = 1;
    void load();
  },
);

function selectStatus(next: string): void {
  if (status.value === next) return;
  status.value = next;
  changeStatus();
}

const submittedOnPage = computed(
  () => (history.value?.items ?? []).filter((item) => item.status === "submitted"),
);

function freshKey(): string {
  const uuid = globalThis.crypto?.randomUUID?.();
  if (uuid) return uuid.replaceAll("-", "");
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`.slice(0, 64);
}

function correctRate(item: ExerciseHistory["items"][number]): number {
  if (!item.item_count) return 0;
  return Math.round(((item.correct_count ?? 0) / item.item_count) * 100);
}

/** 行内“导出”按需展开轻量格式面板，默认仅勾选 PDF。 */
function toggleExportPanel(item: ExerciseHistory["items"][number]): void {
  if (exportingId.value) return;
  exportError.value = "";
  if (exportOpenId.value === item.id) {
    exportOpenId.value = "";
    return;
  }
  exportOpenId.value = item.id;
  exportDocx.value = false;
  exportPdf.value = true;
  exportMarkdown.value = false;
}

watch([exportDocx, exportPdf, exportMarkdown], () => {
  exportError.value = "";
});

async function exportItem(item: ExerciseHistory["items"][number]): Promise<void> {
  if (item.status !== "submitted" || exportingId.value) return;
  if (exportFormats.value.length === 0) {
    exportError.value = "请至少选择一种导出格式。";
    return;
  }
  exportingId.value = item.id;
  exportError.value = "";
  const signature = exportFormats.value.join("+");
  let key = exportKeys.get(item.id);
  if (!key || exportSignatures.get(item.id) !== signature) {
    key = freshKey();
    exportKeys.set(item.id, key);
    exportSignatures.set(item.id, signature);
  }
  try {
    await createWorkbookExport("exercise", item.id, exportFormats.value, key);
    exportKeys.delete(item.id);
    exportSignatures.delete(item.id);
    exportOpenId.value = "";
    await router.push("/workbooks");
  } catch (reason) {
    exportError.value = reason instanceof ApiError ? reason.message : "创建导出任务失败，请稍后重试";
  } finally {
    exportingId.value = "";
  }
}

onMounted(() => { void load(); });
</script>

<template>
  <section class="exercise-workspace history-workspace">
    <div class="workspace-title-row">
      <div>
        <h1>练习记录</h1>
      </div>
      <div class="title-actions">
        <RouterLink class="secondary-action" to="/workbooks">导出记录</RouterLink>
      </div>
    </div>

    <div class="history-filterbar">
      <div class="history-tabs" role="tablist" aria-label="状态筛选">
        <button
          v-for="tab in [
            { value: '', label: '全部' },
            { value: 'ongoing', label: '作答中' },
            { value: 'submitted', label: '已提交' },
            { value: 'abandoned', label: '已放弃' },
          ]"
          :key="tab.value"
          type="button"
          role="tab"
          :aria-selected="status === tab.value"
          :class="{ active: status === tab.value }"
          @click="selectStatus(tab.value)"
        >
          {{ tab.label }}
        </button>
      </div>
      <div v-if="dateFilter" class="history-date-filter">
        <span class="history-date-filter__label">日期</span>
        <strong>{{ dateFilter }}</strong>
        <button class="text-button" type="button" @click="clearDate">清除日期</button>
      </div>
      <div class="history-metrics">
        <span>共 <strong>{{ history?.total ?? 0 }}</strong> 份练习</span>
        <span v-if="submittedOnPage.length > 0">
          可导出 <strong>{{ submittedOnPage.length }}</strong> 份
        </span>
      </div>
    </div>

    <p v-if="error" class="form-notice" role="alert">{{ error }}</p>
    <p v-if="exportError" class="form-notice" role="alert">{{ exportError }}</p>
    <div v-if="history" class="history-list">
      <article
        v-for="item in history.items"
        :key="item.id"
        class="kb-card history-item"
        :class="{ 'history-item--exporting': exportOpenId === item.id }"
      >
        <span
          class="history-item__icon"
          :class="`history-item__icon--${item.status}`"
          aria-hidden="true"
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
            <path d="M7 3.5h10a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5H7A1.5 1.5 0 0 1 5.5 19V5A1.5 1.5 0 0 1 7 3.5Z" />
            <path d="M8.5 8.5h7M8.5 12h4.5M8.5 15.5l1.5-1.5 1.5 1.5 2.5-2.5" />
          </svg>
        </span>
        <div class="history-item__body">
          <div class="history-item__head">
            <strong class="history-item__subject">{{ item.subject.name }}</strong>
            <span class="history-item__source">{{ sourceLabels[item.source] ?? item.source }}</span>
            <span class="history-status" :class="`history-status--${item.status}`">
              {{ statusLabels[item.status] ?? item.status }}
            </span>
          </div>
          <div v-if="item.status === 'submitted'" class="history-item__result">
            <span class="history-rate">
              <strong>正确率 {{ correctRate(item) }}%</strong>
              <span class="history-rate__bar" aria-hidden="true">
                <i :style="{ width: `${correctRate(item)}%` }"></i>
              </span>
              <small>{{ item.correct_count ?? 0 }} / {{ item.item_count }} 正确</small>
            </span>
          </div>
          <p v-else class="history-item__result history-item__result--plain">
            已答 {{ item.answered_count }} / {{ item.item_count }} 题
          </p>
          <small class="history-item__time">开始于 {{ new Date(item.started_at).toLocaleString("zh-CN") }}</small>
        </div>
        <div v-if="item.status === 'submitted'" class="history-item__actions">
          <RouterLink class="secondary-action" :to="`/exercises/${item.id}/result`">查看结果</RouterLink>
          <button
            class="secondary-action history-export-trigger"
            type="button"
            aria-haspopup="true"
            :aria-expanded="exportOpenId === item.id"
            :aria-controls="`history-export-panel-${item.id}`"
            :disabled="exportingId === item.id"
            @click="toggleExportPanel(item)"
          >
            {{ exportingId === item.id ? "正在创建…" : "导出" }}
          </button>
        </div>
        <RouterLink v-else-if="item.status === 'ongoing'" class="secondary-action" :to="`/exercises/${item.id}`">继续作答</RouterLink>
        <span v-else class="tag">不可继续</span>

        <div
          v-if="item.status === 'submitted' && exportOpenId === item.id"
          :id="`history-export-panel-${item.id}`"
          class="history-export-panel"
          role="group"
          :aria-label="`导出 ${item.subject.name} 练习记录`"
        >
          <fieldset class="export-format-fieldset">
            <legend>导出格式</legend>
            <label class="preset-check">
              <input v-model="exportDocx" type="checkbox" name="history_export_docx" />
              <span>Word（.docx）</span>
            </label>
            <label class="preset-check">
              <input v-model="exportPdf" type="checkbox" name="history_export_pdf" />
              <span>PDF</span>
            </label>
            <label class="preset-check">
              <input v-model="exportMarkdown" type="checkbox" name="history_export_markdown" />
              <span>Markdown（.md）</span>
            </label>
          </fieldset>
          <p v-if="exportFormats.length === 0" class="field-error" role="alert">
            请至少选择一种导出格式。
          </p>
          <div class="history-export-panel__actions">
            <button
              class="primary-action"
              type="button"
              :disabled="exportingId === item.id || exportFormats.length === 0"
              @click="exportItem(item)"
            >
              {{ exportingId === item.id ? "正在创建…" : "确认导出" }}
            </button>
            <button
              class="secondary-action"
              type="button"
              :disabled="Boolean(exportingId)"
              @click="exportOpenId = ''"
            >
              取消
            </button>
          </div>
        </div>
      </article>
      <div v-if="history.items.length === 0" class="history-empty">
        <EmptyState
          v-if="dateFilter"
          :title="`${dateFilter} 没有练习记录`"
          description="换一天看看，或清除日期筛选查看全部练习记录。"
        >
          <button class="secondary-action" type="button" @click="clearDate">
            清除日期筛选
          </button>
        </EmptyState>
        <EmptyState
          v-else
          title="还没有练习记录"
          description="生成一份个性化练习，完成后结果会保存在这里。"
        >
          <RouterLink class="primary-action" to="/generate">开始生成练习</RouterLink>
        </EmptyState>
      </div>
    </div>
    <div v-if="history && history.total > 20" class="pagination">
      <span>第 {{ page }} / {{ totalPages }} 页 · 共 {{ history.total }} 份</span>
      <div class="inline-actions"><button class="secondary-action" :disabled="page <= 1" @click="page--; load()">上一页</button><button class="secondary-action" :disabled="page >= totalPages" @click="page++; load()">下一页</button></div>
    </div>
  </section>
</template>
