<script setup lang="ts">
import { computed, onMounted, ref } from "vue";

import { ApiError } from "@/api/http";
import { listTree } from "@/api/knowledge";
import type { Subject } from "@/api/knowledge";
import { getQuestionStats } from "@/api/questionStats";
import type { QuestionStats, StatsTrendPoint } from "@/api/questionStats";

type TrendDays = 7 | 30;
type TrendSeriesKey =
  | "new_questions"
  | "review_passed"
  | "review_rejected"
  | "new_feedback"
  | "resolved_feedback";
type KnowledgePointSort = "catalog" | "count_asc" | "count_desc";

interface TrendSeries {
  key: TrendSeriesKey;
  label: string;
  tone: string;
}

interface TrendBar {
  key: string;
  x: number;
  y: number;
  width: number;
  height: number;
  tone: string;
  title: string;
}

interface TrendLabel {
  key: string;
  x: number;
  y: number;
  text: string;
}

interface TrendChart {
  bars: TrendBar[];
  labels: TrendLabel[];
  width: number;
}

const CHART_BASE_WIDTH = 320;
const CHART_WIDTH_PER_DAY = 18;
const CHART_TOP = 4;
const CHART_HEIGHT = 84;
const CHART_VIEW_HEIGHT = 104;
const REVIEW_SERIES: TrendSeries[] = [
  { key: "new_questions", label: "新增题目", tone: "trend-new" },
  { key: "review_passed", label: "审核通过", tone: "trend-pass" },
  { key: "review_rejected", label: "审核驳回", tone: "trend-reject" },
];
const FEEDBACK_SERIES: TrendSeries[] = [
  { key: "new_feedback", label: "新增反馈", tone: "trend-feedback" },
  { key: "resolved_feedback", label: "已处理反馈", tone: "trend-resolved" },
];

/** 7 天窗口保持紧凑宽度；更长窗口按天加宽，避免柱子与日期挤成一团。 */
function trendChartWidth(pointCount: number): number {
  if (pointCount <= 7) return CHART_BASE_WIDTH;
  return Math.max(CHART_BASE_WIDTH, 12 + pointCount * CHART_WIDTH_PER_DAY);
}

function buildTrendChart(
  points: StatsTrendPoint[],
  series: TrendSeries[],
): TrendChart {
  const width = trendChartWidth(points.length);
  if (points.length === 0) return { bars: [], labels: [], width };
  const maxValue = Math.max(
    1,
    ...points.flatMap((point) => series.map((item) => point[item.key])),
  );
  const group = (width - 12) / points.length;
  const innerWidth = group * 0.72;
  const gap = series.length > 1 ? innerWidth * 0.12 : 0;
  const barWidth = Math.max(
    1,
    (innerWidth - gap * (series.length - 1)) / series.length,
  );
  const labelEvery = points.length > 7 ? 10 : 1;
  const bars: TrendBar[] = [];
  const labels: TrendLabel[] = [];
  points.forEach((point, index) => {
    const groupX = 6 + index * group;
    series.forEach((item, seriesIndex) => {
      const value = point[item.key];
      const height = Math.round((value / maxValue) * CHART_HEIGHT);
      bars.push({
        key: `${item.key}-${point.date}`,
        x: groupX + seriesIndex * (barWidth + gap),
        y: CHART_TOP + CHART_HEIGHT - height,
        width: barWidth,
        height,
        tone: item.tone,
        title: `${point.date} ${item.label} ${value}`,
      });
    });
    if (index % labelEvery === 0 || index === points.length - 1) {
      labels.push({
        key: `label-${point.date}`,
        x: groupX + group / 2,
        y: CHART_TOP + CHART_HEIGHT + 12,
        text: point.date.slice(5),
      });
    }
  });
  return { bars, labels, width };
}

