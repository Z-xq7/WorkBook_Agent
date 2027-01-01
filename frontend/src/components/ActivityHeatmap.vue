<script setup lang="ts">
import { computed } from "vue";

import type { LearningActivityDay } from "@/api/mastery";

const props = withDefaults(
  defineProps<{
    days: LearningActivityDay[];
    weeks?: number;
    label?: string;
  }>(),
  { weeks: 0, label: "每日作答热力图" },
);

interface HeatCell {
  date: string;
  answered: number;
}

interface MonthLabel {
  key: string;
  column: number;
  text: string;
}

const WEEKDAY_LABELS = ["一", "", "三", "", "五", "", ""];

function jsDayOf(date: string): number {
  const [year, month, day] = date.split("-").map(Number);
  const value = new Date(Date.UTC(year ?? 1970, (month ?? 1) - 1, day ?? 1));
  return value.getUTCDay();
}

/** 周一为一周起点：返回 0（周一）到 6（周日）。 */
function mondayIndex(date: string): number {
  return (jsDayOf(date) + 6) % 7;
}

const visibleDays = computed<LearningActivityDay[]>(() => {
  const all = props.days;
  if (props.weeks <= 0) return all;
  const limit = props.weeks * 7;
  return all.length > limit ? all.slice(all.length - limit) : all;
});

const columns = computed<(HeatCell | null)[][]>(() => {
  const days = visibleDays.value;
  if (days.length === 0) return [];
  const cells: (HeatCell | null)[] = days.map((day) => ({
    date: day.date,
    answered: day.answered,
  }));
  const lead = mondayIndex(days[0]!.date);
  for (let index = 0; index < lead; index += 1) cells.unshift(null);
  while (cells.length % 7 !== 0) cells.push(null);
  const result: (HeatCell | null)[][] = [];
  for (let index = 0; index < cells.length; index += 7) {
    result.push(cells.slice(index, index + 7));
  }
  return result;
});

const monthLabels = computed<MonthLabel[]>(() => {
  const labels: MonthLabel[] = [];
  let previous = "";
  columns.value.forEach((column, columnIndex) => {
    const cell = column.find((item) => item !== null) ?? null;
    if (!cell) return;
    const month = cell.date.slice(0, 7);
    if (month === previous) return;
    previous = month;
    labels.push({
      key: month,
      column: columnIndex,
      text: `${Number(cell.date.slice(5, 7))}月`,
    });
  });
  return labels;
});

const activeDays = computed(
  () => visibleDays.value.filter((day) => day.answered > 0).length,
);
const totalAnswered = computed(() =>
  visibleDays.value.reduce((sum, day) => sum + day.answered, 0),
);

function level(answered: number): number {
  if (answered <= 0) return 0;
  if (answered <= 4) return 1;
  if (answered <= 9) return 2;
  if (answered <= 19) return 3;
  return 4;
}

function cellTitle(cell: HeatCell): string {
  return `${cell.date} · 作答 ${cell.answered} 题`;
}

const summaryLabel = computed(
  () =>
    `${props.label}：共作答 ${totalAnswered.value} 题，作答 ${activeDays.value} 天`,
);
</script>

<template>
  <div class="activity-heatmap" role="img" :aria-label="summaryLabel">
    <div class="activity-heatmap__scroll">
      <div
        class="activity-heatmap__months"
        :style="{ gridTemplateColumns: `repeat(${columns.length}, var(--hm-cell))` }"
        aria-hidden="true"
      >
        <span
          v-for="item in monthLabels"
          :key="item.key"
          class="activity-heatmap__month"
          :style="{ gridColumn: item.column + 1 }"
        >{{ item.text }}</span>
      </div>
      <div class="activity-heatmap__body">
        <div class="activity-heatmap__weekdays" aria-hidden="true">
          <span v-for="(label, index) in WEEKDAY_LABELS" :key="index">{{ label }}</span>
        </div>
        <div class="activity-heatmap__columns">
          <div
            v-for="(column, columnIndex) in columns"
            :key="columnIndex"
            class="activity-heatmap__column"
          >
            <template v-for="(cell, rowIndex) in column" :key="rowIndex">
              <span
                v-if="cell"
                class="activity-heatmap__cell"
                :class="`activity-heatmap__cell--level-${level(cell.answered)}`"
                :data-date="cell.date"
                :data-answered="cell.answered"
                :title="cellTitle(cell)"
              ></span>
              <span
                v-else
                class="activity-heatmap__cell activity-heatmap__cell--blank"
                aria-hidden="true"
              ></span>
            </template>
          </div>
        </div>
      </div>
    </div>
    <div class="activity-heatmap__foot" aria-hidden="true">
      <span class="activity-heatmap__legend">
        <span>少</span>
        <i class="activity-heatmap__cell activity-heatmap__cell--level-0"></i>
        <i class="activity-heatmap__cell activity-heatmap__cell--level-1"></i>
        <i class="activity-heatmap__cell activity-heatmap__cell--level-2"></i>
        <i class="activity-heatmap__cell activity-heatmap__cell--level-3"></i>
        <i class="activity-heatmap__cell activity-heatmap__cell--level-4"></i>
        <span>多</span>
      </span>
    </div>
  </div>
</template>
