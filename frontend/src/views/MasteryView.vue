<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink, useRouter } from "vue-router";
import ActivityHeatmap from "@/components/ActivityHeatmap.vue";
import KnowledgeMap from "@/components/KnowledgeMap.vue";
import {
  getLearningActivity,
  getLearningReport,
  getMasteryHistory,
  getMasteryOverview,
  type LearningActivity,
  type LearningReport,
  type LearningReportDays,
  type LearningTrendPoint,
  type MasteryHistory,
  type MasteryOverview,
} from "@/api/mastery";
import { ApiError } from "@/api/http";
import { bloomLabel } from "@/utils/displayLabels";
import { masteryToneClass } from "@/utils/masteryTone";

type Point = MasteryOverview["subjects"][number]["knowledge_points"][number];
interface LevelSummary {
  bloom_level: string;
  value: number;
}
interface ChapterCard {
  key: string;
  subjectName: string;
  chapterName: string;
  chapterCode: string;
  chapterSortOrder: number;
  points: Point[];
  overall: number;
  answered: number;
  assessed: number;
  levels: LevelSummary[];
}
interface ChartPoint {
  index: number;
  date: string;
  answered: number;
  correct: number;
  rate: number;
  x: number;
  y: number;
  summary: string;
}
interface ChartTick {
  index: number;
  x: number;
  label: string;
}

const BLOOM_ORDER = ["remember", "understand", "apply", "analyze"];
const CHART = { width: 640, height: 190, left: 44, right: 32, top: 16, bottom: 30 };
const CHART_PLOT_WIDTH = CHART.width - CHART.left - CHART.right;
const CHART_PLOT_HEIGHT = CHART.height - CHART.top - CHART.bottom;
const CHART_GRID_RATES = [0, 0.25, 0.5, 0.75, 1];
const LONG_TREND_TICKS = [0, 7, 14, 21, 29];

const router = useRouter();
const overview = ref<MasteryOverview | null>(null);
const selectedSubject = ref("");
const onlyCandidates = ref(false);
const pointQuery = ref("");
const error = ref("");
const loading = ref(true);
const history = ref<MasteryHistory | null>(null);
const historyChapter = ref<ChapterCard | null>(null);
const historyError = ref("");
const historyLoading = ref(false);
const report = ref<LearningReport | null>(null);
const reportDays = ref<LearningReportDays>(30);
const reportLoading = ref(true);
const reportError = ref("");
const activity = ref<LearningActivity | null>(null);
const activityError = ref("");
let activitySerial = 0;
const expandedChapterKeys = ref<Set<string>>(new Set());
const compactViewport = ref(
  typeof window !== "undefined" ? window.innerWidth <= 640 : false,
);
let reportSerial = 0;

const subjectOptions = computed(() => overview.value?.subjects ?? []);
const allPoints = computed<Point[]>(() =>
  subjectOptions.value.flatMap((subject) => subject.knowledge_points),
);
const masterySummary = computed(() => {
  const points = allPoints.value;
  const total = points.length;
  const answered = points.filter((point) => point.answered_count > 0);
  const average = answered.length
    ? Math.round((answered.reduce((sum, point) => sum + point.overall, 0) / answered.length) * 100)
    : 0;
  return {
    total,
    average,
    answered: answered.length,
    mastered: answered.filter((point) => point.overall >= 0.6).length,
    weak: answered.filter((point) => point.overall < 0.6).length,
    unlearned: total - answered.length,
  };
});

function chapterOverall(points: Point[]): number {
  const answered = points.filter((point) => point.answered_count > 0);
  if (answered.length === 0) return 0;
  return answered.reduce((sum, point) => sum + point.overall, 0) / answered.length;
}

function chapterLevels(points: Point[]): LevelSummary[] {
  const values = new Map<string, number[]>();
  for (const point of points) {
    if (point.answered_count <= 0) continue;
    for (const level of point.levels) {
      const list = values.get(level.bloom_level) ?? [];
      list.push(level.value);
      values.set(level.bloom_level, list);
    }
  }
  const order = [
    ...BLOOM_ORDER.filter((bloom) => values.has(bloom)),
    ...[...values.keys()].filter((bloom) => !BLOOM_ORDER.includes(bloom)),
  ];
  return order.map((bloom) => {
    const list = values.get(bloom) ?? [];
    return {
      bloom_level: bloom,
      value: list.length ? list.reduce((sum, value) => sum + value, 0) / list.length : 0,
    };
  });
}