const subjects = ref<Subject[]>([]);
const subjectsLoading = ref(false);
const subjectsError = ref("");
const selectedSubjectId = ref("");
const stats = ref<QuestionStats | null>(null);
const loading = ref(false);
const error = ref("");
const days = ref<TrendDays>(7);
const kpQuery = ref("");
const onlyWithQuestions = ref(true);
const kpSort = ref<KnowledgePointSort>("catalog");
const kpPage = ref(1);
const KP_PAGE_SIZE = 12;
let statsSerial = 0;
let treeSerial = 0;

const statusTotal = computed(
  () =>
    stats.value?.status_distribution.reduce(
      (sum, item) => sum + item.count,
      0,
    ) ?? 0,
);
const maxKnowledgePointCount = computed(() =>
  Math.max(
    1,
    ...(stats.value?.knowledge_points.map((point) => point.count) ?? []),
  ),
);

const filteredKnowledgePoints = computed(() => {
  const keyword = kpQuery.value.trim().toLowerCase();
  const matched = (stats.value?.knowledge_points ?? []).filter(
    (point) =>
      (!onlyWithQuestions.value || point.count > 0) &&
      (!keyword ||
        point.name.toLowerCase().includes(keyword) ||
        point.code.toLowerCase().includes(keyword) ||
        point.chapter_name.toLowerCase().includes(keyword)),
  );
  if (kpSort.value === "catalog") return matched;
  const direction = kpSort.value === "count_asc" ? 1 : -1;
  return matched
    .map((point, index) => ({ point, index }))
    .sort(
      (left, right) =>
        (left.point.count - right.point.count) * direction ||
        left.index - right.index,
    )
    .map((entry) => entry.point);
});

const trendTotals = computed(() => {
  const points = stats.value?.trend.points ?? [];
  return {
    newQuestions: points.reduce((sum, point) => sum + point.new_questions, 0),
    reviewed: points.reduce(
      (sum, point) => sum + point.review_passed + point.review_rejected,
      0,
    ),
  };
});
const trendHasData = computed(() =>
  (stats.value?.trend.points ?? []).some(
    (point) =>
      point.new_questions +
        point.review_passed +
        point.review_rejected +
        point.new_feedback +
        point.resolved_feedback >
      0,
  ),
);
const reviewChart = computed(() =>
  buildTrendChart(stats.value?.trend.points ?? [], REVIEW_SERIES),
);
const feedbackChart = computed(() =>
  buildTrendChart(stats.value?.trend.points ?? [], FEEDBACK_SERIES),
);
const feedbackHasActivity = computed(() =>
  (stats.value?.trend.points ?? []).some(
    (point) => point.new_feedback + point.resolved_feedback > 0,
  ),
);
const activeGates = computed(() =>
  (stats.value?.generation_gates ?? []).filter((gate) => gate.count > 0),
);
const gateTotal = computed(() =>
  activeGates.value.reduce((sum, gate) => sum + gate.count, 0),
);

function gatePercent(count: number): number {
  if (gateTotal.value <= 0) return 0;
  return Math.round((count / gateTotal.value) * 100);
}
const kpPageCount = computed(() =>
  Math.max(1, Math.ceil(filteredKnowledgePoints.value.length / KP_PAGE_SIZE)),
);
const currentKpPage = computed(() => Math.min(kpPage.value, kpPageCount.value));
const pagedKnowledgePoints = computed(() => {
  const start = (currentKpPage.value - 1) * KP_PAGE_SIZE;
  return filteredKnowledgePoints.value.slice(start, start + KP_PAGE_SIZE);
});

const statusTagClass: Record<string, string> = {
  generating: "sky",
  auto_passed: "amber",
  active: "green",
  suspended: "red",
  discarded: "",
};

function defaultSubjectId(list: Subject[]): string {
  return (list.find((subject) => subject.is_active) ?? list[0])?.id ?? "";
}

function percent(count: number, total: number): number {
  if (total <= 0) return 0;
  return Math.round((count / total) * 100);
}

