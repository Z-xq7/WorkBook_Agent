<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

import { listExercises, type ExerciseHistory } from "@/api/exercises";
import {
  listMyFeedbacks,
  markAllFeedbacksRead,
  type MyFeedbackPage,
} from "@/api/feedback";
import { ApiError } from "@/api/http";
import { getMasteryOverview, type MasteryOverview } from "@/api/mastery";
import { getRecommendations, type RecommendationItem, type RecommendationPath } from "@/api/recommendations";
import { todayReviews, type ReviewItem } from "@/api/wrongReview";
import { useAuthStore } from "@/stores/auth";
import { useUserSettingsStore } from "@/stores/userSettings";
import { bloomLabel, exerciseSourceLabel } from "@/utils/displayLabels";

const auth = useAuthStore();
const userSettings = useUserSettingsStore();
const PATH_LABELS: Record<RecommendationPath, string> = {
  prerequisite: "补前驱",
  current: "攻当前",
  consolidate: "巩固",
};

const greetingName = computed(() => {
  if (userSettings.displayName) return userSettings.displayName;
  const login = auth.user?.login ?? "";
  if (!login) return "同学";
  return login.includes("@") ? login.split("@")[0] || "同学" : login;
});

const clockNow = ref(Date.now());
let clockTimer: number | undefined;

function beijingMinutesNow(nowMs: number): number {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Shanghai",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(new Date(nowMs));
  const pick = (type: Intl.DateTimeFormatPartTypes): number =>
    Number(parts.find((part) => part.type === type)?.value ?? "0");
  return pick("hour") * 60 + pick("minute");
}

const reminderDue = computed(() => {
  const preferences = userSettings.preferences;
  if (!preferences.daily_reminder_enabled || !preferences.daily_reminder_time) {
    return false;
  }
  const [hour, minute] = preferences.daily_reminder_time.split(":").map(Number);
  if (!Number.isFinite(hour) || !Number.isFinite(minute)) return false;
  return beijingMinutesNow(clockNow.value) >= hour * 60 + minute;
});

const reviewDueNotice = computed(
  () =>
    userSettings.loaded &&
    userSettings.preferences.review_due_notice_enabled &&
    (todayReviewCount.value ?? 0) > 0,
);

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
const todayReviewItems = ref<ReviewItem[]>([]);
const recentExercises = ref<ExerciseHistory["items"]>([]);
const mastery = ref<MasteryOverview | null>(null);
const recommendationItems = ref<RecommendationItem[]>([]);
const learningLoading = ref(true);
const reviewsFailed = ref(false);
const recentFailed = ref(false);
const masteryFailed = ref(false);
const recommendationFailed = ref(false);
let learningSequence = 0;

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

interface ChapterRow {
  key: string;
  label: string;
  code: string;
  sort: number;
  overall: number;
}

const chapterRows = computed<ChapterRow[]>(() => {
  const rows = new Map<string, { key: string; name: string; subjectName: string; code: string; sort: number; sum: number; count: number }>();
  for (const subject of mastery.value?.subjects ?? []) {
    for (const point of subject.knowledge_points) {
      const key = point.chapter_id ? `${subject.id}:${point.chapter_id}` : `${subject.id}:point:${point.id}`;
      const row = rows.get(key) ?? {
        key,
        name: point.chapter_name ?? point.name,
        subjectName: subject.name,
        code: point.chapter_code ?? point.code,
        sort: point.chapter_sort_order ?? 0,
        sum: 0,
        count: 0,
      };
      row.sum += point.overall;
      row.count += 1;
      rows.set(key, row);
    }
  }
  const uniqueNames = new Map<string, number>();
  for (const row of rows.values()) {
    uniqueNames.set(row.name, (uniqueNames.get(row.name) ?? 0) + 1);
  }
  return [...rows.values()]
    .map((row) => ({
      key: row.key,
      label: (uniqueNames.get(row.name) ?? 0) > 1 ? `${row.name} · ${row.subjectName}` : row.name,
      code: row.code,
      sort: row.sort,
      overall: row.count ? row.sum / row.count : 0,
    }))
    .sort((a, b) => a.sort - b.sort || a.code.localeCompare(b.code))
    .slice(0, 5);
});

