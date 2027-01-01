<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";

import { listExercises, type ExerciseHistory } from "@/api/exercises";
import {
  listMyFeedbacks,
  markAllFeedbacksRead,
  type MyFeedbackPage,
} from "@/api/feedback";
import { ApiError } from "@/api/http";
import {
  getLearningReport,
  type LearningReport,
  type LearningTrendPoint,
} from "@/api/mastery";
import {
  getRecommendations,
  type RecommendationItem,
  type RecommendationPath,
} from "@/api/recommendations";
import { todayReviews } from "@/api/wrongReview";
import { useAuthStore } from "@/stores/auth";
import { useOptionalPetStore } from "@/stores/pagePet";
import { useTodayPlanStore } from "@/stores/todayPlan";
import { useUserSettingsStore } from "@/stores/userSettings";
import type { TodayPlanAction } from "@/api/todayPlan";
import {
  beijingDateKey,
  beijingGreeting,
  beijingMinutes,
  formatBeijingTodayText,
} from "@/utils/beijingTime";
import { bloomLabel, exerciseSourceLabel } from "@/utils/displayLabels";
import { masteryToneClass } from "@/utils/masteryTone";

const auth = useAuthStore();
const userSettings = useUserSettingsStore();
const todayPlan = useTodayPlanStore();
const pet = useOptionalPetStore();
const router = useRouter();
const PATH_LABELS: Record<RecommendationPath, string> = {
  prerequisite: "补前驱",
  current: "攻当前",
  consolidate: "巩固",
};
const TREND_MAX_PX = 68;
const TREND_MIN_PX = 6;
const WEEKDAY_LABELS = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];

const greetingName = computed(() => {
  if (userSettings.displayName) return userSettings.displayName;
  const login = auth.user?.login ?? "";
  if (!login) return "同学";
  return login.includes("@") ? login.split("@")[0] || "同学" : login;
});

const clockNow = ref(Date.now());
let clockTimer: number | undefined;
const loadedDateKey = ref(beijingDateKey(new Date(clockNow.value)));

const nowDate = computed(() => new Date(clockNow.value));
const greeting = computed(() => beijingGreeting(nowDate.value));
const todayText = computed(() => formatBeijingTodayText(nowDate.value));

const reminderDue = computed(() => {
  const preferences = userSettings.preferences;
  if (!userSettings.loaded) return false;
  if (!preferences.daily_reminder_enabled || !preferences.daily_reminder_time) {
    return false;
  }
  const [hour, minute] = preferences.daily_reminder_time.split(":").map(Number);
  if (!Number.isFinite(hour) || !Number.isFinite(minute)) return false;
  return beijingMinutes(nowDate.value) >= hour * 60 + minute;
});

const feedback = ref<MyFeedbackPage | null>(null);
const feedbackError = ref("");
const markingAll = ref(false);

const todayReviewCount = ref<number | null>(null);
const recentExercises = ref<ExerciseHistory["items"]>([]);
const recommendationItems = ref<RecommendationItem[]>([]);
const weeklyReport = ref<LearningReport | null>(null);
const learningLoading = ref(true);
const initialLoadDone = ref(false);
const reviewsFailed = ref(false);
const recentFailed = ref(false);
const recommendationFailed = ref(false);
const reportFailed = ref(false);
let learningSequence = 0;

const statusLabels: Record<string, string> = {
  ongoing: "作答中",
  submitted: "已提交",
  abandoned: "已放弃",
  preparing: "准备中",
};

const ongoingExercise = computed(
  () => recentExercises.value.find((item) => item.status === "ongoing") ?? null,
);

const hasReviewDue = computed(() => (todayReviewCount.value ?? 0) > 0);

const reviewDueNotice = computed(
  () =>
    userSettings.loaded &&
    userSettings.preferences.review_due_notice_enabled &&
    hasReviewDue.value,
);

const feedbackNoticeVisible = computed(
  () =>
    Boolean(feedback.value && feedback.value.unread_count > 0) &&
    userSettings.preferences.feedback_notice_enabled,
);

const activeNotice = computed<"feedback" | "reminder" | "review" | null>(() => {
  if (feedbackNoticeVisible.value) return "feedback";
  if (reminderDue.value) return "reminder";
  if (reviewDueNotice.value) return "review";
  return null;
});

interface NextStep {
  key: "ongoing" | "review" | "recommend" | "generate";
  to: string;
  action: string;
  reason: string;
}