const chapters = computed<ChapterCard[]>(() => {
  const map = new Map<string, ChapterCard>();
  for (const subject of subjectOptions.value) {
    for (const point of subject.knowledge_points) {
      const key = point.chapter_id ? `${subject.id}:${point.chapter_id}` : `${subject.id}:point:${point.id}`;
      let card = map.get(key);
      if (!card) {
        card = {
          key,
          subjectName: subject.name,
          chapterName: point.chapter_name ?? point.name,
          chapterCode: point.chapter_code ?? point.code,
          chapterSortOrder: point.chapter_sort_order ?? 0,
          points: [],
          overall: 0,
          answered: 0,
          assessed: 0,
          levels: [],
        };
        map.set(key, card);
      }
      card.points.push(point);
    }
  }
  return [...map.values()]
    .map((card) => ({
      ...card,
      overall: chapterOverall(card.points),
      answered: card.points.reduce((sum, point) => sum + point.answered_count, 0),
      assessed: card.points.filter((point) => point.answered_count > 0).length,
      levels: chapterLevels(card.points),
    }))
    .sort((a, b) => a.chapterSortOrder - b.chapterSortOrder || a.chapterCode.localeCompare(b.chapterCode) || a.subjectName.localeCompare(b.subjectName));
});

const normalizedPointQuery = computed(() => pointQuery.value.trim().toLowerCase());

function pointMatches(point: Point, keyword: string): boolean {
  return (
    point.name.toLowerCase().includes(keyword) ||
    point.code.toLowerCase().includes(keyword)
  );
}

function visiblePoints(card: ChapterCard): Point[] {
  const keyword = normalizedPointQuery.value;
  const chapterMatches =
    keyword.length > 0 &&
    (card.chapterName.toLowerCase().includes(keyword) ||
      card.chapterCode.toLowerCase().includes(keyword));
  return card.points.filter((point) => {
    if (onlyCandidates.value && !point.is_recommendation_candidate) return false;
    if (!keyword || chapterMatches) return true;
    return pointMatches(point, keyword);
  });
}

const visibleChapters = computed(() => {
  const subject = selectedSubject.value;
  return chapters.value
    .filter((card) => !subject || card.key.startsWith(`${subject}:`))
    .map((card) => ({ card, points: visiblePoints(card) }))
    .filter((entry) => entry.points.length > 0);
});
const visiblePointCount = computed(() =>
  visibleChapters.value.reduce((total, entry) => total + entry.points.length, 0),
);

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function percentOrDash(value: number | null): string {
  return value === null ? "—" : percent(value);
}

const comparison = computed(() => report.value?.comparison ?? null);
const comparisonTitle = computed(() =>
  reportDays.value === 7 ? "本周与上周对比" : "近 30 天与前 30 天对比",
);

function periodRangeText(start: string, end: string): string {
  return `${start.slice(5)}–${end.slice(5)}`;
}

function deltaTone(diff: number): string {
  if (diff === 0) return "";
  return diff > 0 ? "is-up" : "is-down";
}

function barWidth(value: number | null, max: number): string {
  if (value === null || value <= 0 || max <= 0) return "0%";
  return `${Math.max(6, Math.round((value / max) * 100))}%`;
}

function rateDiff(
  current: number | null,
  previous: number | null,
): number {
  if (current === null || previous === null) return 0;
  return Math.round((current - previous) * 1000) / 10;
}

const answeredMax = computed(() =>
  Math.max(
    comparison.value?.current.answered ?? 0,
    comparison.value?.previous.answered ?? 0,
    1,
  ),
);
const daysMax = computed(() =>
  Math.max(
    comparison.value?.current.active_days ?? 0,
    comparison.value?.previous.active_days ?? 0,
    1,
  ),
);
const masteryBarWidth = computed(() => {
  const value = comparison.value?.mastery_delta ?? null;
  if (value === null) return "0%";
  return `${Math.min(50, Math.round(Math.abs(value) * 50))}%`;
});
const masteryBarTone = computed(() => {
  const value = comparison.value?.mastery_delta ?? 0;
  return deltaTone(value);
});

function pct(value: number): string {
  return `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`;
}

function moveRangeStyle(before: number, after: number): Record<string, string> {
  const low = Math.min(before, after);
  const high = Math.max(before, after);
  const left = Math.round(Math.min(100, Math.max(0, low * 100)) * 10) / 10;
  const width = Math.round(Math.min(100, Math.max(0, (high - low) * 100)) * 10) / 10;
  return { left: `${left}%`, width: `${width}%` };
}

function countDelta(current: number, previous: number, unit: string): string {
  const diff = current - previous;
  if (diff === 0) return "持平";
  return `${diff > 0 ? "+" : "−"}${Math.abs(diff)}${unit}`;
}

function ratePointDelta(
  current: number | null,
  previous: number | null,
): string {
  if (current === null && previous === null) return "暂无数据";
  if (current === null || previous === null) return "暂无对比";
  const diff = Math.round((current - previous) * 100);
  if (diff === 0) return "持平";
  return `${diff > 0 ? "+" : "−"}${Math.abs(diff)} 个百分点`;
}

function masteryDeltaText(value: number): string {
  const points = Math.round(value * 100);
  if (points === 0) return "0%";
  return `${points > 0 ? "+" : "−"}${Math.abs(points)}%`;
}

