<script setup lang="ts">
import { computed, onMounted, ref } from "vue";

import { listExercises, type ExerciseHistory } from "@/api/exercises";
import {
  listMyFeedbacks,
  markAllFeedbacksRead,
  type MyFeedbackPage,
} from "@/api/feedback";
import { ApiError } from "@/api/http";
import { getMasteryOverview, type MasteryOverview } from "@/api/mastery";
import { getRecommendations, type RecommendationItem } from "@/api/recommendations";
import { todayReviews } from "@/api/wrongReview";
import { useAuthStore } from "@/stores/auth";

const auth = useAuthStore();

const greetingName = computed(() => {
  const login = auth.user?.login ?? "";
  if (!login) return "同学";
  return login.includes("@") ? login.split("@")[0] || "同学" : login;
});

const greeting = computed(() => {
  const hour = new Date().getHours();
  if (hour < 11) return "上午好";
  if (hour < 14) return "下午好";
  if (hour < 18) return "傍晚好";
  return "晚上好";
});

const todayText = new Intl.DateTimeFormat("zh-CN", {
  month: "long",
  day: "numeric",
  weekday: "long",
}).format(new Date());

const feedback = ref<MyFeedbackPage | null>(null);
const feedbackError = ref("");
const markingAll = ref(false);

const todayReviewCount = ref<number | null>(null);
const recentExercises = ref<ExerciseHistory["items"]>([]);
const mastery = ref<MasteryOverview | null>(null);
const recommendation = ref<RecommendationItem | null>(null);

const sourceLabels: Record<string, string> = {
  generation: "智能生成",
  variant: "错题变式",
  wrong_review: "错题复习",
  preset_paper: "预置练习册",
  recommendation: "薄弱点专项",
};

const statusLabels: Record<string, string> = {
  ongoing: "作答中",
  submitted: "已提交",
  abandoned: "已放弃",
  preparing: "准备中",
};

const allPoints = computed(() =>
  (mastery.value?.subjects ?? []).flatMap((subject) => subject.knowledge_points),
);

const answeredPoints = computed(() =>
  allPoints.value.filter((point) => point.answered_count > 0),
);

const masteryAverage = computed<number | null>(() => {
  const points = answeredPoints.value;
  if (points.length === 0) return null;
  return Math.round(
    (points.reduce((sum, point) => sum + point.overall, 0) / points.length) * 100,
  );
});

const masteredCount = computed(
  () => answeredPoints.value.filter((point) => point.overall >= 0.6).length,
);

const weakPoints = computed(() =>
  [...answeredPoints.value]
    .sort((a, b) => a.overall - b.overall)
    .slice(0, 3),
);

async function loadFeedback(): Promise<void> {
  feedbackError.value = "";
  try {
    feedback.value = await listMyFeedbacks({ unreadOnly: true, page: 1, size: 3 });
  } catch {
    feedback.value = null;
  }
}

async function markAll(): Promise<void> {
  if (markingAll.value) return;
  markingAll.value = true;
  feedbackError.value = "";
  try {
    await markAllFeedbacksRead();
    feedback.value = null;
  } catch (reason) {
    feedbackError.value =
      reason instanceof ApiError && reason.message
        ? reason.message
        : "标记失败，请稍后重试";
  } finally {
    markingAll.value = false;
  }
}

async function loadLearningData(): Promise<void> {
  const [reviews, exercises, masteryResult, recommendations] =
    await Promise.allSettled([
      todayReviews(),
      listExercises("", 1, 4),
      getMasteryOverview(),
      getRecommendations(),
    ]);
  if (reviews.status === "fulfilled") {
    todayReviewCount.value = reviews.value.items.length;
  }
  if (exercises.status === "fulfilled") {
    recentExercises.value = exercises.value.items;
  }
  if (masteryResult.status === "fulfilled") {
    mastery.value = masteryResult.value;
  }
  if (recommendations.status === "fulfilled") {
    recommendation.value = recommendations.value.items[0] ?? null;
  }
}

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function exercisePercent(correct: number | null, total: number): number {
  if (correct === null || total === 0) return 0;
  return Math.round((correct / total) * 100);
}

