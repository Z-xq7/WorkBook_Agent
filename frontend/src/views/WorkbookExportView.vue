<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";

import EmptyState from "@/components/EmptyState.vue";

import { ApiError } from "@/api/http";
import {
  downloadWorkbookExportFile,
  listWorkbookExports,
  retryWorkbookExport,
  type ExportKind,
  type WorkbookExportFile,
  type WorkbookExportItem,
} from "@/api/workbookExports";
import { triggerBlobDownload } from "@/utils/download";

const PAGE_SIZE = 20;
const POLL_INTERVAL_MS = 1500;

const loading = ref(true);
const error = ref("");
const actionError = ref("");
const items = ref<WorkbookExportItem[]>([]);
const total = ref(0);
const page = ref(1);
const retryingId = ref("");
const downloadingKey = ref("");

let timer: ReturnType<typeof setTimeout> | null = null;
let disposed = false;
let requestSerial = 0;

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / PAGE_SIZE)));
const hasActive = computed(() =>
  items.value.some((item) => item.status === "pending" || item.status === "running"),
);

const sourceLabels: Record<string, string> = {
  preset_paper: "预置卷",
  exercise: "练习",
  wrong_questions: "错题",
};
const formatLabels: Record<string, string> = {
  docx: "Word",
  pdf: "PDF",
  markdown: "Markdown",
};
const kindLabels: Record<string, string> = {
  question: "题目卷",
  answer: "答案卷",
  wrong: "错题集",
};
const statusLabels: Record<string, string> = {
  pending: "排队中",
  running: "导出中",
  succeeded: "已完成",
  failed: "失败",
  partially_succeeded: "部分完成",
  cancelled: "已取消",
};

function statusTone(status: string): string {
  if (status === "succeeded") return "green";
  if (status === "failed" || status === "cancelled") return "red";
  return "indigo";
}

function clearTimer(): void {
  if (timer !== null) {
    clearTimeout(timer);
    timer = null;
  }
}

function schedulePoll(): void {
  clearTimer();
  if (disposed || !hasActive.value) {
    return;
  }
  timer = setTimeout(() => {
    void load(true);
  }, POLL_INTERVAL_MS);
}

async function load(silent = false): Promise<void> {
  const current = ++requestSerial;
  if (!silent) {
    loading.value = true;
    error.value = "";
  }
  try {
    const result = await listWorkbookExports(page.value, PAGE_SIZE);
    if (current !== requestSerial) {
      return;
    }
    items.value = result.items;
    total.value = result.total;
    error.value = "";
  } catch (reason) {
    if (current !== requestSerial) {
      return;
    }
    error.value = reason instanceof ApiError ? reason.message : "导出记录加载失败";
  } finally {
    if (current === requestSerial) {
      loading.value = false;
      schedulePoll();
    }
  }
}

async function changePage(next: number): Promise<void> {
  if (next < 1 || next > totalPages.value) {
    return;
  }
  page.value = next;
  clearTimer();
  await load();
}

async function retry(item: WorkbookExportItem): Promise<void> {
  if (retryingId.value || item.status !== "failed") {
    return;
  }
  retryingId.value = item.id;
  actionError.value = "";
  try {
    await retryWorkbookExport(item.id);
    await load(true);
  } catch (reason) {
    actionError.value = reason instanceof ApiError ? reason.message : "重试失败，请稍后重试";
  } finally {
    retryingId.value = "";
  }
}

function downloadKey(item: WorkbookExportItem, file: WorkbookExportFile): string {
  return `${item.id}-${file.kind}-${file.format}`;
}

async function download(item: WorkbookExportItem, file: WorkbookExportFile): Promise<void> {
  const key = downloadKey(item, file);
  if (downloadingKey.value) {
    return;
  }
  downloadingKey.value = key;
  actionError.value = "";
  try {
    const result = await downloadWorkbookExportFile(item.id, file.kind, file.format);
    triggerBlobDownload(result.blob, result.filename);
  } catch (reason) {
    actionError.value = reason instanceof ApiError ? reason.message : "下载失败，请稍后重试";
  } finally {
    if (downloadingKey.value === key) {
      downloadingKey.value = "";
    }
  }
}