function masteryDeltaTone(value: number | null): string {
  if (value === null || Math.round(value * 100) === 0) return "";
  return value > 0 ? "is-up" : "is-down";
}

const trendPoints = computed<LearningTrendPoint[]>(
  () => report.value?.trend.points ?? [],
);
const trendHasData = computed(() =>
  trendPoints.value.some((point) => point.answered > 0),
);
const trendDataPoints = computed(() =>
  trendPoints.value.filter((point) => point.answered > 0),
);
const trendSummary = computed(() => {
  const current = report.value;
  if (!current || !trendHasData.value) {
    return `近 ${current?.scope.days ?? reportDays.value} 天还没有作答记录`;
  }
  return `近 ${current.scope.days} 天作答 ${current.summary.window_answered} 题，正确率 ${percentOrDash(current.summary.window_correct_rate)}`;
});
const trendAriaLabel = computed(() => {
  const current = report.value;
  if (!current) return "正确率趋势";
  if (!trendHasData.value) {
    return `近 ${current.scope.days} 天正确率趋势：暂无作答记录`;
  }
  return `近 ${current.scope.days} 天正确率趋势：作答 ${current.summary.window_answered} 题，正确率 ${percentOrDash(current.summary.window_correct_rate)}`;
});

function chartX(index: number, total: number): number {
  if (total <= 1) return CHART.left + CHART_PLOT_WIDTH / 2;
  return CHART.left + (index * CHART_PLOT_WIDTH) / (total - 1);
}

function chartY(rate: number): number {
  return CHART.top + (1 - rate) * CHART_PLOT_HEIGHT;
}

const chartGridLines = CHART_GRID_RATES.map((rate) => ({
  rate,
  label: `${Math.round(rate * 100)}%`,
  y: Number(chartY(rate).toFixed(1)),
}));
const chartPoints = computed<ChartPoint[]>(() => {
  const points = trendPoints.value;
  return points.flatMap((point, index) => {
    if (point.answered === 0 || point.correct_rate === null) return [];
    const rate = point.correct_rate;
    return [
      {
        index,
        date: point.date,
        answered: point.answered,
        correct: point.correct,
        rate,
        x: Number(chartX(index, points.length).toFixed(1)),
        y: Number(chartY(rate).toFixed(1)),
        summary: `${point.date}：作答 ${point.answered} 题，正确率 ${percent(rate)}`,
      },
    ];
  });
});
const chartPolyline = computed(() =>
  chartPoints.value.map((point) => `${point.x},${point.y}`).join(" "),
);
const chartTicks = computed<ChartTick[]>(() => {
  const points = trendPoints.value;
  if (points.length === 0) return [];
  let indexes: number[];
  if (compactViewport.value) {
    indexes = points.length <= 3
      ? points.map((_, index) => index)
      : [...new Set([0, Math.floor((points.length - 1) / 2), points.length - 1])];
  } else {
    indexes =
      points.length <= 10
        ? points.map((_, index) => index)
        : LONG_TREND_TICKS.filter((index) => index < points.length);
  }
  return indexes.map((index) => ({
    index,
    x: Number(chartX(index, points.length).toFixed(1)),
    label: points[index].date.slice(5),
  }));
});
async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try { overview.value = await getMasteryOverview(); }
  catch (reason) { error.value = reason instanceof ApiError ? reason.message : "掌握度加载失败"; }
  finally { loading.value = false; }
}

async function loadReport(): Promise<void> {
  const serial = ++reportSerial;
  const days = reportDays.value;
  const subjectId = selectedSubject.value || undefined;
  reportLoading.value = true;
  reportError.value = "";
  report.value = null;
  try {
    const result = await getLearningReport(days, subjectId);
    if (serial !== reportSerial) return;
    report.value = result;
  } catch (reason) {
    if (serial !== reportSerial) return;
    reportError.value =
      reason instanceof ApiError ? reason.message : "学情看板加载失败，请稍后重试";
  } finally {
    if (serial === reportSerial) reportLoading.value = false;
  }
}

function selectReportDays(days: LearningReportDays): void {
  if (reportDays.value === days) return;
  reportDays.value = days;
  void loadReport();
}

async function loadActivity(): Promise<void> {
  const serial = ++activitySerial;
  const subjectId = selectedSubject.value || undefined;
  activityError.value = "";
  try {
    const result = await getLearningActivity(subjectId);
    if (serial !== activitySerial) return;
    activity.value = result;
  } catch (reason) {
    if (serial !== activitySerial) return;
    activity.value = null;
    activityError.value =
      reason instanceof ApiError ? reason.message : "作答热力加载失败，请稍后重试";
  }
}

function onSubjectChange(): void {
  void loadReport();
  void loadActivity();
}

const activityTotalText = computed(() => {
  if (activity.value) return `过去一年作答 ${activity.value.total_answered} 题`;
  if (activityError.value) return "过去一年作答 — 题";
  return "过去一年作答 … 题";
});