function exerciseTime(item: ExerciseHistory["items"][number]): string {
  const raw = item.submitted_at ?? item.started_at;
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

onMounted(() => {
  void loadFeedback();
  void loadLearningData();
});
</script>

<template>
  <section class="workspace-view student-home" aria-labelledby="student-home-title">
    <header class="home-hero home-hero--board">
      <div class="home-hero__copy">
        <h1 id="student-home-title">
          <span class="visually-hidden">欢迎回来，</span>{{ greeting }}，{{ greetingName }}
          <span class="home-hero__wave" aria-hidden="true">👋</span>
        </h1>
        <p class="home-hero__date">{{ todayText }}</p>
        <p class="workspace-lead">每一次练习，都让学习路径更清晰。</p>
      </div>
      <div class="home-hero__actions">
        <RouterLink class="primary-link home-hero__cta" to="/generate">
          <svg aria-hidden="true" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5l1.7 4.3 4.3 1.7-4.3 1.7L12 15.5l-1.7-4.3L6 9.5l4.3-1.7z" /></svg>
          开始生成练习
        </RouterLink>
      </div>
    </header>

    <section
      v-if="feedback && feedback.unread_count > 0"
      class="home-feedback-notice"
      aria-labelledby="home-feedback-title"
    >
      <div class="home-feedback-notice__head">
        <div>
          <h2 id="home-feedback-title">题目反馈处理结果</h2>
          <span class="tag indigo">{{ feedback.unread_count }} 条未读</span>
        </div>
        <div class="home-feedback-notice__actions">
          <RouterLink class="quiet-link" to="/feedback">查看全部</RouterLink>
          <button
            class="text-button"
            type="button"
            :disabled="markingAll"
            @click="markAll"
          >
            {{ markingAll ? "正在标记…" : "全部标为已读" }}
          </button>
        </div>
      </div>
      <p v-if="feedbackError" class="form-notice" role="alert">
        {{ feedbackError }}
      </p>
      <ul class="home-feedback-notice__list">
        <li v-for="item in feedback.items" :key="item.id">
          <span class="tag">{{ item.feedback_type_label }}</span>
          <strong>{{ item.resolution_label ?? item.status_label }}</strong>
          <span class="home-feedback-notice__stem">
            {{ item.question_stem_preview }}
          </span>
          <span v-if="item.resolution_note" class="home-feedback-notice__note">
            {{ item.resolution_note }}
          </span>
        </li>
      </ul>
    </section>

    <div class="home-board">
      <div class="home-board__main">
        <section class="home-card home-plan" aria-labelledby="home-plan-title">
          <header class="home-card__head">
            <div>
              <h2 id="home-plan-title">今日学习计划</h2>
              <p>按当前学情安排的轻量学习任务</p>
            </div>
            <RouterLink class="home-card__more" to="/mastery">学情报告 ›</RouterLink>
          </header>
          <div class="home-plan__grid">
            <article class="home-plan-card home-plan-card--review">
              <span class="home-plan-card__icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12a7.2 7.2 0 1 1 2.1 5.1" /><path d="M5 20v-4.2h4.2" /><path d="m9.8 9.8 4.4 4.4" /><path d="m14.2 9.8-4.4 4.4" /></svg>
              </span>
              <p class="home-plan-card__kicker">今日待复习</p>
              <strong class="home-plan-card__value">
                {{ todayReviewCount === null ? "—" : todayReviewCount }}<small> 题</small>
              </strong>
              <p class="home-plan-card__desc">
                {{
                  todayReviewCount === 0
                    ? "今天的错题复习已完成，保持节奏。"
                    : "按遗忘曲线到期，及时巩固更牢。"
                }}
              </p>
              <RouterLink class="home-plan-card__link" to="/wrong">
                {{ todayReviewCount === 0 ? "逛逛错题本" : "开始错题复习" }} ›
              </RouterLink>
            </article>

            <article class="home-plan-card home-plan-card--weak">
              <span class="home-plan-card__icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17z" /><path d="M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z" /></svg>
              </span>
              <p class="home-plan-card__kicker">优先补强</p>
              <strong class="home-plan-card__title">
                {{ recommendation?.kp_name ?? "暂无薄弱考点" }}
              </strong>
              <p class="home-plan-card__desc">
                {{
                  recommendation
                    ? `${recommendation.subject_name} · ${recommendation.chapter_name} · 掌握度 ${percent(recommendation.mastery)}`
                    : "完成一次练习后，这里会出现你的薄弱点建议。"
                }}
              </p>
              <RouterLink class="home-plan-card__link" to="/recommendations">
                查看薄弱点推荐 ›
              </RouterLink>
            </article>

            <article class="home-plan-card home-plan-card--preset">
              <span class="home-plan-card__icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 5.2A2.2 2.2 0 0 1 7.2 3H19v18H7.2A2.2 2.2 0 0 1 5 18.8z" /><path d="M5 18.8A2.2 2.2 0 0 1 7.2 16.6H19" /><path d="M9 7.2h6" /></svg>
              </span>
              <p class="home-plan-card__kicker">随开随练</p>
              <strong class="home-plan-card__title">预置练习册</strong>
              <p class="home-plan-card__desc">章节专项、期末模拟，打开即可开始作答。</p>
              <RouterLink class="home-plan-card__link" to="/preset-papers">
                挑选一套练习 ›
              </RouterLink>
            </article>
          </div>
        </section>

        <section class="home-card home-recent" aria-labelledby="home-recent-title">
          <header class="home-card__head">
            <div>
              <h2 id="home-recent-title">最近练习</h2>
              <p>继续未完成的练习，或回看最近的学习结果</p>
            </div>
            <RouterLink class="home-card__more" to="/history">全部记录 ›</RouterLink>
          </header>
          <div v-if="recentExercises.length === 0" class="home-recent__empty">
            <p>还没有练习记录，从一次智能出题开始吧。</p>
            <RouterLink class="primary-link" to="/generate">开始生成练习</RouterLink>
          </div>
          <ul v-else class="home-recent__list">
            <li v-for="item in recentExercises" :key="item.id">
              <RouterLink class="home-recent__item" :to="`/exercises/${item.id}`">
                <span class="home-recent__dot" aria-hidden="true"></span>
                <span class="home-recent__body">
                  <strong>{{ item.subject.name }} · {{ sourceLabels[item.source] ?? item.source }}</strong>
                  <small>
                    {{ item.item_count }} 题 · {{ item.answered_count }} 题已答 · {{ exerciseTime(item) }}
                  </small>
                </span>
                <span class="home-recent__status" :class="`home-recent__status--${item.status}`">
                  {{ statusLabels[item.status] ?? item.status }}
                </span>
                <span
                  v-if="item.correct_count !== null && item.status === 'submitted'"
                  class="home-recent__score"
                >
                  {{ exercisePercent(item.correct_count, item.item_count) }}%
                </span>
                <span class="home-recent__arrow" aria-hidden="true">›</span>
              </RouterLink>
            </li>
          </ul>
        </section>
      </div>

      <aside class="home-board__side">
        <section class="home-card home-mastery" aria-labelledby="home-mastery-title">
          <header class="home-card__head">
            <div>
              <h2 id="home-mastery-title">学情概览</h2>
              <p>已作答考点的整体掌握情况</p>
            </div>
            <RouterLink class="home-card__more" to="/mastery">详情 ›</RouterLink>
          </header>
          <div class="home-mastery__overview">
            <div
              class="home-mastery__ring"
              :style="{ '--progress': masteryAverage ?? 0 }"
              role="img"
              :aria-label="`平均掌握度 ${masteryAverage ?? 0}%`"
            >
              <span>
                <strong>{{ masteryAverage === null ? "—" : `${masteryAverage}%` }}</strong>
                <small>平均掌握度</small>
              </span>
            </div>
            <dl class="home-mastery__stats">
              <div>
                <dt>已掌握</dt>
                <dd>{{ masteredCount }}<small> 个考点</small></dd>
              </div>
              <div>
                <dt>已学习</dt>
                <dd>{{ answeredPoints.length }}<small> / {{ allPoints.length || "—" }}</small></dd>
              </div>
            </dl>
          </div>
          <div v-if="weakPoints.length > 0" class="home-mastery__weak">
            <p class="home-mastery__weak-title">需要关注</p>
            <ul>
              <li v-for="point in weakPoints" :key="point.id">
                <span class="home-mastery__kp">{{ point.name }}</span>
                <span class="home-mastery__bar" aria-hidden="true">
                  <i :style="{ width: `${Math.round(point.overall * 100)}%` }"></i>
                </span>
                <strong>{{ percent(point.overall) }}</strong>
              </li>
            </ul>
          </div>
          <p v-else class="helper-copy home-mastery__empty">
            完成练习后，这里会展示你的掌握度与待加强考点。
          </p>
        </section>

        <section class="home-assistant" aria-labelledby="home-assistant-title">
          <div class="home-assistant__icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 5.5h15v10.5H9.5l-5 4z" /><path d="M8.5 10.5h.01" /><path d="M12 10.5h.01" /><path d="M15.5 10.5h.01" /></svg>
          </div>
          <div class="home-assistant__copy">
            <h2 id="home-assistant-title">AI 学习助手</h2>
            <p>题目讲解、知识点梳理、学习计划，随时问它。</p>
          </div>
          <RouterLink class="home-assistant__link" to="/assistant">进入 AI 助手 ›</RouterLink>
        </section>

        <section class="home-card home-quick" aria-labelledby="home-quick-title">
          <header class="home-card__head">
            <div>
              <h2 id="home-quick-title">快捷入口</h2>
            </div>
          </header>
          <div class="home-quick__grid">
            <RouterLink to="/workbook/new">
              <span aria-hidden="true">▤</span>
              <strong>设置组卷条件</strong>
              <small>自动组卷 · 按章节与难度组卷</small>
            </RouterLink>
            <RouterLink to="/wrong">
              <span aria-hidden="true">↻</span>
              <strong>错题复习</strong>
              <small>按计划巩固错题</small>
            </RouterLink>
            <RouterLink to="/workbooks">
              <span aria-hidden="true">⇩</span>
              <strong>导出记录</strong>
              <small>下载已生成的练习册</small>
            </RouterLink>
            <RouterLink to="/settings/model">
              <span aria-hidden="true">⚙</span>
              <strong>模型设置</strong>
              <small>查看与配置生成模型</small>
            </RouterLink>
          </div>
        </section>
      </aside>
    </div>
  </section>
</template>