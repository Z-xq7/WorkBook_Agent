<script setup lang="ts">
import { computed } from "vue";

import type { KnowledgeTree } from "@/api/knowledge";
import type {
  DocumentStatus,
  LibraryDocument,
} from "@/api/knowledgeBase";

const props = defineProps<{
  documents: LibraryDocument[];
  tree: KnowledgeTree;
  total: number;
  page: number;
  pageSize: number;
  loading: boolean;
  mutating: boolean;
}>();

const emit = defineEmits<{
  pageChange: [page: number];
  chunks: [document: LibraryDocument];
  reprocess: [document: LibraryDocument];
  disable: [document: LibraryDocument];
}>();

const totalPages = computed(() =>
  Math.max(1, Math.ceil(props.total / props.pageSize)),
);

const statusLabels: Record<DocumentStatus, string> = {
  pending: "等待处理",
  processing: "处理中",
  ready: "已完成",
  failed: "处理失败",
  disabled: "已停用",
};

function subjectName(id: string): string {
  return props.tree.subjects.find((subject) => subject.id === id)?.name ?? "未知课程";
}

function chapterName(subjectId: string, chapterId: string | null): string {
  if (!chapterId) {
    return "未指定章节";
  }
  const subject = props.tree.subjects.find((item) => item.id === subjectId);
  return (
    subject?.chapters?.find((chapter) => chapter.id === chapterId)?.name ??
    "未知章节"
  );
}

function mediaLabel(media: LibraryDocument["media_type"]): string {
  if (media === "application/pdf") {
    return "PDF";
  }
  if (media === "text/markdown") {
    return "Markdown";
  }
  if (media === "text/plain") {
    return "TXT";
  }
  return "DOCX";
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatTime(value: string): string {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(value));
}

function canChangeStatus(status: DocumentStatus): boolean {
  return status === "ready" || status === "failed";
}
</script>

<template>
  <div class="document-table-wrap">
    <table class="document-table">
      <thead>
        <tr>
          <th scope="col">资料</th>
          <th scope="col">归属</th>
          <th scope="col">格式</th>
          <th scope="col">状态</th>
          <th scope="col">片段</th>
          <th scope="col">更新时间</th>
          <th scope="col"><span class="visually-hidden">操作</span></th>
        </tr>
      </thead>
      <tbody>
        <tr v-if="loading && documents.length === 0">
          <td colspan="7" class="table-empty">正在加载课程资料…</td>
        </tr>
        <tr v-else-if="documents.length === 0">
          <td colspan="7" class="table-empty">
            <strong>还没有符合条件的资料</strong>
            <span>上传课程讲义、考纲或标准答案后，可在这里查看处理进度。</span>
          </td>
        </tr>
        <template v-else>
          <tr v-for="document in documents" :key="document.id">
            <td data-label="资料">
              <div class="document-title-cell">
                <strong>{{ document.title }}</strong>
                <small>{{ document.original_filename }}</small>
                <span
                  v-if="document.processing_error"
                  class="document-failure"
                  role="status"
                >
                  {{ document.processing_error }}
                </span>
              </div>
            </td>
            <td data-label="归属">
              <div class="document-scope-cell">
                <span>{{ subjectName(document.subject_id) }}</span>
                <small>{{ chapterName(document.subject_id, document.chapter_id) }}</small>
              </div>
            </td>
            <td data-label="格式">
              <div class="document-format-cell">
                <span>{{ mediaLabel(document.media_type) }}</span>
                <small class="cell-muted">· {{ formatBytes(document.file_size) }}</small>
              </div>
            </td>
            <td data-label="状态">
              <span
                class="tag"
                :class="{
                  indigo: document.status === 'processing',
                  sky: document.status === 'pending',
                  green: document.status === 'ready',
                  red: document.status === 'failed',
                }"
              >
                {{ statusLabels[document.status] }}
              </span>
            </td>
            <td data-label="片段">
              <div class="document-chunks-summary">
                <span>{{ document.chunk_count }} 段</span>
                <span
                  v-if="document.quarantined_count > 0"
                  class="tag red quarantine-count"
                >
                  隔离 {{ document.quarantined_count }}
                </span>
              </div>
            </td>
            <td data-label="更新时间">{{ formatTime(document.updated_at) }}</td>
            <td data-label="操作" class="document-actions">
              <button
                class="quiet-button"
                type="button"
                :disabled="loading"
                @click="emit('chunks', document)"
              >
                查看片段
              </button>
              <button
                v-if="canChangeStatus(document.status)"
                class="quiet-button"
                type="button"
                :disabled="mutating"
                @click="emit('reprocess', document)"
              >
                重新处理
              </button>
              <button
                v-if="document.status !== 'disabled'"
                class="quiet-button quiet-button--danger"
                type="button"
                :disabled="mutating || !canChangeStatus(document.status)"
                @click="emit('disable', document)"
              >
                停用
              </button>
            </td>
          </tr>
        </template>
      </tbody>
    </table>

    <footer v-if="total > 0" class="pagination" aria-label="资料分页">
      <span>共 {{ total }} 份资料，第 {{ page }} / {{ totalPages }} 页</span>
      <div class="inline-actions">
        <button
          class="secondary-action"
          type="button"
          :disabled="page <= 1 || loading"
          @click="emit('pageChange', page - 1)"
        >
          上一页
        </button>
        <button
          class="secondary-action"
          type="button"
          :disabled="page >= totalPages || loading"
          @click="emit('pageChange', page + 1)"
        >
          下一页
        </button>
      </div>
    </footer>
  </div>
</template>
