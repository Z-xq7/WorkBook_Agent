<script setup lang="ts">
import { computed, onMounted, ref } from "vue";

import {
  listMyFeedbacks,
  markAllFeedbacksRead,
  type FeedbackItem,
} from "@/api/feedback";
import { ApiError } from "@/api/http";
import { useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
const greetingName = computed(() => {
  const login = auth.user?.login ?? "";
  if (!login) return "同学";
  return login.includes("@") ? login.split("@")[0] || "同学" : login;
});
const notifications = ref<FeedbackItem[]>([]);
const unreadCount = ref(0);
const markingAll = ref(false);
const noticeError = ref("");
const todayLabel = new Intl.DateTimeFormat("zh-CN", {
  month: "long",
  day: "numeric",
  weekday: "long",
}).format(new Date());

async function loadNotifications(): Promise<void> {
  try {
    const page = await listMyFeedbacks({
      unreadOnly: true,
      page: 1,
      size: 3,
    });
    notifications.value = page.items;
    unreadCount.value = page.unread_count;
  } catch {
    // 通知加载失败不阻塞首页其它入口。
    notifications.value = [];
    unreadCount.value = 0;
  }
}

async function markAllRead(): Promise<void> {
  if (markingAll.value) return;
  markingAll.value = true;
  noticeError.value = "";
  try {
    await markAllFeedbacksRead();
    notifications.value = [];
    unreadCount.value = 0;
  } catch (reason) {
    noticeError.value =
      reason instanceof ApiError ? reason.message : "标记已读失败，请稍后重试";
  } finally {
    markingAll.value = false;
  }
}

onMounted(() => {
  void loadNotifications();
});
</script>

<template>
  <section class="workspace-view student-home" aria-labelledby="home-title">
    <header class="home-hero">
      <div class="home-hero__copy">
        <p class="section-label">学生空间 · {{ todayLabel }}</p>
        <h1 id="home-title">{{ greetingName }}，欢迎回来</h1>
        <p class="workspace-lead">
          从课程考点出发，逐题生成、校验并即时查看属于你的练习。
        </p>
      </div>
      <div class="home-hero__badge" aria-hidden="true">
        <span>WorkBook</span>
        <strong>个性化练习</strong>
      </div>
    </header>

    <section
      v-if="unreadCount > 0"
      class="kb-card home-feedback-notice"
      aria-labelledby="home-feedback-title"
    >
      <header class="workspace-section-heading">
        <div>
          <p class="section-label">题目反馈</p>
          <h2 id="home-feedback-title">题目反馈处理结果</h2>
        </div>
        <span class="tag red">{{ unreadCount }} 条未读</span>
      </header>
      <ul class="home-feedback-notice__list">
        <li v-for="item in notifications" :key="item.id">
          <strong>{{ item.feedback_type_label }}</strong>
          <span>{{ item.resolution_label ?? item.status_label }}</span>
          <p>{{ item.question_stem_preview }}</p>
          <small v-if="item.resolution_note">{{ item.resolution_note }}</small>
        </li>
      </ul>
      <p v-if="noticeError" class="form-notice" role="alert">{{ noticeError }}</p>
      <div class="inline-actions">
        <RouterLink class="secondary-action" to="/feedback">
          查看我的反馈
        </RouterLink>
        <button
          class="secondary-action"
          type="button"
          :disabled="markingAll"
          @click="markAllRead"
        >
          {{ markingAll ? "正在标记…" : "全部标为已读" }}
        </button>
      </div>
    </section>

    <div class="student-entry-grid">
      <section class="status-card status-card--generate">
        <div class="status-card__top">
          <span class="entry-icon entry-icon--blue" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 3.5l1.7 4.3 4.3 1.7-4.3 1.7L12 15.5l-1.7-4.3L6 9.5l4.3-1.7z" />
              <path d="M18.5 15.2l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z" />
            </svg>
          </span>
          <span class="status-card__index">智能出题</span>
        </div>
        <h2>选择考点，开始生成个性化练习</h2>
        <p>选择考点、题型与题量，逐题校验并即时查看。</p>
        <RouterLink class="primary-link status-card__link" to="/generate">
          开始生成练习
        </RouterLink>
      </section>

      <section class="status-card status-card--assistant">
        <div class="status-card__top">
          <span class="entry-icon entry-icon--purple" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4.5 5.5h15v10.5H9.5l-5 4z" />
              <path d="M8.5 10.5h.01M12 10.5h.01M15.5 10.5h.01" />
            </svg>
          </span>
          <span class="status-card__index">AI 学习助手</span>
        </div>
        <h2>查学情、搜题、讲解，再经确认生成练习</h2>
        <p>查学情、搜题、讲解，生成练习前由你确认。</p>
        <RouterLink class="secondary-action status-card__link" to="/assistant">
          进入 AI 助手
        </RouterLink>
      </section>

      <section class="status-card status-card--review">
        <div class="status-card__top">
          <span class="entry-icon entry-icon--pink" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4 6.5h16v5.5H4z" />
              <path d="M4 14.5h7V19H4z" />
              <path d="M13 14.5h7V19h-7z" />
            </svg>
          </span>
          <span class="status-card__index">自动组卷</span>
        </div>
        <h2>从题库按策略选题，秒开练习</h2>
        <p>按掌握度、难度梯度或随机策略直接组卷，先预览再作答。</p>
        <RouterLink class="secondary-action status-card__link" to="/workbook/new">
          设置组卷条件
        </RouterLink>
      </section>

      <section class="status-card status-card--review">
        <div class="status-card__top">
          <span class="entry-icon entry-icon--blue" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M5 5.2A2.2 2.2 0 0 1 7.2 3H19v18H7.2A2.2 2.2 0 0 1 5 18.8z" />
              <path d="M5 18.8A2.2 2.2 0 0 1 7.2 16.6H19" />
              <path d="M9 7.2h6" />
            </svg>
          </span>
          <span class="status-card__index">预置练习册</span>
        </div>
        <h2>从成套预置卷开始，秒开练习</h2>
        <p>成套预置、秒开不调用模型；可按需追加我的薄弱题。</p>
        <RouterLink class="secondary-action status-card__link" to="/preset-papers">
          进入预置书架
        </RouterLink>
      </section>

      <section class="status-card status-card--review">
        <div class="status-card__top">
          <span class="entry-icon entry-icon--purple" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17z" />
              <path d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z" />
            </svg>
          </span>
          <span class="status-card__index">薄弱点推荐</span>
        </div>
        <h2>按学情找出最值得先练的 3 个考点</h2>
        <p>结合掌握度与近期正确率，给出补前驱、攻当前、巩固三条路径。</p>
        <RouterLink class="secondary-action status-card__link" to="/recommendations">
          查看薄弱点推荐
        </RouterLink>
      </section>

      <section class="status-card status-card--review">
        <div class="status-card__top">
          <span class="entry-icon entry-icon--pink" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M5 12a7.2 7.2 0 1 1 2.1 5.1" />
              <path d="M5 20v-4.2h4.2" />
              <path d="m9.8 9.8 4.4 4.4" />
              <path d="m14.2 9.8-4.4 4.4" />
            </svg>
          </span>
          <span class="status-card__index">错题复习</span>
        </div>
        <h2>按间隔节奏巩固尚未掌握的题目</h2>
        <p>查看错题本与到期复习，逐题核对解析与掌握度变化。</p>
        <RouterLink class="secondary-action status-card__link" to="/wrong">
          进入错题复习
        </RouterLink>
      </section>
    </div>

    <ol class="student-steps" aria-label="生成练习步骤">
      <li><span>1</span><strong>选择考点</strong><small>确定课程范围、题量与难度</small></li>
      <li><span>2</span><strong>逐题校验</strong><small>检查结构、去重、答案和评分</small></li>
      <li><span>3</span><strong>即时查看</strong><small>首题就绪即可先看题干与选项</small></li>
    </ol>
  </section>
</template>