const ongoingExercise = computed(
  () => recentExercises.value.find((item) => item.status === "ongoing") ?? null,
);

const planPercent = computed(() => {
  const item = ongoingExercise.value;
  if (!item || item.item_count <= 0) return 0;
  return Math.max(0, Math.min(100, Math.round((item.answered_count / item.item_count) * 100)));
});

const weekPracticeCount = computed(() => {
  const now = new Date();
  const mondayOffset = (now.getDay() + 6) % 7;
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() - mondayOffset).getTime();
  return recentExercises.value
    .filter((item) => item.submitted_at && new Date(item.submitted_at).getTime() >= start)
    .reduce((sum, item) => sum + item.item_count, 0);
});

const averageAccuracy = computed<number | null>(() => {
  const submitted = recentExercises.value.filter(
    (item) => item.status === "submitted" && item.correct_count !== null && item.item_count > 0,
  );
  const total = submitted.reduce((sum, item) => sum + item.item_count, 0);
  if (total === 0) return null;
  const correct = submitted.reduce((sum, item) => sum + (item.correct_count ?? 0), 0);
  return Math.round((correct / total) * 100);
});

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
  const sequence = ++learningSequence;
  learningLoading.value = true;
  const [reviews, exercises, masteryResult, recommendations] =
    await Promise.allSettled([
      todayReviews(),
      listExercises("", 1, 50),
      getMasteryOverview(),
      getRecommendations(),
    ]);
  if (sequence !== learningSequence) return;
  reviewsFailed.value = reviews.status === "rejected";
  recentFailed.value = exercises.status === "rejected";
  masteryFailed.value = masteryResult.status === "rejected";
  recommendationFailed.value = recommendations.status === "rejected";
  if (reviews.status === "fulfilled") {
    todayReviewCount.value = reviews.value.items.length;
    todayReviewItems.value = reviews.value.items;
  } else {
    todayReviewCount.value = null;
    todayReviewItems.value = [];
  }
  if (exercises.status === "fulfilled") {
    recentExercises.value = exercises.value.items;
  }
  if (masteryResult.status === "fulfilled") {
    mastery.value = masteryResult.value;
  }
  if (recommendations.status === "fulfilled") {
    recommendationItems.value = recommendations.value.items.slice(0, 3);
  }
  learningLoading.value = false;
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
  clockTimer = window.setInterval(() => {
    clockNow.value = Date.now();
  }, 30_000);
  void loadFeedback();
  void loadLearningData();
});