function formatCreatedAt(value: string): string {
  return new Date(value).toLocaleString("zh-CN");
}

onMounted(() => {
  void load();
});

onUnmounted(() => {
  disposed = true;
  requestSerial += 1;
  clearTimer();
});
</script>

<template>
  <section class="export-records workspace-view" aria-labelledby="export-records-title">
    <header class="workspace-heading">
      <p class="section-label">练习册导出</p>
      <h1 id="export-records-title">导出记录</h1>
      <p class="workspace-lead">导出异步生成，完成后在此下载题目卷、答案卷或错题集。</p>
    </header>

    <p v-if="loading" class="loading-line" role="status">正在加载导出记录…</p>
    <template v-else-if="error && items.length === 0">
      <p class="form-notice" role="alert">{{ error }}</p>
      <div class="inline-actions">
        <button class="secondary-action" type="button" @click="load()">重新加载</button>
      </div>
    </template>
    <template v-else>
      <div v-if="error" class="inline-actions">
        <p class="form-notice" role="alert">{{ error }}</p>
        <button class="secondary-action" type="button" @click="load()">重新加载</button>
      </div>
      <p v-if="actionError" class="form-notice" role="alert">{{ actionError }}</p>

      <EmptyState
        v-if="items.length === 0"
        class="kb-card export-empty"
        title="还没有导出记录"
        description="导出异步生成。可从预置练习册、练习记录发起导出，或在错题本勾选错题导出，完成后会显示在这里。"
      >
        <RouterLink class="primary-action" to="/preset-papers">去预置练习册</RouterLink>
        <RouterLink class="secondary-action" to="/history">去练习记录</RouterLink>
      </EmptyState>

      <div v-else class="export-list">
        <article v-for="item in items" :key="item.id" class="kb-card export-card">
          <header class="export-card__head">
            <div class="export-card__title">
              <p class="section-label">
                {{ sourceLabels[item.source] ?? item.source }} · {{ item.subject_name }}
              </p>
              <h2>{{ item.title }}</h2>
            </div>
            <span class="tag" :class="statusTone(item.status)">
              {{ statusLabels[item.status] ?? item.status }}
            </span>
          </header>

          <dl class="export-meta">
            <div>
              <dt>题量</dt>
              <dd>{{ item.item_count }} 题</dd>
            </div>
            <div>
              <dt>导出格式</dt>
              <dd>{{ item.formats.map((format) => formatLabels[format] ?? format).join(" + ") }}</dd>
            </div>
            <div>
              <dt>创建时间</dt>
              <dd>{{ formatCreatedAt(item.created_at) }}</dd>
            </div>
            <div v-if="item.status === 'pending' || item.status === 'running'">
              <dt>进度</dt>
              <dd>{{ item.progress.done }} / {{ item.progress.total }}</dd>
            </div>
          </dl>

          <p v-if="item.replaced_count > 0" class="preset-status-note" role="status">
            本卷已更新 {{ item.replaced_count }} 道题。
          </p>

          <template v-if="item.status === 'succeeded'">
            <div class="export-file-actions" aria-label="导出文件下载">
              <button
                v-for="file in item.files"
                :key="`${file.kind}-${file.format}`"
                class="secondary-action"
                type="button"
                :disabled="Boolean(downloadingKey)"
                @click="download(item, file)"
              >
                {{
                  downloadingKey === downloadKey(item, file)
                    ? "下载中…"
                    : `${kindLabels[file.kind] ?? file.kind} ${formatLabels[file.format] ?? file.format}`
                }}
              </button>
            </div>
          </template>
          <template v-else-if="item.status === 'failed'">
            <p class="form-notice" role="alert">
              {{ item.error_message || "导出失败，请重试" }}
            </p>
            <button
              class="primary-action"
              type="button"
              :disabled="Boolean(retryingId)"
              @click="retry(item)"
            >
              {{ retryingId === item.id ? "正在重试…" : "重试" }}
            </button>
          </template>
          <p v-else class="helper-copy">
            导出进行中，页面会自动刷新进度。
          </p>
        </article>
      </div>

      <div v-if="total > PAGE_SIZE" class="pagination">
        <span>第 {{ page }} / {{ totalPages }} 页 · 共 {{ total }} 份</span>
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