const ACTION_KEYS: Record<TodayPlanAction, NextStep["key"]> = {
  continue_exercise: "ongoing",
  review_wrong: "review",
  recommendation: "recommend",
  generate: "generate",
};

// 今日主导行动优先来自后端 /me/today-plan（与桌宠挂牌、助手学习计划同口径），
// 接口不可用时退回本地按既有数据推导。
const localNextStep = computed<NextStep>(() => {
  const ongoing = ongoingExercise.value;
  if (!recentFailed.value && ongoing) {
    const remaining = Math.max(0, ongoing.item_count - ongoing.answered_count);
    return {
      key: "ongoing",
      to: `/exercises/${ongoing.id}`,
      action: "继续作答",
      reason: `继续完成「${ongoing.subject.name} · ${exerciseSourceLabel(ongoing.source)}」，还剩 ${remaining} 题`,
    };
  }
  if (!recentFailed.value && !reviewsFailed.value && hasReviewDue.value) {
    return {
      key: "review",
      to: "/wrong?tab=today",
      action: "开始错题复习",
      reason: `今天有 ${todayReviewCount.value ?? 0} 道错题到期待复习，先巩固错题`,
    };
  }
  if (
    !recentFailed.value &&
    !recommendationFailed.value &&
    recommendationItems.value.length > 0
  ) {
    return {
      key: "recommend",
      to: "/recommendations",
      action: "生成薄弱点练习",
      reason: `先补强薄弱考点「${recommendationItems.value[0]!.kp_name}」`,
    };
  }
  return {
    key: "generate",
    to: "/generate",
    action: "开始自主练习",
    reason: "按你的学情生成一组新练习",
  };
});

const nextStep = computed<NextStep>(() => {
  const plan = todayPlan.plan;
  if (plan) {
    return {
      key: ACTION_KEYS[plan.primary.action],
      to: plan.primary.path,
      action: plan.primary.label,
      reason: plan.primary.reason,
    };
  }
  return localNextStep.value;
});

const ONBOARDING_DISMISS_KEY = "workbook.onboarding.dismissed";

function readOnboardingDismissed(): boolean {
  try {
    return window.localStorage.getItem(ONBOARDING_DISMISS_KEY) === "1";
  } catch {
    return false;
  }
}

const onboardingDismissed = ref(readOnboardingDismissed());
const onboarding = computed(() => todayPlan.plan?.onboarding ?? null);
const showOnboarding = computed(() =>
  Boolean(onboarding.value && !onboardingDismissed.value),
);

function dismissOnboarding(): void {
  onboardingDismissed.value = true;
  try {
    window.localStorage.setItem(ONBOARDING_DISMISS_KEY, "1");
  } catch {
    // 本地存储不可用时仅在当前页面关闭
  }
}

const ctaDisabled = computed(
  () => learningLoading.value && !initialLoadDone.value,
);

const taskFailed = computed(
  () => reviewsFailed.value || reportFailed.value || recentFailed.value,
);

const reportSummary = computed(() => weeklyReport.value?.summary ?? null);
const dailyGoal = computed(() => userSettings.preferences.daily_goal);
const todayAnswered = computed(() => reportSummary.value?.today_answered ?? null);
const streakDays = computed(() =>
  userSettings.loaded && reportSummary.value
    ? reportSummary.value.streak_days
    : null,
);

const goalPercent = computed(() => {
  const done = todayAnswered.value;
  if (done === null || dailyGoal.value <= 0) return 0;
  return Math.max(0, Math.min(100, Math.round((done / dailyGoal.value) * 100)));
});

const goalReached = computed(
  () =>
    userSettings.loaded &&
    todayAnswered.value !== null &&
    todayAnswered.value >= dailyGoal.value,
);

const trendPoints = computed<LearningTrendPoint[]>(
  () => weeklyReport.value?.trend.points ?? [],
);

const trendMaxAnswered = computed(() => {
  const points = trendPoints.value;
  if (points.length === 0) return 0;
  return points.reduce((max, point) => Math.max(max, point.answered), 0);
});

const trendIsEmpty = computed(
  () => weeklyReport.value !== null && trendMaxAnswered.value === 0,
);

