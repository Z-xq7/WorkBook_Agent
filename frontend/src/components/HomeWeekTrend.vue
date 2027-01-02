<script setup lang="ts">
import { computed } from "vue";

import type { LearningTrendPoint } from "@/api/mastery";

const props = defineProps<{
  points: LearningTrendPoint[];
  windowEnd: string;
}>();

const WIDTH = 420;
const HEIGHT = 136;
const LEFT = 8;
const RIGHT = 8;
const BASELINE = 100;
const BAR_MAX = 44;
const BAR_WIDTH = 22;
const RATE_TOP = 38;
const WEEKDAYS = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];
const WEEKDAY_SHORTS = ["日", "一", "二", "三", "四", "五", "六"];

interface TrendColumn {
  point: LearningTrendPoint;
  center: number;
  barX: number;
  barY: number;
  barHeight: number;
  valueY: number;
  tickY: number;
  rateY: number | null;
  today: boolean;
  tick: string;
  tooltip: string;
  aria: string;
}

const maxAnswered = computed(() =>
  props.points.reduce((max, point) => Math.max(max, point.answered), 0),
);

const slotWidth = computed(() => {
  const count = Math.max(1, props.points.length);
  return (WIDTH - LEFT - RIGHT) / count;
});

const columns = computed<TrendColumn[]>(() => {
  const max = maxAnswered.value;
  return props.points.map((point, index) => {
    const parsed = new Date(`${point.date}T00:00:00Z`);
    const day = Number.isNaN(parsed.getTime()) ? 0 : parsed.getUTCDay();
    const weekday = WEEKDAYS[day] ?? "";
    const weekdayShort = WEEKDAY_SHORTS[day] ?? "";
    const center = LEFT + slotWidth.value * (index + 0.5);
    const barHeight =
      max > 0 && point.answered > 0
        ? Math.max(4, Math.round((point.answered / max) * BAR_MAX))
        : 0;
    const rateY =
      point.correct_rate === null
        ? null
        : Math.round((BASELINE - point.correct_rate * (BASELINE - RATE_TOP)) * 10) / 10;
    const rateText =
      point.correct_rate === null ? "—" : `${Math.round(point.correct_rate * 100)}%`;
    const tooltip =
      point.answered > 0
        ? `${weekday} · ${point.answered} 题 · ${rateText}`
        : `${weekday} · 未作答`;
    const aria =
      point.answered > 0
        ? `${weekday}，作答 ${point.answered} 题，正确率 ${rateText}`
        : `${weekday}，未作答`;
    return {
      point,
      center,
      barX: center - BAR_WIDTH / 2,
      barY: BASELINE - barHeight,
      barHeight,
      valueY: BASELINE - barHeight - 5,
      tickY: BASELINE + 20,
      rateY,
      today: point.date === props.windowEnd,
      tick: point.date === props.windowEnd ? "今天" : weekdayShort,
      tooltip,
      aria,
    };
  });
});

// 正确率折线按连续有作答的日期分段，避免跨过未作答日直连。
const rateSegments = computed<TrendColumn[][]>(() => {
  const segments: TrendColumn[][] = [];
  let current: TrendColumn[] = [];
  for (const column of columns.value) {
    if (column.rateY === null) {
      if (current.length > 1) segments.push(current);
      current = [];
      continue;
    }
    current.push(column);
  }
  if (current.length > 1) segments.push(current);
  return segments;
});

const rateDots = computed(() => columns.value.filter((column) => column.rateY !== null));

function segmentPoints(segment: TrendColumn[]): string {
  return segment.map((column) => `${column.center},${column.rateY ?? 0}`).join(" ");
}

const totalAnswered = computed(() =>
  props.points.reduce((sum, point) => sum + point.answered, 0),
);
const totalCorrect = computed(() =>
  props.points.reduce((sum, point) => sum + point.correct, 0),
);

const summaryLabel = computed(() => {
  if (totalAnswered.value <= 0) return "近 7 天作答与正确率：暂无作答记录";
  const rate = Math.round((totalCorrect.value / totalAnswered.value) * 100);
  return `近 7 天作答与正确率：作答 ${totalAnswered.value} 题，正确率 ${rate}%`;
});

const hitsStyle = computed(() => ({
  gridTemplateColumns: `repeat(${Math.max(1, columns.value.length)}, minmax(0, 1fr))`,
}));
</script>

<template>
  <div class="home-week-trend">
    <svg
      class="home-week-trend__svg"
      :viewBox="`0 0 ${WIDTH} ${HEIGHT}`"
      role="img"
      :aria-label="summaryLabel"
    >
      <line
        class="home-week-trend__axis-line"
        :x1="LEFT"
        :x2="WIDTH - RIGHT"
        :y1="BASELINE"
        :y2="BASELINE"
      />
      <g v-for="column in columns" :key="column.point.date">
        <rect
          v-if="column.barHeight > 0"
          class="home-week-trend__bar-mark"
          :class="{ 'is-today': column.today }"
          :x="column.barX"
          :y="column.barY"
          :width="BAR_WIDTH"
          :height="column.barHeight"
          rx="3"
        />
        <text
          v-if="column.point.answered > 0"
          class="home-week-trend__value-label"
          :class="{ 'is-today': column.today }"
          :x="column.center"
          :y="column.valueY"
          text-anchor="middle"
        >{{ column.point.answered }}</text>
        <text
          class="home-week-trend__day-label"
          :class="{ 'is-today': column.today }"
          :x="column.center"
          :y="column.tickY"
          text-anchor="middle"
        >{{ column.tick }}</text>
      </g>
      <polyline
        v-for="(segment, index) in rateSegments"
        :key="`segment-${index}`"
        class="home-week-trend__rate-line"
        :points="segmentPoints(segment)"
      />
      <circle
        v-for="column in rateDots"
        :key="`dot-${column.point.date}`"
        class="home-week-trend__rate-dot"
        :cx="column.center"
        :cy="column.rateY ?? 0"
        r="3.4"
      />
    </svg>
    <div class="home-week-trend__hits" :style="hitsStyle">
      <span
        v-for="column in columns"
        :key="`hit-${column.point.date}`"
        class="home-week-trend__hit"
        tabindex="0"
        :aria-label="column.aria"
      >
        <em class="home-week-trend__tip" aria-hidden="true">{{ column.tooltip }}</em>
      </span>
    </div>
  </div>
</template>
