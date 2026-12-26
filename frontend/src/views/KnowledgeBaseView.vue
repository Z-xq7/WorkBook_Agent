<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import type {
  DocumentStatus,
  DocumentUploadInput,
  LibraryDocument,
  RetrievalRequest,
  RetrievalResponse,
} from "@/api/knowledgeBase";
import DocumentTable from "@/components/knowledge-base/DocumentTable.vue";
import DocumentUploadDialog from "@/components/knowledge-base/DocumentUploadDialog.vue";
import RetrievalWorkbench from "@/components/knowledge-base/RetrievalWorkbench.vue";
import { useKnowledgeBaseStore } from "@/stores/knowledgeBase";

const store = useKnowledgeBaseStore();
const uploadOpen = ref(false);
const filterTitle = ref("");
const filterSubject = ref("");
const filterChapter = ref("");
const filterStatus = ref<DocumentStatus | "">("");

const filterChapters = computed(
  () =>
    store.tree.subjects
      .find((subject) => subject.id === filterSubject.value)
      ?.chapters?.filter((chapter) => chapter.is_active) ?? [],
);

const detailTotalPages = computed(() =>
  Math.max(1, Math.ceil(store.chunksTotal / store.chunksPageSize)),
);

watch(
  () => store.hasActiveDocuments,
  (active) => {
    if (active && !document.hidden) {
      store.startPolling();
    } else {
      store.stopPolling();
    }
  },
  { immediate: true },
);

function handleVisibilityChange(): void {
  if (document.hidden) {
    store.stopPolling();
  } else if (store.hasActiveDocuments) {
    store.startPolling();
  }
}

onMounted(async () => {
  document.addEventListener("visibilitychange", handleVisibilityChange);
  await store.initialize();
});

onBeforeUnmount(() => {
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  store.stopPolling();
});

async function applyFilters(): Promise<void> {
  await store.applyFilters({
    title: filterTitle.value,
    subject_id: filterSubject.value,
    chapter_id: filterChapter.value,
    status: filterStatus.value,
  });
}

async function resetFilters(): Promise<void> {
  filterTitle.value = "";
  filterSubject.value = "";
  filterChapter.value = "";
  filterStatus.value = "";
  await store.applyFilters({
    title: "",
    subject_id: "",
    chapter_id: "",
    status: "",
  });
}

function changeFilterSubject(): void {
  filterChapter.value = "";
}

async function upload(input: DocumentUploadInput): Promise<LibraryDocument | null> {
  return store.uploadDocument(input);
}

async function uploaded(document: LibraryDocument): Promise<void> {
  uploadOpen.value = false;
  filterTitle.value = "";
  filterSubject.value = document.subject_id;
  filterChapter.value = "";
  filterStatus.value = "";
  await store.applyFilters({
    title: "",
    subject_id: document.subject_id,
    chapter_id: "",
    status: "",
  });
}

async function reprocess(document: LibraryDocument): Promise<void> {
  await store.reprocessDocument(document.id);
}

async function disable(document: LibraryDocument): Promise<void> {
  await store.updateDocument(document.id, { is_active: false });
}

async function retrieve(
  request: RetrievalRequest,
): Promise<RetrievalResponse | null> {
  return store.retrieve(request);
}

function statusLabel(status: DocumentStatus): string {
  return {
    pending: "等待处理",
    processing: "处理中",
    ready: "已完成",
    failed: "处理失败",
    disabled: "已停用",
  }[status];
}
</script>