function trendBarPx(point: LearningTrendPoint): number {
  const max = trendMaxAnswered.value;
  if (max <= 0 || point.answered <= 0) return 0;
  return Math.max(
    TREND_MIN_PX,
    Math.round((point.answered / max) * TREND_MAX_PX),
  );
}

const trendAriaLabel = computed(() => {
  const points = trendPoints.value;
  if (points.length === 0) return "近 7 天每日作答数";
  const parts = points.map(
    (point) => `${point.date.slice(5)} ${point.answered} 题`,
  );
  return `近 7 天每日作答数：${parts.join("，")}`;
});

function trendPointTitle(point: LearningTrendPoint): string {
  const rate =
    point.correct_rate === null
      ? ""
      : `，正确率 ${Math.round(point.correct_rate * 100)}%`;
  return `${point.date} 作答 ${point.answered} 题${rate}`;
}

function weekdayLabel(date: string, isToday: boolean): string {
  if (isToday) return "今天";
  const [year, month, day] = date.split("-").map(Number);
  if (!year || !month || !day) return date.slice(5);
  const value = new Date(year, month - 1, day);
  if (Number.isNaN(value.getTime())) return date.slice(5);
  return WEEKDAY_LABELS[value.getDay()] ?? date.slice(5);
}

const weeklyCorrectRate = computed(() => {
  const summary = reportSummary.value;
  if (!summary) return null;
  return summary.window_correct_rate;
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
  void todayPlan.load(true);
  const [reviews, exercises, recommendations, reportResult] =
    await Promise.allSettled([
      todayReviews(),
      listExercises("", 1, 50),
      getRecommendations(),
      getLearningReport(7),
    ]);
  if (sequence !== learningSequence) return;
  reviewsFailed.value = reviews.status === "rejected";
  recentFailed.value = exercises.status === "rejected";
  recommendationFailed.value = recommendations.status === "rejected";
  reportFailed.value = reportResult.status === "rejected";
  if (reviews.status === "fulfilled") {
    todayReviewCount.value = reviews.value.items.length;
  } else {
    todayReviewCount.value = null;
  }
  if (exercises.status === "fulfilled") {
    recentExercises.value = exercises.value.items;
  }
  if (recommendations.status === "fulfilled") {
    recommendationItems.value = recommendations.value.items.slice(0, 3);
  }
  weeklyReport.value =
    reportResult.status === "fulfilled" ? reportResult.value : null;
  // 把真实今日数据同步给桌宠挂牌（优先后端今日计划口径；未成功获取的字段传 null）。
  const plan = todayPlan.plan;
  pet?.setTodayStats({
    answered: plan
      ? plan.today_answered
      : reportResult.status === "fulfilled"
        ? reportResult.value.summary.today_answered
        : null,
    reviewDue: plan ? plan.due_review_count : todayReviewCount.value,
  });
  initialLoadDone.value = true;
  loadedDateKey.value = beijingDateKey(new Date());
  learningLoading.value = false;
}

function startToday(): void {
  if (ctaDisabled.value) return;
  void router.push(nextStep.value.to);
}

function refreshIfDateChanged(nowMs: number): void {
  const nextKey = beijingDateKey(new Date(nowMs));
  if (nextKey === loadedDateKey.value) return;
  loadedDateKey.value = nextKey;
  void loadLearningData();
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
    const now = Date.now();
    clockNow.value = now;
    refreshIfDateChanged(now);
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
        </h1>
        <p class="home-hero__date">{{ todayText }}</p>
      </div>
    </header>

    <section
      v-if="activeNotice === 'feedback' && feedback"
      class="home-notice home-feedback-notice"
      role="status"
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

    <section
      v-else-if="activeNotice === 'reminder'"
      class="home-notice home-reminder"
      role="status"
    >
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="12" cy="12" r="8.2" />
        <path d="M12 7.5V12l3 1.8" />
      </svg>
      <template v-if="reviewDueNotice">
        <p>
          已到练习时间（{{ userSettings.preferences.daily_reminder_time }}），今日还有 {{ todayReviewCount ?? 0 }} 道错题待复习
        </p>
        <RouterLink class="home-reminder__link" to="/wrong?tab=today">去复习错题 →</RouterLink>
      </template>
      <template v-else>
        <p>
          已到练习时间（{{ userSettings.preferences.daily_reminder_time }}），开始今天的练习吧
        </p>
        <RouterLink class="home-reminder__link" to="/generate">去开始练习 →</RouterLink>
      </template>
    </section>

    <section
      v-else-if="activeNotice === 'review' && nextStep.key !== 'review'"
      class="home-notice home-review-notice"
      role="status"
    >
      <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
        <path d="M5 12a7.2 7.2 0 1 1 2.1 5.1" />
        <path d="M5 20v-4.2h4.2" />
      </svg>
      <p>今日有 {{ todayReviewCount ?? 0 }} 道错题到期待复习</p>
      <RouterLink class="home-review-notice__link" to="/wrong?tab=today">去错题复习 →</RouterLink>
    </section>

    <article class="home-task-card" aria-labelledby="home-task-title">
      <div class="home-task-card__main">
        <h2 id="home-task-title">今日任务</h2>
        <p class="home-task-card__reason">{{ nextStep.reason }}</p>
        <button
          class="primary-action home-task-card__cta"
          type="button"
          :disabled="ctaDisabled"
          @click="startToday"
        >
          {{ ctaDisabled ? "正在准备今日任务…" : nextStep.action }}
        </button>
      </div>
      <dl class="home-task-card__stats">
        <div class="home-task-stat home-task-stat--review">
          <dt>待复习</dt>
          <dd>
            <template v-if="reviewsFailed">—</template>
            <template v-else-if="todayReviewCount === null">…</template>
            <template v-else><strong>{{ todayReviewCount }}</strong><small> 题</small></template>
          </dd>
        </div>
        <div class="home-task-stat home-task-stat--goal">
          <dt>今日已练</dt>
          <dd>
            <template v-if="reportFailed">—</template>
            <template v-else-if="reportSummary">
              <strong>{{ reportSummary.today_answered }}</strong> / {{ dailyGoal }} 题
            </template>
            <template v-else>…</template>
          </dd>
          <div
            class="home-task-goal-bar"
            role="progressbar"
            aria-label="今日练习目标进度"
            :aria-valuenow="todayAnswered ?? 0"
            aria-valuemin="0"
            :aria-valuemax="dailyGoal"
          >
            <i :style="{ width: `${goalPercent}%` }"></i>
          </div>
          <span v-if="goalReached" class="home-task-goal-badge">今日目标已达成</span>
        </div>
        <div class="home-task-stat home-task-stat--streak">
          <dt>连续打卡</dt>
          <dd>
            <template v-if="reportFailed || !userSettings.loaded">—</template>
            <template v-else-if="streakDays !== null">
              <strong>{{ streakDays }}</strong> 天
            </template>
            <template v-else>…</template>
          </dd>
        </div>
      </dl>
      <p v-if="taskFailed" class="home-task-card__error">
        学习数据加载失败
        <button class="text-button" type="button" @click="loadLearningData">重试</button>
      </p>
    </article>

    <section
      v-if="showOnboarding && onboarding"
      class="home-card home-onboarding"
      aria-labelledby="home-onboarding-title"
    >
      <header class="home-onboarding__head">
        <div>
          <h2 id="home-onboarding-title">新手三步</h2>
          <p class="home-onboarding__hint">
            {{
              onboarding.completed
                ? "三步已完成，之后按自己的节奏继续练习。"
                : "按顺序完成三步，快速熟悉个性化练习册。"
            }}
          </p>
        </div>
        <button
          class="text-button home-onboarding__dismiss"
          type="button"
          @click="dismissOnboarding"
        >
          关闭引导
        </button>
      </header>
      <ol class="home-onboarding__steps">
        <li
          v-for="(step, index) in onboarding.steps"
          :key="step.key"
          class="home-onboarding__step"
          :class="{ 'is-done': step.done }"
        >
          <span class="home-onboarding__mark" aria-hidden="true">
            {{ step.done ? "✓" : index + 1 }}
          </span>
          <RouterLink class="home-onboarding__link" :to="step.path">
            {{ step.title }}
          </RouterLink>
          <span class="home-onboarding__state">
            {{ step.done ? "已完成" : "去完成" }}
          </span>
        </li>
      </ol>
    </section>

    <section class="home-card home-week-card" aria-labelledby="home-week-title">
      <header class="home-week__head">
        <div class="home-week__heading">
          <span class="home-week__icon" aria-hidden="true">
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.7"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M4 19.5h16" />
              <path d="M7.5 16V9.5" />
              <path d="M12 16V5.5" />
              <path d="M16.5 16v-3.5" />
            </svg>
          </span>
          <div>
            <h2 id="home-week-title">近 7 天学习</h2>
          </div>
        </div>
        <RouterLink class="home-card__more" to="/mastery">查看学情报告 ›</RouterLink>
      </header>
      <p v-if="reportFailed" class="form-notice" role="alert">
        近 7 天数据加载失败，请重试
        <button class="text-button" type="button" @click="loadLearningData">重试</button>
      </p>
      <p v-else-if="learningLoading && !weeklyReport" class="helper-copy home-week-card__loading">
        正在加载近 7 天数据…
      </p>
      <template v-else-if="weeklyReport && reportSummary">
        <div
          class="home-week-card__metrics home-week-metrics"
          role="group"
          aria-label="近 7 天学习概览"
        >
          <span class="home-week-metric"><span class="home-week-metric__label">近 7 天作答</span> <span class="home-week-metric__value"><strong>{{ reportSummary.window_answered }}</strong><small> 题</small></span></span>
          <span class="home-week-metric"><span class="home-week-metric__label">正确率</span> <span class="home-week-metric__value"><strong>{{ weeklyCorrectRate === null ? "—" : percent(weeklyCorrectRate) }}</strong></span></span>
          <span class="home-week-metric"><span class="home-week-metric__label">练习天数</span> <span class="home-week-metric__value"><strong>{{ reportSummary.practice_days }}</strong><small> / 7 天</small></span></span>
        </div>
        <div v-if="trendIsEmpty" class="home-week-empty">
          <p class="helper-copy home-week-card__empty">近 7 天还没有作答记录</p>
          <RouterLink class="quiet-link" to="/generate">去智能出题 ›</RouterLink>
        </div>
        <div v-else class="home-week-chart">
          <div
            class="home-week-trend"
            role="img"
            :aria-label="trendAriaLabel"
          >
            <div
              v-for="point in trendPoints"
              :key="point.date"
              class="home-week-trend__col"
              :class="{ 'home-week-trend__col--today': point.date === weeklyReport.scope.window_end }"
              :title="trendPointTitle(point)"
              aria-hidden="true"
            >
              <span class="home-week-trend__value" aria-hidden="true">{{ point.answered > 0 ? point.answered : "" }}</span>
              <div class="home-week-trend__track">
                <i
                  class="home-week-trend__bar"
                  :class="{ 'home-week-trend__bar--today': point.date === weeklyReport.scope.window_end }"
                  :style="{ height: `${trendBarPx(point)}px` }"
                ></i>
              </div>
              <span class="home-week-trend__tick">{{ weekdayLabel(point.date, point.date === weeklyReport.scope.window_end) }}</span>
            </div>
          </div>
        </div>
        <ul class="visually-hidden">
          <li v-for="point in trendPoints" :key="point.date">
            {{ point.date }} 作答 {{ point.answered }} 题
          </li>
        </ul>
      </template>
    </section>

    <div class="home-board">
      <div class="home-board__main">
        <section class="home-card home-weak" aria-labelledby="home-weak-title">
          <header class="home-card__head">
            <div>
              <h2 id="home-weak-title">薄弱点推荐</h2>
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
                <span
                  class="home-weak__meter"
                  :class="masteryToneClass(item.mastery)"
                  aria-hidden="true"
                >
                  <i :style="{ width: `${Math.round(item.mastery * 100)}%` }"></i>
                </span>
              </span>
              <span
                class="home-weak__pct"
                :class="masteryToneClass(item.mastery)"
              >{{ percent(item.mastery) }}</span>
              <span class="tag indigo">{{ PATH_LABELS[item.recommended_path] }}</span>
            </li>
          </ul>
        </section>
      </div>

      <aside class="home-board__side">
        <section class="home-card home-recent" aria-labelledby="home-recent-title">
          <header class="home-card__head">
            <div>
              <h2 id="home-recent-title">最近练习</h2>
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
            <RouterLink class="quiet-link" to="/generate">去智能出题 ›</RouterLink>
          </div>
          <ul v-else class="home-recent__list">
            <li v-for="item in recentExercises.slice(0, 3)" :key="item.id">
              <RouterLink class="home-recent__item" :to="`/exercises/${item.id}`">
                <span
                  class="home-recent__dot"
                  :class="`home-recent__dot--${item.status}`"
                  aria-hidden="true"
                ></span>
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

  </section>
</template>
