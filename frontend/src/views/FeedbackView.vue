<script setup lang="ts">
import { onMounted, ref } from "vue";

import EmptyState from "@/components/EmptyState.vue";

import {
  listMyFeedbacks,
  markAllFeedbacksRead,
  markFeedbackRead,
  type FeedbackItem,
} from "@/api/feedback";
import { ApiError } from "@/api/http";

const items = ref<FeedbackItem[]>([]);
const total = ref(0);
const page = ref(1);
const size = 10;
const unreadCount = ref(0);
const loading = ref(false);
const error = ref("");
const actionError = ref("");
const notice = ref("");
const markingId = ref("");
const markingAll = ref(false);

const totalPages = (): number => Math.max(1, Math.ceil(total.value / size));

function message(reason: unknown, fallback: string): string {
  return reason instanceof ApiError ? reason.message : fallback;
}

function formatTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN");
}

function statusTone(status: FeedbackItem["status"]): string {
  if (status === "adopted") return "green";
  if (status === "rejected") return "red";
  return "amber";
}

async function load(targetPage = page.value): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    const result = await listMyFeedbacks({
      page: targetPage,
      size,
    });
    items.value = result.items;
    total.value = result.total;
    page.value = result.page;
    unreadCount.value = result.unread_count;
  } catch (reason) {
    error.value = message(reason, "反馈记录加载失败，请稍后重试");
  } finally {
    loading.value = false;
  }
}

async function readOne(item: FeedbackItem): Promise<void> {
  if (markingId.value || markingAll.value) return;
  markingId.value = item.id;
  actionError.value = "";
  notice.value = "";
  try {
    const result = await markFeedbackRead(item.id);
    item.read_at = result.read_at;
    item.unread = false;
    unreadCount.value = Math.max(0, unreadCount.value - 1);
    notice.value = "已标为已读";
  } catch (reason) {
    actionError.value = message(reason, "标记已读失败，请稍后重试");
  } finally {
    markingId.value = "";
  }
}

async function readAll(): Promise<void> {
  if (markingAll.value || unreadCount.value === 0) return;
  markingAll.value = true;
  actionError.value = "";
  notice.value = "";
  try {
    const result = await markAllFeedbacksRead();
    for (const item of items.value) {
      item.unread = false;
      if (!item.read_at) item.read_at = new Date().toISOString();
    }
    unreadCount.value = 0;
    notice.value = `已将 ${result.updated} 条处理结果标为已读`;
  } catch (reason) {
    actionError.value = message(reason, "全部标记已读失败，请稍后重试");
  } finally {
    markingAll.value = false;
  }
}

onMounted(() => {
  void load(1);
});
</script>

<template>
  <section class="feedback-page" aria-labelledby="feedback-title">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">题目反馈</p>
        <h1 id="feedback-title">我的反馈</h1>
      </div>
      <span v-if="unreadCount > 0" class="tag red">
        {{ unreadCount }} 条未读结果
      </span>
    </div>

    <div v-if="error" class="feedback-error">
      <p class="form-notice" role="alert">{{ error }}</p>
      <button
        class="secondary-action"
        type="button"
        :disabled="loading"
        @click="load(page)"
      >
        重试
      </button>
    </div>
    <p v-if="actionError" class="form-notice" role="alert">
      {{ actionError }}
    </p>
    <p v-if="notice" class="feedback-notice" role="status">{{ notice }}</p>

    <div class="feedback-toolbar">
      <button
        v-if="unreadCount > 0"
        class="secondary-action"
        type="button"
        :disabled="loading || markingAll || unreadCount === 0"
        @click="readAll"
      >
        {{ markingAll ? "正在标记…" : "全部标为已读" }}
      </button>
      <button
        class="feedback-refresh"
        type="button"
        aria-label="刷新"
        title="刷新"
        :disabled="loading"
        @click="load(page)"
      >
        <svg
          aria-hidden="true"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M19 8a7.5 7.5 0 1 0 .3 7" />
          <path d="M19 4v4h-4" />
        </svg>
      </button>
    </div>

    <p v-if="loading" class="loading-line">正在加载反馈记录…</p>
    <EmptyState
      v-else-if="items.length === 0 && !error"
      class="kb-card feedback-empty"
      title="还没有提交过题目反馈"
      description="在练习作答页或结果页的题目卡片中可提交反馈。"
    >
      <RouterLink class="secondary-action" to="/generate">去智能出题</RouterLink>
    </EmptyState>
    <template v-else>
      <ul class="feedback-list">
        <li
          v-for="item in items"
          :key="item.id"
          class="kb-card feedback-item"
          :class="{ 'feedback-item--unread': item.unread }"
        >
          <header class="feedback-item__head">
            <div class="feedback-item__tags">
              <span class="tag indigo">{{ item.feedback_type_label }}</span>
              <span class="tag" :class="statusTone(item.status)">
                {{ item.status_label }}
              </span>
              <span v-if="item.unread" class="tag red">新结果</span>
            </div>
            <button
              v-if="item.unread"
              class="secondary-action"
              type="button"
              :disabled="markingId === item.id || markingAll"
              @click="readOne(item)"
            >
              {{ markingId === item.id ? "正在标记…" : "标为已读" }}
            </button>
          </header>
          <h2>{{ item.question_stem_preview }}</h2>
          <p v-if="item.description" class="feedback-item__description">
            补充说明：{{ item.description }}
          </p>
          <p
            v-if="item.status !== 'pending'"
            class="feedback-item__resolution"
          >
            处理结果：{{ item.resolution_label ?? item.status_label }}
            <template v-if="item.resolution_note">
              · {{ item.resolution_note }}
            </template>
          </p>
          <small>
            提交于 {{ formatTime(item.created_at) }}
            <template v-if="item.resolved_at">
              · 处理于 {{ formatTime(item.resolved_at) }}
            </template>
          </small>
        </li>
      </ul>
      <footer v-if="total > size" class="pagination">
        <span>第 {{ page }} / {{ totalPages() }} 页 · 共 {{ total }} 条</span>
        <div class="inline-actions">
          <button
            class="secondary-action"
            type="button"
            :disabled="loading || page <= 1"
            @click="load(page - 1)"
          >
            上一页
          </button>
          <button
            class="secondary-action"
            type="button"
            :disabled="loading || page >= totalPages()"
            @click="load(page + 1)"
          >
            下一页
          </button>
        </div>
      </footer>
    </template>
  </section>
</template>