function openHistoryDate(date: string): void {
  void router.push({ path: "/history", query: { date } });
}

const assessedChapterKeys = computed(() =>
  visibleChapters.value
    .filter((entry) => entry.card.assessed > 0)
    .map((entry) => entry.card.key),
);
const allChaptersExpanded = computed(
  () =>
    assessedChapterKeys.value.length > 0 &&
    assessedChapterKeys.value.every((key) => expandedChapterKeys.value.has(key)),
);

function toggleAllChapters(): void {
  const next = new Set(expandedChapterKeys.value);
  if (allChaptersExpanded.value) {
    for (const key of assessedChapterKeys.value) next.delete(key);
  } else {
    for (const key of assessedChapterKeys.value) next.add(key);
  }
  expandedChapterKeys.value = next;
}

function toggleChapterDetails(key: string): void {
  const next = new Set(expandedChapterKeys.value);
  if (next.has(key)) next.delete(key);
  else next.add(key);
  expandedChapterKeys.value = next;
}

function closeHistory(): void {
  historyChapter.value = null;
  history.value = null;
  historyError.value = "";
}

async function openHistory(card: ChapterCard): Promise<void> {
  historyChapter.value = card;
  history.value = null;
  historyError.value = "";
  historyLoading.value = true;
  try {
    const activePoints = card.points.filter((point) => point.answered_count > 0);
    if (activePoints.length === 0) {
      history.value = { items: [], total: 0, page: 1, size: 20 };
      return;
    }
    const results = await Promise.all(
      activePoints.map((point) => getMasteryHistory(point.id, 1, 20)),
    );
    const items = results
      .flatMap((result) => result.items)
      .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
    history.value = { items, total: items.length, page: 1, size: 20 };
  } catch (reason) {
    historyError.value = reason instanceof ApiError ? reason.message : "历史加载失败，请稍后重试";
  } finally {
    historyLoading.value = false;
  }
}

function syncViewport(): void {
  compactViewport.value = window.innerWidth <= 640;
}

const hashScrollPending = ref(
  typeof window !== "undefined" && window.location.hash === "#knowledge-map",
);

function scrollToKnowledgeMapIfNeeded(): void {
  if (!hashScrollPending.value) return;
  if (reportLoading.value || (!activity.value && !activityError.value)) return;
  hashScrollPending.value = false;
  void nextTick(() => {
    document
      .getElementById("knowledge-map")
      ?.scrollIntoView?.({ block: "start" });
  });
}

watch([reportLoading, activity, activityError], scrollToKnowledgeMapIfNeeded);

onMounted(() => {
  window.addEventListener("resize", syncViewport);
  void load();
  void loadReport();
  void loadActivity();
  scrollToKnowledgeMapIfNeeded();
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", syncViewport);
});
</script>