function knowledgePointWidth(count: number): string {
  return `${Math.round((count / maxKnowledgePointCount.value) * 100)}%`;
}

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}

async function loadStats(
  subjectId: string,
  windowDays: TrendDays,
): Promise<void> {
  const serial = ++statsSerial;
  loading.value = true;
  error.value = "";
  try {
    const next = await getQuestionStats(subjectId, windowDays);
    if (
      serial !== statsSerial ||
      subjectId !== selectedSubjectId.value ||
      windowDays !== days.value
    ) {
      return;
    }
    stats.value = next;
  } catch (reason) {
    if (
      serial !== statsSerial ||
      subjectId !== selectedSubjectId.value ||
      windowDays !== days.value
    ) {
      return;
    }
    stats.value = null;
    error.value =
      reason instanceof ApiError
        ? reason.message
        : "题库统计加载失败，请稍后重试";
  } finally {
    if (serial === statsSerial) loading.value = false;
  }
}

async function loadSubjects(): Promise<void> {
  const serial = ++treeSerial;
  statsSerial += 1;
  loading.value = false;
  subjectsLoading.value = true;
  subjectsError.value = "";
  try {
    const tree = await listTree(true);
    if (serial !== treeSerial) return;
    subjects.value = tree.subjects;
    const previous = selectedSubjectId.value;
    const next = tree.subjects.some((subject) => subject.id === previous)
      ? previous
      : defaultSubjectId(tree.subjects);
    selectedSubjectId.value = next;
    stats.value = null;
    error.value = "";
    if (next) {
      void loadStats(next, days.value);
    } else {
      loading.value = false;
    }
  } catch {
    if (serial !== treeSerial) return;
    subjects.value = [];
    subjectsError.value = "课程列表加载失败，请稍后重试";
    stats.value = null;
    error.value = "";
  } finally {
    if (serial === treeSerial) subjectsLoading.value = false;
  }
}

function changeSubject(): void {
  error.value = "";
  stats.value = null;
  kpQuery.value = "";
  onlyWithQuestions.value = true;
  kpPage.value = 1;
  if (selectedSubjectId.value) {
    void loadStats(selectedSubjectId.value, days.value);
  } else {
    loading.value = false;
  }
}

function changeWindow(next: TrendDays): void {
  if (next === days.value) return;
  days.value = next;
  if (selectedSubjectId.value) {
    void loadStats(selectedSubjectId.value, next);
  }
}

function refresh(): void {
  if (selectedSubjectId.value) {
    void loadStats(selectedSubjectId.value, days.value);
  }
}

onMounted(() => {
  void loadSubjects();
});
</script>

