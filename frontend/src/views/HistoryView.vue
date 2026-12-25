<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { listExercises, type ExerciseHistory } from "@/api/exercises";
import { ApiError } from "@/api/http";
import { createWorkbookExport } from "@/api/workbookExports";

const router = useRouter();
const history = ref<ExerciseHistory | null>(null);
const status = ref("");
const exportingId = ref("");
const exportError = ref("");
const exportKeys = new Map<string, string>();
const page = ref(1);
const error = ref("");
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
  try { history.value = await listExercises(status.value, page.value); }
  catch (reason) { error.value = reason instanceof ApiError ? reason.message : "练习记录加载失败"; }
}
function changeStatus(): void { page.value = 1; void load(); }

function freshKey(): string {
  const uuid = globalThis.crypto?.randomUUID?.();
  if (uuid) return uuid.replaceAll("-", "");
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`.slice(0, 64);
}

async function exportItem(item: ExerciseHistory["items"][number]): Promise<void> {
  if (item.status !== "submitted" || exportingId.value) return;
  exportingId.value = item.id;
  exportError.value = "";
  let key = exportKeys.get(item.id);
  if (!key) {
    key = freshKey();
    exportKeys.set(item.id, key);
  }
  try {
    await createWorkbookExport("exercise", item.id, ["docx", "pdf"], key);
    exportKeys.delete(item.id);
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
  <section class="exercise-workspace">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">学习记录</p>
        <h1>练习记录</h1>
      </div>
      <label class="knowledge-field history-filter">
        <span>状态筛选</span>
        <select v-model="status" @change="changeStatus">
          <option value="">全部状态</option>
          <option value="ongoing">作答中</option>
          <option value="submitted">已提交</option>
          <option value="abandoned">已放弃</option>
        </select>
      </label>
    </div>
    <p v-if="error" class="form-notice" role="alert">{{ error }}</p>
    <p v-if="exportError" class="form-notice" role="alert">{{ exportError }}</p>
    <div v-if="history" class="history-list">
      <article
        v-for="item in history.items"
        :key="item.id"
        class="kb-card history-item"
      >
        <span
          class="history-item__icon"
          :class="`history-item__icon--${item.status}`"
          aria-hidden="true"
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
            <path d="M7 3.5h10a1.5 1.5 0 0 1 1.5 1.5v14a1.5 1.5 0 0 1-1.5 1.5H7A1.5 1.5 0 0 1 5.5 19V5A1.5 1.5 0 0 1 7 3.5Z" />
            <path d="M8.5 8.5h7M8.5 12h4.5M8.5 15.5l1.5-1.5 1.5 1.5 2.5-2.5" />
          </svg>
        </span>
        <div class="history-item__body">
          <div class="history-item__head">
            <p class="section-label">{{ item.subject.name }} · {{ sourceLabels[item.source] ?? item.source }}</p>
            <span class="history-status" :class="`history-status--${item.status}`">
              {{ statusLabels[item.status] ?? item.status }}
            </span>
          </div>
          <h2>{{ item.status === "submitted" ? `${item.correct_count ?? 0} / ${item.item_count} 正确` : `已答 ${item.answered_count} / ${item.item_count}` }}</h2>
          <small>开始于 {{ new Date(item.started_at).toLocaleString("zh-CN") }}</small>
        </div>
        <div v-if="item.status === 'submitted'" class="history-item__actions">
          <RouterLink class="secondary-action" :to="`/exercises/${item.id}/result`">查看结果</RouterLink>
          <button
            class="secondary-action"
            type="button"
            :disabled="Boolean(exportingId)"
            @click="exportItem(item)"
          >
            {{ exportingId === item.id ? "正在创建…" : "导出" }}
          </button>
        </div>
        <RouterLink v-else-if="item.status === 'ongoing'" class="primary-action" :to="`/exercises/${item.id}`">继续作答</RouterLink>
        <span v-else class="tag">不可继续</span>
      </article>
      <p v-if="history.items.length === 0" class="helper-copy">还没有练习记录。</p>
    </div>
    <div v-if="history && history.total > 20" class="pagination">
      <span>第 {{ page }} / {{ totalPages }} 页 · 共 {{ history.total }} 份</span>
      <div class="inline-actions"><button class="secondary-action" :disabled="page <= 1" @click="page--; load()">上一页</button><button class="secondary-action" :disabled="page >= totalPages" @click="page++; load()">下一页</button></div>
    </div>
  </section>
</template>