onBeforeUnmount(() => {
  if (clockTimer !== undefined) {
    window.clearInterval(clockTimer);
  }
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
        <RouterLink class="secondary-action home-hero__secondary" to="/preset-papers">
          挑选一套练习
        </RouterLink>
        <RouterLink class="primary-link home-hero__cta" to="/generate">
          <svg aria-hidden="true" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5l1.7 4.3 4.3 1.7-4.3 1.7L12 15.5l-1.7-4.3L6 9.5l4.3-1.7z" /></svg>
          开始生成练习
        </RouterLink>
      </div>
    </header>

    <section
      v-if="reviewDueNotice"
      class="home-review-notice"
      role="status"
    >
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
        <path d="M5 12a7.2 7.2 0 1 1 2.1 5.1" />
        <path d="M5 20v-4.2h4.2" />
      </svg>
      <p>
        今日有 {{ todayReviewCount ?? 0 }} 道错题到期待复习，先巩固错题再继续练习吧。
      </p>
      <RouterLink class="home-review-notice__link" to="/wrong">去错题复习 →</RouterLink>
    </section>

    <section
      v-if="reminderDue"
      class="home-reminder"
      role="status"
    >
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="8.2" />
        <path d="M12 7.5V12l3 1.8" />
      </svg>
      <template v-if="reviewDueNotice">
        <p>
          已到每日练习提醒时间（{{ userSettings.preferences.daily_reminder_time }}），今日还有 {{ todayReviewCount ?? 0 }} 道错题待复习，先复习错题吧。
        </p>
        <RouterLink class="home-reminder__link" to="/wrong">去复习错题 →</RouterLink>
      </template>
      <template v-else>
        <p>
          已到每日练习提醒时间（{{ userSettings.preferences.daily_reminder_time }}），今天也来练几道题吧。
        </p>
        <RouterLink class="home-reminder__link" to="/generate">去智能出题 →</RouterLink>
      </template>
    </section>

    <section
      v-if="feedback && feedback.unread_count > 0 && userSettings.preferences.feedback_notice_enabled"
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

    <section class="home-top" aria-label="学习概览">
      <article class="home-plan-panel" aria-labelledby="home-plan-title">
        <p class="home-plan-panel__kicker">今日练习计划</p>
        <p class="home-plan-panel__goal">
          每日目标 {{ userSettings.preferences.daily_goal }} 题
        </p>
        <template v-if="recentFailed">
          <h2 id="home-plan-title">练习计划暂不可用</h2>
          <p class="home-plan-panel__desc">
            最近练习加载失败，请稍后重试。
            <button class="text-button" type="button" @click="loadLearningData">重试</button>
          </p>
        </template>
        <template v-else-if="learningLoading && recentExercises.length === 0">
          <h2 id="home-plan-title">正在加载练习计划…</h2>
        </template>
        <template v-else-if="ongoingExercise">
          <h2 id="home-plan-title">
            {{ ongoingExercise.subject.name }} · {{ exerciseSourceLabel(ongoingExercise.source) }}
          </h2>
          <p class="home-plan-panel__meta">
            已完成 {{ ongoingExercise.answered_count }} 题 / 共 {{ ongoingExercise.item_count }} 题
          </p>
          <div
            class="home-plan-panel__bar"
            role="progressbar"
            aria-label="练习完成进度"
            :aria-valuenow="ongoingExercise.answered_count"
            aria-valuemin="0"
            :aria-valuemax="ongoingExercise.item_count"
          >
            <i :style="{ width: `${planPercent}%` }"></i>
          </div>
          <RouterLink class="home-plan-panel__cta" :to="`/exercises/${ongoingExercise.id}`">
            继续作答 →
          </RouterLink>
        </template>
        <template v-else>
          <h2 id="home-plan-title">从一次智能练习开始</h2>
          <p class="home-plan-panel__meta">
            按你的学情生成个性化练习，也可以挑选预置练习册随开随练。
          </p>
          <div class="home-plan-panel__actions">
            <RouterLink class="home-plan-panel__cta" to="/generate">去智能出题 →</RouterLink>
            <RouterLink class="home-plan-panel__ghost" to="/preset-papers">预置练习册</RouterLink>
          </div>
        </template>
      </article>

      <article class="home-kpi-card" aria-label="本周已练">
        <p class="home-kpi-card__kicker">本周已练</p>
        <strong class="home-kpi-card__value">
          {{ learningLoading && recentExercises.length === 0 && !recentFailed ? "…" : weekPracticeCount }}<small> 题</small>
        </strong>
        <p class="home-kpi-card__desc">按本周已提交练习的题量统计</p>
        <div class="home-kpi-card__spark" aria-hidden="true">
          <i v-for="height in [35, 52, 46, 68, 58, 82, 94]" :key="height" :style="{ height: `${height}%` }"></i>
        </div>
      </article>

      <article class="home-kpi-card home-kpi-card--accuracy" aria-label="平均正确率">
        <p class="home-kpi-card__kicker">平均正确率</p>
        <strong class="home-kpi-card__value">
          {{ averageAccuracy === null ? "—" : `${averageAccuracy}%` }}
        </strong>
        <p class="home-kpi-card__desc">按最近已提交练习的正确题占比计算</p>
        <div class="home-kpi-card__spark" aria-hidden="true">
          <i v-for="height in [44, 38, 58, 50, 72, 66, 88]" :key="height" :style="{ height: `${height}%` }"></i>
        </div>
      </article>
    </section>

    <div class="home-board">
      <div class="home-board__main">
        <section class="home-card home-mastery" aria-labelledby="home-mastery-title">
          <header class="home-card__head">
            <div>
              <h2 id="home-mastery-title">掌握度概览</h2>
              <p>
                按章节汇总
                <template v-if="masteryAverage !== null">· 平均掌握度 {{ masteryAverage }}% · 已掌握 {{ masteredCount }} 个考点</template>
              </p>
            </div>
            <RouterLink class="home-card__more" to="/mastery">详情 ›</RouterLink>
          </header>
          <p
            v-if="masteryFailed"
            class="form-notice home-mastery__error"
            role="alert"
          >
            学情概览加载失败，请稍后重试。
            <button class="text-button" type="button" @click="loadLearningData">
              重试
            </button>
          </p>
          <p
            v-else-if="learningLoading && mastery === null"
            class="helper-copy home-mastery__empty"
          >
            正在加载学情概览…
          </p>
          <div v-else-if="chapterRows.length > 0" class="home-mastery-rows">
            <div v-for="row in chapterRows" :key="row.key" class="home-mastery-row">
              <div class="home-mastery-row__head">
                <span :title="row.label">{{ row.label }}</span>
                <strong>{{ percent(row.overall) }}</strong>
              </div>
              <div class="home-mastery-row__bar" aria-hidden="true">
                <i :style="{ width: `${Math.round(row.overall * 100)}%` }"></i>
              </div>
            </div>
          </div>
          <p v-else class="helper-copy home-mastery__empty">
            完成练习后，这里会展示各章节的掌握度。
          </p>
        </section>

        <section class="home-card home-today" aria-labelledby="home-today-title">
          <header class="home-card__head">
            <div>
              <h2 id="home-today-title">今日复习</h2>
              <p>
                按遗忘曲线到期安排
                <template v-if="todayReviewCount !== null">· 待复习 {{ todayReviewCount }} 题</template>
              </p>
            </div>
            <RouterLink class="home-card__more" to="/wrong">错题本 ›</RouterLink>
          </header>
          <p v-if="reviewsFailed" class="form-notice" role="alert">
            今日复习数量加载失败，请重试。
            <button class="text-button" type="button" @click="loadLearningData">重试</button>
          </p>
          <p
            v-else-if="learningLoading && todayReviewItems.length === 0"
            class="helper-copy home-mastery__empty"
          >
            正在加载今日复习…
          </p>
          <div v-else-if="todayReviewItems.length === 0" class="home-today__empty">
            <p>今天的错题复习已完成，保持节奏。</p>
            <RouterLink class="quiet-link" to="/wrong">逛逛错题本 ›</RouterLink>
          </div>
          <template v-else>
            <ul class="home-today__list">
              <li v-for="item in todayReviewItems.slice(0, 4)" :key="item.plan_id">
                <span class="home-today__dot" aria-hidden="true"></span>
                <span class="home-today__body">
                  <strong>{{ item.stem }}</strong>
                  <small>{{ item.knowledge_point_codes.join("、") || item.type }} · 第 {{ item.round }} 轮复习</small>
                </span>
                <span class="tag amber">待复习</span>
              </li>
            </ul>
            <RouterLink class="home-today__cta" to="/wrong">
              {{ todayReviewCount && todayReviewCount > 0 ? `开始今日复习（${todayReviewCount} 题）→` : "开始错题复习 →" }}
            </RouterLink>
          </template>
        </section>
      </div>

      <aside class="home-board__side">
        <section class="home-card home-weak" aria-labelledby="home-weak-title">
          <header class="home-card__head">
            <div>
              <h2 id="home-weak-title">薄弱点推荐</h2>
              <p>优先补强的 3 个考点</p>
            </div>
            <RouterLink class="home-card__more" to="/recommendations">查看薄弱点推荐 ›</RouterLink>
          </header>
          <p v-if="recommendationFailed" class="form-notice" role="alert">
            薄弱点推荐加载失败，请重试。
            <button class="text-button" type="button" @click="loadLearningData">重试</button>
          </p>
          <p
            v-else-if="learningLoading && recommendationItems.length === 0"
            class="helper-copy home-mastery__empty"
          >
            正在加载薄弱点推荐…
          </p>
          <p v-else-if="recommendationItems.length === 0" class="helper-copy home-mastery__empty">
            暂无薄弱考点，完成练习后会给出推荐。
          </p>
          <ul v-else class="home-weak__list">
            <li v-for="(item, index) in recommendationItems" :key="item.kp_id">
              <span class="home-weak__rank">{{ String(index + 1).padStart(2, "0") }}</span>
              <span class="home-weak__body">
                <strong>{{ item.kp_name }}</strong>
                <small>{{ item.subject_name }} · {{ item.chapter_name }} · {{ bloomLabel(item.bloom_level) }}层</small>
              </span>
              <span class="home-weak__pct">{{ percent(item.mastery) }}</span>
              <span class="tag indigo">{{ PATH_LABELS[item.recommended_path] }}</span>
            </li>
          </ul>
        </section>

        <section class="home-card home-recent" aria-labelledby="home-recent-title">
          <header class="home-card__head">
            <div>
              <h2 id="home-recent-title">最近练习</h2>
              <p>继续未完成的练习，或回看最近的学习结果</p>
            </div>
            <RouterLink class="home-card__more" to="/history">全部记录 ›</RouterLink>
          </header>
          <p v-if="recentFailed" class="form-notice home-recent__error" role="alert">
            最近练习加载失败，请稍后重试。
            <button class="text-button" type="button" @click="loadLearningData">
              重试
            </button>
          </p>
          <div
            v-else-if="learningLoading && recentExercises.length === 0"
            class="home-recent__empty"
          >
            <p>正在加载最近练习…</p>
          </div>
          <div v-else-if="recentExercises.length === 0" class="home-recent__empty">
            <p>还没有练习记录，从一次智能出题开始吧。</p>
            <RouterLink class="primary-link" to="/generate">开始生成练习</RouterLink>
          </div>
          <ul v-else class="home-recent__list">
            <li v-for="item in recentExercises.slice(0, 4)" :key="item.id">
              <RouterLink class="home-recent__item" :to="`/exercises/${item.id}`">
                <span class="home-recent__dot" aria-hidden="true"></span>
                <span class="home-recent__body">
                  <strong>{{ item.subject.name }} · {{ exerciseSourceLabel(item.source) }}</strong>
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
      </aside>
    </div>

    <div class="home-bottom">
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
            <span aria-hidden="true">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 7h15M4.5 12h15M4.5 17h15" /><circle cx="8" cy="7" r="1.6" fill="currentColor" stroke="none" /><circle cx="15" cy="12" r="1.6" fill="currentColor" stroke="none" /><circle cx="10" cy="17" r="1.6" fill="currentColor" stroke="none" /></svg>
            </span>
            <strong>设置组卷条件</strong>
            <small>自动组卷 · 按章节与难度组卷</small>
          </RouterLink>
          <RouterLink to="/wrong">
            <span aria-hidden="true">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12a7.2 7.2 0 1 1 2.1 5.1" /><path d="M5 20v-4.2h4.2" /></svg>
            </span>
            <strong>错题复习</strong>
            <small>按计划巩固错题</small>
          </RouterLink>
          <RouterLink to="/workbooks">
            <span aria-hidden="true">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11" /><path d="m7.5 10.5 4.5 4.5 4.5-4.5" /><path d="M5 19.5h14" /></svg>
            </span>
            <strong>导出记录</strong>
            <small>下载已生成的练习册</small>
          </RouterLink>
          <RouterLink to="/settings/model">
            <span aria-hidden="true">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3.2" /><path d="M12 3.5v2.2M12 18.3v2.2M3.5 12h2.2M18.3 12h2.2M6 6l1.5 1.5M16.5 16.5 18 18M18 6l-1.5 1.5M7.5 16.5 6 18" /></svg>
            </span>
            <strong>模型设置</strong>
            <small>查看与配置生成模型</small>
          </RouterLink>
        </div>
      </section>
    </div>
  </section>
</template>