<template>
  <section class="stats-workspace" aria-labelledby="stats-title">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">题库治理</p>
        <h1 id="stats-title">题库统计</h1>
      </div>
      <div class="title-actions">
        <RouterLink class="secondary-action" to="/admin/review">
          前往题目审核
        </RouterLink>
      </div>
    </div>

    <section class="kb-card stats-toolbar" aria-label="统计范围">
      <label class="knowledge-field stats-subject-field">
        <span>课程</span>
        <select
          v-model="selectedSubjectId"
          aria-label="统计课程"
          :disabled="subjectsLoading || subjects.length === 0"
          @change="changeSubject"
        >
          <option v-if="subjects.length === 0" value="">暂无课程</option>
          <option
            v-for="subject in subjects"
            :key="subject.id"
            :value="subject.id"
          >
            {{ subject.name }}{{ subject.is_active ? "" : "（已停用）" }}
          </option>
        </select>
      </label>
      <div class="stats-window-switch" role="group" aria-label="统计窗口">
        <button
          type="button"
          :class="{ active: days === 7 }"
          :aria-pressed="days === 7"
          :disabled="!selectedSubjectId || loading"
          @click="changeWindow(7)"
        >
          近 7 天
        </button>
        <button
          type="button"
          :class="{ active: days === 30 }"
          :aria-pressed="days === 30"
          :disabled="!selectedSubjectId || loading"
          @click="changeWindow(30)"
        >
          近 30 天
        </button>
      </div>
      <button
        class="secondary-action"
        type="button"
        :disabled="!selectedSubjectId || loading"
        @click="refresh"
      >
        {{ loading ? "正在刷新…" : "刷新统计" }}
      </button>
    </section>

    <div v-if="subjectsError" class="stats-error" role="alert">
      <span>{{ subjectsError }}</span>
      <button class="secondary-action" type="button" @click="loadSubjects">
        重试加载课程
      </button>
    </div>

    <section v-else-if="subjectsLoading" class="kb-card stats-placeholder" role="status">
      正在加载课程…
    </section>

    <section
      v-else-if="subjects.length === 0 && !loading"
      class="kb-card stats-placeholder"
      role="status"
    >
      <strong>暂无课程</strong>
      <p>请先在知识体系管理中创建课程，再查看题库统计。</p>
      <RouterLink class="primary-link" to="/admin/knowledge">
        前往知识体系管理
      </RouterLink>
    </section>

    <template v-else>
      <div v-if="error" class="stats-error" role="alert">
        <span>{{ error }}</span>
        <button class="secondary-action" type="button" @click="refresh">
          重试
        </button>
      </div>
      <p v-else-if="loading && !stats" class="stats-loading" role="status">
        正在加载题库统计…
      </p>

      <div v-if="stats" class="stats-content">
        <section class="stats-kpi-grid" aria-label="题库概览">
          <article class="kb-card stats-kpi">
            <h2>有效题库题目</h2>
            <strong class="stats-kpi__value">{{ stats.overview.pool_total }}</strong>
          </article>
          <article class="kb-card stats-kpi">
            <h2>待公共化</h2>
            <strong class="stats-kpi__value">{{ stats.overview.pending_public }}</strong>
          </article>
          <article class="kb-card stats-kpi">
            <h2>复核池积压</h2>
            <strong class="stats-kpi__value">{{ stats.overview.revision_backlog }}</strong>
          </article>
          <article class="kb-card stats-kpi">
            <h2>待处理反馈</h2>
            <strong class="stats-kpi__value">{{ stats.overview.pending_feedback }}</strong>
          </article>
        </section>

        <section
          v-if="trendHasData || activeGates.length > 0"
          class="kb-card stats-panel stats-trend"
          aria-labelledby="stats-trend-title"
        >
          <div class="workspace-section-heading">
            <div>
              <h2 id="stats-trend-title">近 {{ stats.trend.days }} 天趋势</h2>
            </div>
            <span class="kb-count">共 {{ stats.trend.points.length }} 天</span>
          </div>
          <p class="stats-trend__summary" data-testid="stats-trend-summary">
            本窗口新增 {{ trendTotals.newQuestions }} 题、审核处理
            {{ trendTotals.reviewed }} 题；当前待公共化
            {{ stats.overview.pending_public }} 题
          </p>
          <p v-if="!trendHasData" class="stats-empty-text">
            窗口内暂无新增题目或审核记录
          </p>
          <div
            v-else
            class="stats-trend__charts"
            :class="{ 'stats-trend__charts--compact-feedback': !feedbackHasActivity }"
          >
            <figure class="stats-trend-chart">
              <figcaption>题目与审核</figcaption>
              <svg
                class="stats-trend-chart__svg"
                :class="{
                  'stats-trend-chart__svg--long': reviewChart.width > CHART_BASE_WIDTH,
                }"
                :viewBox="`0 0 ${reviewChart.width} ${CHART_VIEW_HEIGHT}`"
                role="img"
                aria-label="题目新增与审核处理趋势"
              >
                <rect
                  v-for="bar in reviewChart.bars"
                  :key="bar.key"
                  :x="bar.x"
                  :y="bar.y"
                  :width="bar.width"
                  :height="bar.height"
                  :class="['trend-bar', bar.tone]"
                >
                  <title>{{ bar.title }}</title>
                </rect>
                <text
                  v-for="label in reviewChart.labels"
                  :key="label.key"
                  :x="label.x"
                  :y="label.y"
                  text-anchor="middle"
                >
                  {{ label.text }}
                </text>
              </svg>
              <ul class="stats-trend-legend">
                <li v-for="item in REVIEW_SERIES" :key="item.key">
                  <i :class="['trend-dot', item.tone]" aria-hidden="true"></i>
                  {{ item.label }}
                </li>
              </ul>
            </figure>
            <figure
              v-if="feedbackHasActivity"
              class="stats-trend-chart"
            >
              <figcaption>题目反馈</figcaption>
              <svg
                class="stats-trend-chart__svg"
                :class="{
                  'stats-trend-chart__svg--long': feedbackChart.width > CHART_BASE_WIDTH,
                }"
                :viewBox="`0 0 ${feedbackChart.width} ${CHART_VIEW_HEIGHT}`"
                role="img"
                aria-label="题目反馈新增与处理趋势"
              >
                <rect
                  v-for="bar in feedbackChart.bars"
                  :key="bar.key"
                  :x="bar.x"
                  :y="bar.y"
                  :width="bar.width"
                  :height="bar.height"
                  :class="['trend-bar', bar.tone]"
                >
                  <title>{{ bar.title }}</title>
                </rect>
                <text
                  v-for="label in feedbackChart.labels"
                  :key="label.key"
                  :x="label.x"
                  :y="label.y"
                  text-anchor="middle"
                >
                  {{ label.text }}
                </text>
              </svg>
              <ul class="stats-trend-legend">
                <li v-for="item in FEEDBACK_SERIES" :key="item.key">
                  <i :class="['trend-dot', item.tone]" aria-hidden="true"></i>
                  {{ item.label }}
                </li>
              </ul>
            </figure>
            <figure
              v-else
              class="stats-trend-chart stats-trend-chart--empty"
            >
              <figcaption>题目反馈</figcaption>
              <p class="stats-trend-empty">
                近 {{ stats.trend.days }} 天没有新增反馈或处理记录
              </p>
              <ul class="stats-trend-legend">
                <li v-for="item in FEEDBACK_SERIES" :key="item.key">
                  <i :class="['trend-dot', item.tone]" aria-hidden="true"></i>
                  {{ item.label }}
                </li>
              </ul>
            </figure>
          </div>

          <div class="stats-gate">
            <div class="stats-panel__head">
              <h3>生成拦截分布</h3>
            </div>
            <p v-if="activeGates.length === 0" class="stats-empty-text">
              窗口内暂无被拦截题目
            </p>
            <div v-else class="stats-bar-list">
              <div
                v-for="gate in activeGates"
                :key="gate.gate"
                class="stats-bar-row"
              >
                <div class="stats-bar-row__head">
                  <span>{{ gate.label }}</span>
                  <span>{{ gate.count }} 题 · {{ gatePercent(gate.count) }}%</span>
                </div>
                <div class="stats-bar" aria-hidden="true">
                  <span
                    :style="{ width: `${gatePercent(gate.count)}%` }"
                  ></span>
                </div>
              </div>
            </div>
          </div>
        </section>

        <p
          v-if="stats.overview.pool_total === 0 && statusTotal === 0"
          class="kb-card stats-placeholder"
        >暂无题目数据</p>
        <section
          v-if="stats.overview.pool_total > 0 || statusTotal > 0"
          class="kb-card stats-panel stats-distributions"
          aria-label="题库结构分布"
        >
          <section class="kb-card stats-panel" aria-labelledby="stats-difficulty-title">
            <div class="stats-panel__head">
              <h2 id="stats-difficulty-title">难度分布</h2>
            </div>
            <p v-if="stats.overview.pool_total === 0" class="stats-empty-text">
              暂无有效题目
            </p>
            <div v-else class="stats-bar-list">
              <div
                v-for="item in stats.difficulty_distribution"
                :key="item.difficulty"
                class="stats-bar-row"
              >
                <div class="stats-bar-row__head">
                  <span>{{ item.label }}</span>
                  <span>
                    {{ item.count }} 题 ·
                    {{ percent(item.count, stats.overview.pool_total) }}%
                  </span>
                </div>
                <div class="stats-bar" aria-hidden="true">
                  <span
                    :style="{
                      width: `${percent(item.count, stats.overview.pool_total)}%`,
                    }"
                  ></span>
                </div>
              </div>
            </div>
          </section>

          <section class="kb-card stats-panel" aria-labelledby="stats-source-title">
            <div class="stats-panel__head">
              <h2 id="stats-source-title">来源分布</h2>
            </div>
            <p v-if="stats.overview.pool_total === 0" class="stats-empty-text">
              暂无有效题目
            </p>
            <div v-else class="stats-bar-list">
              <div
                v-for="item in stats.source_distribution"
                :key="item.source"
                class="stats-bar-row"
              >
                <div class="stats-bar-row__head">
                  <span>{{ item.label }}</span>
                  <span>
                    {{ item.count }} 题 ·
                    {{ percent(item.count, stats.overview.pool_total) }}%
                  </span>
                </div>
                <div class="stats-bar" aria-hidden="true">
                  <span
                    :style="{
                      width: `${percent(item.count, stats.overview.pool_total)}%`,
                    }"
                  ></span>
                </div>
              </div>
            </div>
          </section>

          <section class="kb-card stats-panel" aria-labelledby="stats-status-title">
            <div class="stats-panel__head">
              <h2 id="stats-status-title">题目状态分布</h2>
              <span>全部未删除题目 {{ statusTotal }} 道</span>
            </div>
            <p v-if="statusTotal === 0" class="stats-empty-text">暂无题目</p>
            <div v-else class="stats-bar-list">
              <div
                v-for="item in stats.status_distribution"
                :key="item.status"
                class="stats-bar-row"
              >
                <div class="stats-bar-row__head">
                  <span>{{ item.label }}</span>
                  <span>
                    {{ item.count }} 题 · {{ percent(item.count, statusTotal) }}%
                  </span>
                </div>
                <div class="stats-bar" aria-hidden="true">
                  <span
                    :style="{
                      width: `${percent(item.count, statusTotal)}%`,
                    }"
                  ></span>
                </div>
              </div>
            </div>
          </section>
        </section>

        <section class="kb-card stats-panel" aria-labelledby="stats-kp-title">
          <div class="workspace-section-heading">
            <div>
              <h2 id="stats-kp-title">各考点题目数</h2>
            </div>
            <span class="kb-count">共 {{ stats.knowledge_points.length }} 个考点</span>
          </div>
          <p v-if="stats.knowledge_points.length === 0" class="stats-empty-text">
            该课程暂无考点
          </p>
          <template v-else>
            <div class="stats-kp-controls">
              <label class="stats-kp-search">
                <span class="visually-hidden">搜索考点</span>
                <input
                  v-model.trim="kpQuery"
                  type="search"
                  name="stats-kp-search"
                  aria-label="搜索考点"
                  placeholder="搜索考点名称、编码或章节"
                  autocomplete="off"
                  @input="kpPage = 1"
                />
              </label>
              <label class="stats-kp-toggle">
                <input
                  v-model="onlyWithQuestions"
                  type="checkbox"
                  name="stats-kp-only-with-questions"
                  @change="kpPage = 1"
                />
                <span>只看有题考点</span>
              </label>
              <label class="stats-kp-sort">
                <span>排序</span>
                <select v-model="kpSort" aria-label="考点排序" @change="kpPage = 1">
                  <option value="catalog">目录顺序</option>
                  <option value="count_asc">题数从少到多</option>
                  <option value="count_desc">题数从多到少</option>
                </select>
              </label>
              <span class="stats-kp-match">
                筛选后 {{ filteredKnowledgePoints.length }} 个
              </span>
            </div>
            <p
              v-if="filteredKnowledgePoints.length === 0"
              class="stats-empty-text stats-kp-no-match"
            >
              没有符合条件的考点，可清空关键词或取消“只看有题考点”。
            </p>
            <template v-else>
              <ul class="stats-kp-list">
                <li
                  v-for="point in pagedKnowledgePoints"
                  :key="point.id"
                  class="stats-kp-row"
                >
                  <div class="stats-kp-row__main">
                    <div class="stats-kp-row__title">
                      <strong>{{ point.name }}</strong>
                      <code>{{ point.code }}</code>
                      <span v-if="!point.is_active" class="tag">已停用</span>
                    </div>
                    <span class="stats-kp-row__chapter">
                      {{ point.chapter_name }}
                    </span>
                  </div>
                  <div class="stats-kp-row__metric">
                    <span class="stats-kp-row__count">{{ point.count }} 题</span>
                    <div class="stats-bar stats-bar--thin" aria-hidden="true">
                      <span
                        :style="{ width: knowledgePointWidth(point.count) }"
                      ></span>
                    </div>
                  </div>
                </li>
              </ul>
              <div
                v-if="kpPageCount > 1"
                class="stats-kp-pagination"
                aria-label="考点列表分页"
              >
                <span>
                  第 {{ currentKpPage }} / {{ kpPageCount }} 页 · 每页
                  {{ KP_PAGE_SIZE }} 个考点
                </span>
                <div class="inline-actions">
                  <button
                    class="secondary-action"
                    type="button"
                    :disabled="currentKpPage <= 1"
                    @click="kpPage = currentKpPage - 1"
                  >
                    上一页
                  </button>
                  <button
                    class="secondary-action"
                    type="button"
                    :disabled="currentKpPage >= kpPageCount"
                    @click="kpPage = currentKpPage + 1"
                  >
                    下一页
                  </button>
                </div>
              </div>
            </template>
          </template>
        </section>

        <section
          v-if="stats.feedback_top.length > 0"
          class="kb-card stats-panel"
          aria-labelledby="stats-top-title"
        >
          <div class="workspace-section-heading">
            <div>
              <h2 id="stats-top-title">反馈集中题目 Top 10</h2>
            </div>
            <span class="kb-count">共 {{ stats.feedback_top.length }} 题</span>
          </div>
          <ol class="stats-top-list">
            <li
              v-for="(item, index) in stats.feedback_top"
              :key="item.question_id"
              class="stats-top-item"
            >
              <span class="stats-top-item__rank">
                {{ index + 1 }}
              </span>
              <div class="stats-top-item__body">
                <div class="stats-top-item__head">
                  <strong class="stats-top-item__stem">
                    {{ item.stem_preview }}
                  </strong>
                  <span class="stats-top-item__badges">
                    <span class="tag">{{ item.type_label }}</span>
                    <span class="tag" :class="statusTagClass[item.status] ?? ''">
                      {{ item.status_label }}
                    </span>
                  </span>
                  <RouterLink
                    class="stats-top-item__link"
                    :to="{
                      path: '/admin/review',
                      query: { question_id: item.question_id },
                    }"
                    :aria-label="`查看审核详情：${item.stem_preview}`"
                  >
                    查看审核详情 →
                  </RouterLink>
                </div>
                <div class="stats-top-item__meta">
                  <span>反馈 {{ item.feedback_count }} 条</span>
                  <span>待处理 {{ item.pending_feedback_count }} 条</span>
                  <span>
                    主要类型：{{ item.top_feedback_type_label ?? "暂无" }}
                  </span>
                  <span>最近反馈：{{ formatTime(item.latest_feedback_at) }}</span>
                </div>
              </div>
            </li>
          </ol>
        </section>
      </div>
    </template>
  </section>
</template>