<template>
  <section class="knowledge-base-workspace" aria-labelledby="knowledge-base-title">
    <div class="workspace-title-row">
      <div>
        <h1 id="knowledge-base-title">课程知识库</h1>
        <p class="workspace-lead">
          管理课程资料，在后台完成解析与向量化，并用检索测试台核验证据召回。
        </p>
      </div>
    </div>

    <p v-if="store.error" class="form-notice" role="alert">{{ store.error }}</p>

    <div class="kb-layout">
    <section class="kb-card kb-documents" aria-labelledby="kb-documents-title">
      <div class="workspace-section-heading">
        <div>
          <p class="section-label">资料索引</p>
          <h2 id="kb-documents-title">课程资料</h2>
        </div>
        <span class="kb-count">共 {{ store.documentsTotal }} 份</span>
      </div>

      <form class="kb-filter-bar" @submit.prevent="applyFilters">
        <label class="knowledge-field" for="kb-filter-title">
          <span>按标题搜索</span>
          <input
            id="kb-filter-title"
            v-model="filterTitle"
            name="title"
            type="search"
            placeholder="输入资料标题"
          />
        </label>
        <label class="knowledge-field" for="kb-filter-subject">
          <span>课程</span>
          <select
            id="kb-filter-subject"
            v-model="filterSubject"
            name="subject_id"
            @change="changeFilterSubject"
          >
            <option value="">全部课程</option>
            <option
              v-for="subject in store.tree.subjects"
              :key="subject.id"
              :value="subject.id"
            >
              {{ subject.name }}
            </option>
          </select>
        </label>
        <label class="knowledge-field" for="kb-filter-chapter">
          <span>章节</span>
          <select
            id="kb-filter-chapter"
            v-model="filterChapter"
            name="chapter_id"
            :disabled="!filterSubject"
          >
            <option value="">全部章节</option>
            <option
              v-for="chapter in filterChapters"
              :key="chapter.id"
              :value="chapter.id"
            >
              {{ chapter.name }}
            </option>
          </select>
        </label>
        <label class="knowledge-field" for="kb-filter-status">
          <span>状态</span>
          <select id="kb-filter-status" v-model="filterStatus" name="status">
            <option value="">全部状态</option>
            <option value="pending">等待处理</option>
            <option value="processing">处理中</option>
            <option value="ready">已完成</option>
            <option value="failed">处理失败</option>
            <option value="disabled">已停用</option>
          </select>
        </label>
        <div class="kb-filter-actions">
          <button class="primary-action" type="submit" :disabled="store.loading">
            筛选资料
          </button>
          <button
            class="secondary-action"
            type="button"
            :disabled="store.loading"
            @click="resetFilters"
          >
            清空筛选
          </button>
        </div>
      </form>

      <DocumentTable
        :documents="store.documents"
        :tree="store.tree"
        :total="store.documentsTotal"
        :page="store.page"
        :page-size="store.pageSize"
        :loading="store.loading"
        :mutating="store.mutating"
        @page-change="store.setPage"
        @chunks="(document) => store.openDocument(document.id)"
        @reprocess="reprocess"
        @disable="disable"
      />
    </section>

    <aside class="kb-card kb-upload-panel" aria-labelledby="kb-upload-title">
      <span class="kb-upload-panel__icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 16V5" /><path d="m8 8.5 4-4 4 4" /><path d="M4.5 15.5v3A1.5 1.5 0 0 0 6 20h12a1.5 1.5 0 0 0 1.5-1.5v-3" />
        </svg>
      </span>
      <h2 id="kb-upload-title">上传新资料</h2>
      <p class="helper-copy">
        支持 PDF、Word、Markdown、TXT 等格式。上传后自动解析、切分片段并生成向量索引。
      </p>
      <button class="primary-action kb-upload-panel__btn" type="button" @click="uploadOpen = true">
        上传资料
      </button>
      <ol class="kb-upload-steps">
        <li><span>1</span>上传并选择所属课程与章节</li>
        <li><span>2</span>后台解析内容并完成向量化</li>
        <li><span>3</span>完成后即可在出题中检索引用</li>
      </ol>
      <p class="kb-upload-panel__note">已停用或处理失败的资料不会参与出题检索。</p>
    </aside>
    </div>

    <RetrievalWorkbench
      :tree="store.tree"
      :retrieve-api="retrieve"
      :external-error="store.retrievalError"
    />

    <DocumentUploadDialog
      :open="uploadOpen"
      :tree="store.tree"
      :upload-api="upload"
      :server-error="store.error"
      @close="uploadOpen = false"
      @uploaded="uploaded"
    />

    <div
      v-if="store.selectedDocument"
      class="dialog-backdrop"
      @click.self="store.closeDocument()"
    >
      <aside
        class="kb-detail-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="document-chunks-title"
      >
        <header class="workspace-section-heading">
          <div>
            <p class="section-label">资料片段</p>
            <h2 id="document-chunks-title">{{ store.selectedDocument.title }}</h2>
          </div>
          <button class="quiet-button" type="button" @click="store.closeDocument()">
            关闭
          </button>
        </header>

        <div class="kb-document-facts">
          <span class="tag">{{ statusLabel(store.selectedDocument.status) }}</span>
          <span>共 {{ store.selectedDocument.chunk_count }} 段</span>
          <span
            v-if="store.selectedDocument.quarantined_count > 0"
            class="tag red"
          >
            隔离 {{ store.selectedDocument.quarantined_count }} 段
          </span>
          <span v-if="store.latestJob">
            最近任务：{{ store.latestJob.status }}，第 {{ store.latestJob.attempts }} 次尝试
          </span>
        </div>

        <p
          v-if="store.selectedDocument.processing_error"
          class="form-notice"
          role="status"
        >
          {{ store.selectedDocument.processing_error }}
        </p>
        <p v-if="store.detailError" class="form-notice" role="alert">
          {{ store.detailError }}
        </p>
        <p v-if="store.detailLoading" class="loading-line" aria-live="polite">
          正在加载资料片段…
        </p>

        <div v-else class="chunk-list">
          <article
            v-for="chunk in store.chunks"
            :key="chunk.id"
            class="chunk-item"
            :class="{ 'chunk-item--quarantined': chunk.is_quarantined }"
          >
            <header>
              <strong>片段 {{ chunk.sequence }}</strong>
              <span>
                {{
                  chunk.page_start
                    ? `第 ${chunk.page_start} 页`
                    : "文档内容"
                }}
              </span>
              <span v-if="chunk.is_quarantined" class="tag red">已隔离</span>
            </header>
            <p>{{ chunk.content }}</p>
            <small v-if="chunk.quarantine_reason" class="quarantine-reason">
              {{ chunk.quarantine_reason }}
            </small>
          </article>
          <p v-if="!store.chunksLoading && store.chunks.length === 0" class="empty-copy">
            当前资料还没有可查看的片段。
          </p>
        </div>

        <footer v-if="store.chunksTotal > store.chunksPageSize" class="pagination">
          <span>第 {{ store.chunksPage }} / {{ detailTotalPages }} 页</span>
          <div class="inline-actions">
            <button
              class="secondary-action"
              type="button"
              :disabled="store.chunksPage <= 1 || store.chunksLoading"
              @click="store.loadChunks(store.chunksPage - 1)"
            >
              上一页
            </button>
            <button
              class="secondary-action"
              type="button"
              :disabled="
                store.chunksPage >= detailTotalPages || store.chunksLoading
              "
              @click="store.loadChunks(store.chunksPage + 1)"
            >
              下一页
            </button>
          </div>
        </footer>
      </aside>
    </div>
  </section>
</template>
