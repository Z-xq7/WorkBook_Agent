<script setup lang="ts">
import { onMounted, ref } from "vue";

import {
  listMyFeedbacks,
  markAllFeedbacksRead,
  type FeedbackItem,
} from "@/api/feedback";
import { ApiError } from "@/api/http";
import { useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
const notifications = ref<FeedbackItem[]>([]);
const unreadCount = ref(0);
const markingAll = ref(false);
const noticeError = ref("");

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
  <section class="workspace-view" aria-labelledby="home-title">
    <p class="section-label">学生空间</p>
    <h1 id="home-title">{{ auth.user?.login }}，欢迎回来</h1>
    <p class="workspace-lead">
      从课程考点出发，逐题生成、校验并即时查看属于你的练习。
    </p>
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
      <section class="status-card">
        <span class="status-card__index">智能出题</span>
        <h2>选择考点，开始生成个性化练习</h2>
        <p>系统会先展示首题，再持续保存通过校验的其余题目。</p>
        <RouterLink class="primary-link status-card__link" to="/generate">
          开始生成练习
        </RouterLink>
      </section>
      <section class="status-card status-card--assistant">
        <span class="status-card__index">AI 学习助手</span>
        <h2>查学情、搜题、讲解，再经确认生成练习</h2>
        <p>只在课程学习范围内使用白名单工具；未作答题只给方向提示，写操作需确认后执行。</p>
        <RouterLink class="secondary-action status-card__link" to="/assistant">
          进入 AI 助手
        </RouterLink>
      </section>
      <section class="status-card status-card--review">
        <span class="status-card__index">自动组卷</span>
        <h2>从题库按策略选题，秒开练习</h2>
        <p>按掌握度、难度梯度或随机策略直接组卷，不调用模型，先预览再开始作答。</p>
        <RouterLink class="secondary-action status-card__link" to="/workbook/new">
          设置组卷条件
        </RouterLink>
      </section>
      <section class="status-card status-card--review">
        <span class="status-card__index">预置练习册</span>
        <h2>从成套预置卷开始，秒开练习</h2>
        <p>成套预置、秒开不调用模型；可按需追加我的薄弱题。</p>
        <RouterLink class="secondary-action status-card__link" to="/preset-papers">
          进入预置书架
        </RouterLink>
      </section>
      <section class="status-card status-card--review">
        <span class="status-card__index">薄弱点推荐</span>
        <h2>按学情找出最值得先练的 3 个考点</h2>
        <p>结合分层掌握度、近 14 天正确率与前序归因，给出补前驱、攻当前、巩固三条路径。</p>
        <RouterLink class="secondary-action status-card__link" to="/recommendations">
          查看薄弱点推荐
        </RouterLink>
      </section>
      <section class="status-card status-card--review">
        <span class="status-card__index">错题复习</span>
        <h2>按间隔节奏巩固尚未掌握的题目</h2>
        <p>查看错题本与到期复习，逐题核对解析、掌握度变化和下一轮日期。</p>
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