<template>
  <section class="mastery-workspace">
    <header class="workspace-title-row mastery-head">
      <div>
        <h1>学情报告</h1>
      </div>
    </header>

    <section class="learning-board" aria-labelledby="learning-board-title">
      <article
        v-if="activity || activityError"
        class="kb-card learning-activity"
        aria-labelledby="learning-activity-title"
      >
        <header class="learning-card__head learning-activity__head">
          <h3 id="learning-activity-title" class="learning-board__total">{{ activityTotalText }}</h3>
          <p v-if="activity" class="learning-activity__meta">
            作答 {{ activity.active_days }} 天 · 连续打卡 {{ activity.streak_days }} 天
          </p>
        </header>
        <p v-if="activityError" class="helper-copy learning-activity__error">{{ activityError }}</p>
        <ActivityHeatmap
          v-else-if="activity"
          :days="activity.days"
          label="过去一年每日作答热力图"
          @select="openHistoryDate"
        />
      </article>

      <header class="learning-board__head">
        <div class="learning-board__summary">
          <h2 id="learning-board-title">学习总览</h2>
        </div>
        <div class="learning-board__controls">
          <label class="learning-course">
            <span class="visually-hidden">选择课程</span>
            <select
              v-model="selectedSubject"
              aria-label="选择课程"
              @change="onSubjectChange"
            >
              <option value="">全部课程</option>
              <option v-for="subject in subjectOptions" :key="subject.id" :value="subject.id">
                {{ subject.name }}
              </option>
            </select>
          </label>
          <div class="learning-range" role="group" aria-label="趋势时间范围">
            <button
              class="learning-range__btn"
              :class="{ 'is-active': reportDays === 7 }"
              type="button"
              :aria-pressed="reportDays === 7"
              :disabled="reportLoading"
              @click="selectReportDays(7)"
            >
              近 7 天
            </button>
            <button
              class="learning-range__btn"
              :class="{ 'is-active': reportDays === 30 }"
              type="button"
              :aria-pressed="reportDays === 30"
              :disabled="reportLoading"
              @click="selectReportDays(30)"
            >
              近 30 天
            </button>
          </div>
        </div>
      </header>

      <p v-if="reportLoading" class="loading-line">正在加载学情看板…</p>
      <div v-else-if="reportError" class="learning-board__error">
        <p class="form-notice" role="alert">{{ reportError }}</p>
        <button class="secondary-action" type="button" @click="loadReport()">重试</button>
      </div>

      <div v-else-if="report" class="learning-board__body">
        <div class="kb-card learning-metrics learning-metrics--strip">
          <article class="learning-metric">
            <span class="learning-metric__label">练习天数</span>
            <strong>{{ report.summary.practice_days }}<small> 天</small></strong>
          </article>
          <article class="learning-metric">
            <span class="learning-metric__label">累计作答</span>
            <strong>{{ report.summary.total_answered }}<small> 题</small></strong>
          </article>
          <article class="learning-metric">
            <span class="learning-metric__label">近 {{ report.scope.days }} 天正确率</span>
            <strong>{{ percentOrDash(report.summary.window_correct_rate) }}</strong>
          </article>
          <article class="learning-metric">
            <span class="learning-metric__label">错题消化率</span>
            <strong>{{ percentOrDash(report.wrong_digestion.rate) }}</strong>
          </article>
        </div>

        <article
          v-if="comparison"
          class="kb-card learning-weekly"
          aria-labelledby="learning-weekly-title"
        >
          <header class="learning-card__head learning-weekly__head">
            <div>
              <h3 id="learning-weekly-title">{{ comparisonTitle }}</h3>
              <p class="learning-weekly__range">
                <span>本期 {{ periodRangeText(comparison.current.start, comparison.current.end) }}</span>
                <span>上期 {{ periodRangeText(comparison.previous.start, comparison.previous.end) }}</span>
              </p>
            </div>
          </header>
          <div class="learning-weekly__grid">
            <div class="learning-weekly__metric">
              <div class="learning-weekly__top">
                <span class="learning-weekly__label">作答</span>
                <span
                  class="learning-weekly__delta"
                  :class="deltaTone(comparison.current.answered - comparison.previous.answered)"
                >
                  {{ countDelta(comparison.current.answered, comparison.previous.answered, " 题") }}
                </span>
              </div>
              <strong class="learning-weekly__value">
                {{ comparison.current.answered }}<small> 题</small>
              </strong>
              <div
                class="learning-weekly__bars"
                role="img"
                :aria-label="`作答：本期 ${comparison.current.answered} 题，上期 ${comparison.previous.answered} 题`"
              >
                <div class="learning-weekly__bar-row">
                  <span>本期</span>
                  <i><b :style="{ width: barWidth(comparison.current.answered, answeredMax) }"></b></i>
                  <em>{{ comparison.current.answered }}</em>
                </div>
                <div class="learning-weekly__bar-row learning-weekly__bar-row--prev">
                  <span>上期</span>
                  <i><b :style="{ width: barWidth(comparison.previous.answered, answeredMax) }"></b></i>
                  <em>{{ comparison.previous.answered }}</em>
                </div>
              </div>
            </div>
            <div class="learning-weekly__metric">
              <div class="learning-weekly__top">
                <span class="learning-weekly__label">正确率</span>
                <span
                  class="learning-weekly__delta"
                  :class="deltaTone(rateDiff(comparison.current.correct_rate, comparison.previous.correct_rate))"
                >
                  {{ ratePointDelta(comparison.current.correct_rate, comparison.previous.correct_rate) }}
                </span>
              </div>
              <strong class="learning-weekly__value">
                {{ percentOrDash(comparison.current.correct_rate) }}
              </strong>
              <div
                class="learning-weekly__bars"
                role="img"
                :aria-label="`正确率：本期 ${percentOrDash(comparison.current.correct_rate)}，上期 ${percentOrDash(comparison.previous.correct_rate)}`"
              >
                <div class="learning-weekly__bar-row">
                  <span>本期</span>
                  <i><b :style="{ width: barWidth(comparison.current.correct_rate, 1) }"></b></i>
                  <em>{{ percentOrDash(comparison.current.correct_rate) }}</em>
                </div>
                <div class="learning-weekly__bar-row learning-weekly__bar-row--prev">
                  <span>上期</span>
                  <i><b :style="{ width: barWidth(comparison.previous.correct_rate, 1) }"></b></i>
                  <em>{{ percentOrDash(comparison.previous.correct_rate) }}</em>
                </div>
              </div>
            </div>
            <div class="learning-weekly__metric">
              <div class="learning-weekly__top">
                <span class="learning-weekly__label">练习天数</span>
                <span
                  class="learning-weekly__delta"
                  :class="deltaTone(comparison.current.active_days - comparison.previous.active_days)"
                >
                  {{ countDelta(comparison.current.active_days, comparison.previous.active_days, " 天") }}
                </span>
              </div>
              <strong class="learning-weekly__value">
                {{ comparison.current.active_days }}<small> 天</small>
              </strong>
              <div
                class="learning-weekly__bars"
                role="img"
                :aria-label="`练习天数：本期 ${comparison.current.active_days} 天，上期 ${comparison.previous.active_days} 天`"
              >
                <div class="learning-weekly__bar-row">
                  <span>本期</span>
                  <i><b :style="{ width: barWidth(comparison.current.active_days, daysMax) }"></b></i>
                  <em>{{ comparison.current.active_days }}</em>
                </div>
                <div class="learning-weekly__bar-row learning-weekly__bar-row--prev">
                  <span>上期</span>
                  <i><b :style="{ width: barWidth(comparison.previous.active_days, daysMax) }"></b></i>
                  <em>{{ comparison.previous.active_days }}</em>
                </div>
              </div>
            </div>
            <div class="learning-weekly__metric learning-weekly__metric--mastery">
              <div class="learning-weekly__top">
                <span class="learning-weekly__label">掌握度净变化</span>
              </div>
              <strong
                v-if="comparison.mastery_delta !== null"
                class="learning-weekly__value"
                :class="masteryDeltaTone(comparison.mastery_delta)"
              >
                {{ masteryDeltaText(comparison.mastery_delta) }}
              </strong>
              <strong v-else class="learning-weekly__value learning-weekly__na">—</strong>
              <div
                class="learning-weekly__diverging"
                :class="masteryBarTone"
                role="img"
                :aria-label="
                  comparison.mastery_delta === null
                    ? '掌握度净变化：暂无对比基线'
                    : `掌握度净变化 ${masteryDeltaText(comparison.mastery_delta)}`
                "
              >
                <span class="learning-weekly__diverging-axis"></span>
                <i
                  v-if="comparison.mastery_delta !== null"
                  :style="{ width: masteryBarWidth }"
                ></i>
              </div>
              <small v-if="comparison.mastery_delta === null" class="learning-weekly__note">
                暂无对比基线
              </small>
            </div>
          </div>
          <div class="learning-weekly__moves">
            <div class="learning-weekly__move-col">
              <h4>新迁入薄弱点</h4>
              <ul v-if="comparison.weak_points.entered.length">
                <li v-for="item in comparison.weak_points.entered" :key="item.kp_code">
                  <div class="learning-weekly__move-head">
                    <strong>{{ item.kp_name }}</strong>
                    <span>{{ percent(item.before) }} → {{ percent(item.after) }}</span>
                  </div>
                  <div class="learning-weekly__move-track" aria-hidden="true">
                    <i :style="moveRangeStyle(item.before, item.after)"></i>
                    <b class="is-before" :style="{ left: pct(item.before) }"></b>
                    <b class="is-after" :style="{ left: pct(item.after) }"></b>
                  </div>
                </li>
              </ul>
              <p v-else class="helper-copy">本期无新迁入</p>
            </div>
            <div class="learning-weekly__move-col">
              <h4>已脱离薄弱点</h4>
              <ul v-if="comparison.weak_points.exited.length">
                <li v-for="item in comparison.weak_points.exited" :key="item.kp_code">
                  <div class="learning-weekly__move-head">
                    <strong>{{ item.kp_name }}</strong>
                    <span>{{ percent(item.before) }} → {{ percent(item.after) }}</span>
                  </div>
                  <div class="learning-weekly__move-track" aria-hidden="true">
                    <i :style="moveRangeStyle(item.before, item.after)"></i>
                    <b class="is-before" :style="{ left: pct(item.before) }"></b>
                    <b class="is-after" :style="{ left: pct(item.after) }"></b>
                  </div>
                </li>
              </ul>
              <p v-else class="helper-copy">本期暂无脱离</p>
            </div>
          </div>
        </article>

        <div class="learning-board__grid">
          <article class="kb-card learning-trend">
            <header class="learning-card__head">
              <div>
                <h3>正确率趋势</h3>
                <p v-if="trendHasData" class="helper-copy">{{ trendSummary }}</p>
              </div>
            </header>
            <div v-if="trendHasData" class="learning-trend__chart">
              <svg
                class="learning-trend__svg"
                :viewBox="`0 0 ${CHART.width} ${CHART.height}`"
                role="img"
                :aria-label="trendAriaLabel"
              >
                <g class="learning-trend__grid">
                  <template v-for="line in chartGridLines" :key="line.rate">
                    <line
                      :x1="CHART.left"
                      :x2="CHART.width - CHART.right"
                      :y1="line.y"
                      :y2="line.y"
                    />
                    <text
                      :x="CHART.left - 8"
                      :y="line.y + 4"
                      text-anchor="end"
                    >
                      {{ line.label }}
                    </text>
                  </template>
                </g>
                <g class="learning-trend__axis">
                  <text
                    v-for="tick in chartTicks"
                    :key="tick.index"
                    :x="tick.x"
                    :y="CHART.height - 10"
                    text-anchor="middle"
                  >
                    {{ tick.label }}
                  </text>
                </g>
                <polyline
                  v-if="chartPoints.length > 1"
                  class="learning-trend__line"
                  :points="chartPolyline"
                />
                <g class="learning-trend__points">
                  <circle
                    v-for="point in chartPoints"
                    :key="point.index"
                    :cx="point.x"
                    :cy="point.y"
                    r="4"
                  >
                    <title>{{ point.summary }}</title>
                  </circle>
                </g>
              </svg>
              <ol class="visually-hidden">
                <li v-for="point in trendDataPoints" :key="point.date">
                  {{ point.date }}：作答 {{ point.answered }} 题，正确率
                  {{ percentOrDash(point.correct_rate) }}，正确 {{ point.correct }} 题
                </li>
              </ol>
            </div>
            <p v-else class="helper-copy learning-empty">
              近 {{ report.scope.days }} 天还没有作答记录
              <RouterLink class="quiet-link" to="/generate">去智能出题 ›</RouterLink>
            </p>
          </article>

          <aside class="learning-side" aria-label="学习入口">
            <nav class="kb-card learning-links" aria-label="学习入口">
              <RouterLink class="learning-link" to="/wrong">
                <strong>错题本</strong>
                <span>
                  {{
                    report.wrong_digestion.active > 0
                      ? `待复习 ${report.wrong_digestion.active} 题`
                      : "暂无待复习错题"
                  }}
                </span>
              </RouterLink>
              <RouterLink class="learning-link" to="/recommendations">
                <strong>薄弱点推荐</strong>
                <span>按掌握度给出下一组专项练习</span>
              </RouterLink>
            </nav>
          </aside>
        </div>
      </div>
    </section>

    <section
      id="knowledge-map"
      class="learning-map-board"
      aria-labelledby="learning-map-title"
    >
      <header class="learning-board__head">
        <div class="learning-board__summary">
          <h2 id="learning-map-title">知识点掌握度</h2>
        </div>
      </header>
      <KnowledgeMap
        variant="full"
        :subject-id="selectedSubject || null"
        :mastery="overview"
        :mastery-loading="loading && !overview"
      />
    </section>

    <p v-if="loading && !overview" class="loading-line">正在加载学情报告…</p>
    <div v-if="error" class="mastery-load-error">
      <p class="form-notice" role="alert">{{ error }}</p>
      <button class="secondary-action" type="button" :disabled="loading" @click="load">
        重试
      </button>
    </div>

    <div v-if="overview" class="mastery-dashboard">
      <section class="kb-card mastery-overview-card" aria-label="掌握度概览">
        <div
          class="mastery-ring mastery-ring--lg"
          :style="{ '--progress': masterySummary.answered > 0 ? masterySummary.average : 0 }"
          role="img"
          :aria-label="`平均掌握度 ${masterySummary.answered > 0 ? `${masterySummary.average}%` : '暂无'}`"
        >
          <span>
            <strong>{{ masterySummary.answered > 0 ? `${masterySummary.average}%` : "—" }}</strong>
            <small>平均掌握度</small>
          </span>
        </div>
        <div class="mastery-overview-copy">
          <strong>共 {{ masterySummary.total }} 个考点</strong>
          <p>
            已作答 {{ masterySummary.answered }} 个 · 待加强 {{ masterySummary.weak }} 个 ·
            未学习 {{ masterySummary.unlearned }} 个
          </p>
        </div>
        <dl class="mastery-summary">
          <div class="mastery-summary__item mastery-summary__item--weak"><dt>薄弱考点</dt><dd>{{ masterySummary.weak }}</dd></div>
          <div class="mastery-summary__item mastery-summary__item--good"><dt>已掌握</dt><dd>{{ masterySummary.mastered }}</dd></div>
          <div class="mastery-summary__item"><dt>未学习</dt><dd>{{ masterySummary.unlearned }}</dd></div>
        </dl>
      </section>
    </div>

    <div class="mastery-filters">
      <label class="mastery-search">
        <span class="visually-hidden">搜索考点</span>
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4 4" /></svg>
        <input
          v-model.trim="pointQuery"
          type="search"
          name="mastery-point-search"
          aria-label="搜索考点"
          placeholder="搜索章节、考点名称或编码"
          autocomplete="off"
        />
      </label>
      <label class="mastery-check"><input v-model="onlyCandidates" type="checkbox" />仅看推荐候选</label>
      <span class="mastery-total-count">共 {{ visibleChapters.length }} 个章节</span>
      <span v-if="normalizedPointQuery" class="mastery-match-count">匹配 {{ visiblePointCount }} 个考点</span>
      <button
        v-if="assessedChapterKeys.length > 0"
        class="quiet-button mastery-expand-all"
        type="button"
        @click="toggleAllChapters"
      >
        {{ allChaptersExpanded ? "收起全部" : "展开全部" }}
      </button>
    </div>
    <p
      v-if="normalizedPointQuery && visibleChapters.length === 0"
      class="helper-copy mastery-no-match"
    >
      没有匹配的考点，请调整关键词或取消“仅看推荐候选”。
    </p>
    <section
      v-if="visibleChapters.length > 0"
      class="kb-card mastery-chapters mastery-chapter-list"
      aria-label="章节掌握度列表"
    >
      <article
        v-for="entry in visibleChapters"
        :key="entry.card.key"
        class="mastery-card mastery-chapter-card"
        :class="{
          'mastery-chapter-card--expanded': expandedChapterKeys.has(entry.card.key),
          'mastery-chapter-card--unassessed': entry.card.assessed === 0,
        }"
      >
        <div class="mastery-chapter-card__summary">
          <button
            class="mastery-chapter-card__toggle"
            type="button"
            :aria-expanded="
              entry.card.assessed > 0 && expandedChapterKeys.has(entry.card.key)
            "
            :aria-controls="`mastery-chapter-levels-${entry.card.key}`"
            :disabled="entry.card.assessed === 0"
            @click="toggleChapterDetails(entry.card.key)"
          >
            <span class="mastery-chapter-card__name">
              <strong>{{ entry.card.chapterName }}</strong>
              <small>
                {{ entry.card.subjectName }}
                <template v-if="entry.card.chapterSortOrder > 0">
                  · 第 {{ entry.card.chapterSortOrder }} 章
                </template>
              </small>
            </span>
            <span class="mastery-chapter-card__coverage">
              <strong>{{ entry.card.assessed }}/{{ entry.card.points.length }}</strong>
              <small>已评估考点</small>
            </span>
            <span
              class="mastery-chapter-card__score"
              :class="
                entry.card.assessed > 0 ? masteryToneClass(entry.card.overall) : ''
              "
            >
              <strong>
                {{
                  entry.card.assessed === 0
                    ? "未评估"
                    : percent(entry.card.overall)
                }}
              </strong>
              <i aria-hidden="true">
                <b
                  :style="{
                    width:
                      entry.card.assessed === 0
                        ? '0%'
                        : `${Math.round(entry.card.overall * 100)}%`,
                  }"
                ></b>
              </i>
            </span>
            <svg
              v-if="entry.card.assessed > 0"
              class="mastery-chapter-card__chevron"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path d="m8 10 4 4 4-4" />
            </svg>
          </button>
          <button
            v-if="
              entry.card.assessed > 0 &&
              !expandedChapterKeys.has(entry.card.key)
            "
            class="quiet-button mastery-chapter-card__history"
            type="button"
            @click="openHistory(entry.card)"
          >
            查看历史
          </button>
        </div>

        <div
          v-if="
            entry.card.assessed > 0 &&
            expandedChapterKeys.has(entry.card.key)
          "
          :id="`mastery-chapter-levels-${entry.card.key}`"
          class="mastery-chapter-card__details"
        >
          <div
            v-for="level in entry.card.levels"
            :key="level.bloom_level"
            class="mastery-level"
          >
            <div>
              <span>{{ bloomLabel(level.bloom_level) }}</span>
              <small>{{ percent(level.value) }}</small>
            </div>
            <div class="mastery-bar" :class="masteryToneClass(level.value)">
              <span
                :style="{ width: `${Math.round(level.value * 100)}%` }"
              ></span>
            </div>
          </div>
          <button
            class="quiet-button mastery-chapter-card__history mastery-chapter-card__history--detail"
            type="button"
            @click="openHistory(entry.card)"
          >
            查看历史
          </button>
        </div>
        <p class="visually-hidden">
          章节考点：{{ entry.card.points.map((point) => point.name).join("、") }}
        </p>
      </article>
    </section>
    <div v-if="historyChapter" class="dialog-backdrop" @click.self="closeHistory">
      <aside class="kb-detail-drawer" role="dialog" aria-label="掌握度历史">
        <header class="workspace-section-heading">
          <div>
            <p class="section-label">掌握度历史</p>
            <h2>{{ historyChapter.chapterName }}</h2>
          </div>
          <button class="quiet-button" type="button" @click="closeHistory">关闭</button>
        </header>
        <p v-if="historyLoading" class="loading-line">正在加载掌握度历史…</p>
        <p v-else-if="historyError" class="form-notice" role="alert">{{ historyError }}</p>
        <p v-else-if="history && history.items.length === 0" class="helper-copy">
          该章节还没有正式作答记录。
        </p>
        <article v-for="item in history?.items ?? []" :key="item.id" class="mastery-history-item">
          <strong>{{ item.knowledge_point_name }} · {{ bloomLabel(item.bloom_level) }} · {{ Math.round(item.before_value * 100) }}% → {{ Math.round(item.after_value * 100) }}%</strong>
          <span>滑窗正确率 {{ Math.round(item.window_rate * 100) }}% · {{ new Date(item.created_at).toLocaleString("zh-CN") }}</span>
        </article>
      </aside>
    </div>
  </section>
</template>
