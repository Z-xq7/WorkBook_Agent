<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";

import type { LearningActivityDay } from "@/api/mastery";

const props = withDefaults(
  defineProps<{
    days: LearningActivityDay[];
    weeks?: number;
    label?: string;
  }>(),
  { weeks: 0, label: "每日作答热力图" },
);

const emit = defineEmits<{
  (event: "select", date: string): void;
}>();

interface HeatCell {
  date: string;
  answered: number;
  correctRate: number | null;
}

interface MonthLabel {
  key: string;
  column: number;
  text: string;
}

interface TooltipState {
  text: string;
  left: number;
  top: number;
}

const WEEKDAY_LABELS = ["一", "", "三", "", "五", "", ""];
const TOOLTIP_HALF_WIDTH = 110;
const KEY_STEP: Record<string, number> = {
  ArrowLeft: -7,
  ArrowRight: 7,
  ArrowUp: -1,
  ArrowDown: 1,
};

function jsDayOf(date: string): number {
  const [year, month, day] = date.split("-").map(Number);
  const value = new Date(Date.UTC(year ?? 1970, (month ?? 1) - 1, day ?? 1));
  return value.getUTCDay();
}

/** 周一为一周起点：返回 0（周一）到 6（周日）。 */
function mondayIndex(date: string): number {
  return (jsDayOf(date) + 6) % 7;
}

function shiftDate(date: string, days: number): string {
  const [year, month, day] = date.split("-").map(Number);
  const value = new Date(
    Date.UTC(year ?? 1970, (month ?? 1) - 1, (day ?? 1) + days),
  );
  return value.toISOString().slice(0, 10);
}

function weekStart(date: string): string {
  return shiftDate(date, -mondayIndex(date));
}

function monthDayText(date: string): string {
  const month = Number(date.slice(5, 7));
  const day = Number(date.slice(8, 10));
  return `${month} 月 ${day} 日`;
}

function rateText(rate: number | null): string {
  return rate === null ? "—" : `${Math.round(rate * 100)}%`;
}

const rootRef = ref<HTMLElement | null>(null);
const activeDate = ref("");
const tooltip = ref<TooltipState | null>(null);

const visibleDays = computed<LearningActivityDay[]>(() => {
  const all = props.days;
  if (props.weeks <= 0 || all.length === 0) return all;
  // 以最后一天所在周的周一为末列、向前取整 weeks 列，保证列数不超过 weeks 且末列不被裁掉。
  const last = all[all.length - 1]!;
  const firstDate = shiftDate(weekStart(last.date), -(props.weeks - 1) * 7);
  const days = all.filter((day) => day.date >= firstDate);
  return days.length > 0 ? days : all.slice(-1);
});

const columns = computed<(HeatCell | null)[][]>(() => {
  const days = visibleDays.value;
  if (days.length === 0) return [];
  const cells: (HeatCell | null)[] = days.map((day) => ({
    date: day.date,
    answered: day.answered,
    correctRate: day.correct_rate,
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

watch(
  visibleDays,
  (days) => {
    if (!days.some((day) => day.date === activeDate.value)) {
      activeDate.value = days[days.length - 1]?.date ?? "";
    }
  },
  { immediate: true },
);

function level(answered: number): number {
  if (answered <= 0) return 0;
  if (answered <= 4) return 1;
  if (answered <= 9) return 2;
  if (answered <= 19) return 3;
  return 4;
}

function tooltipText(cell: HeatCell): string {
  const dateText = monthDayText(cell.date);
  if (cell.answered <= 0) return `${dateText} · 未作答`;
  return `${dateText} · 作答 ${cell.answered} 题 · 正确率 ${rateText(cell.correctRate)}`;
}

function cellDescription(cell: HeatCell): string {
  const dateText = monthDayText(cell.date);
  if (cell.answered <= 0) return `${dateText}，未作答`;
  return `${dateText}，作答 ${cell.answered} 题，正确率 ${rateText(cell.correctRate)}`;
}

function showTooltip(event: Event, cell: HeatCell): void {
  const element = event.currentTarget as HTMLElement | null;
  const root = rootRef.value;
  if (!element || !root) return;
  const rootRect = root.getBoundingClientRect();
  const cellRect = element.getBoundingClientRect();
  const rawLeft = cellRect.left - rootRect.left + cellRect.width / 2;
  const left =
    rootRect.width > TOOLTIP_HALF_WIDTH * 2
      ? Math.min(
          Math.max(rawLeft, TOOLTIP_HALF_WIDTH),
          rootRect.width - TOOLTIP_HALF_WIDTH,
        )
      : rawLeft;
  tooltip.value = {
    text: tooltipText(cell),
    left,
    top: cellRect.top - rootRect.top - 8,
  };
}

function hideTooltip(): void {
  tooltip.value = null;
}

function focusCell(event: FocusEvent, cell: HeatCell): void {
  activeDate.value = cell.date;
  showTooltip(event, cell);
}

function handleKeydown(event: KeyboardEvent): void {
  const step = KEY_STEP[event.key];
  if (step === undefined) return;
  const days = visibleDays.value;
  if (days.length === 0) return;
  let index = days.findIndex((day) => day.date === activeDate.value);
  if (index < 0) index = days.length - 1;
  const nextIndex = Math.min(days.length - 1, Math.max(0, index + step));
  event.preventDefault();
  const nextDate = days[nextIndex]?.date;
  if (!nextDate || nextDate === activeDate.value) return;
  activeDate.value = nextDate;
  void nextTick(() => {
    rootRef.value
      ?.querySelector<HTMLElement>(`[data-date="${nextDate}"]`)
      ?.focus();
  });
}

const summaryLabel = computed(
  () =>
    `${props.label}：共作答 ${totalAnswered.value} 题，作答 ${activeDays.value} 天`,
);
</script>

<template>
  <div
    ref="rootRef"
    class="activity-heatmap"
    role="group"
    :aria-label="summaryLabel"
    @keydown="handleKeydown"
    @mouseleave="hideTooltip"
  >
    <div class="activity-heatmap__scroll" @scroll="hideTooltip">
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
              <button
                v-if="cell"
                type="button"
                class="activity-heatmap__cell"
                :class="[
                  `activity-heatmap__cell--level-${level(cell.answered)}`,
                  { 'is-active': cell.date === activeDate },
                ]"
                :data-date="cell.date"
                :data-answered="cell.answered"
                :data-correct-rate="cell.correctRate ?? ''"
                :tabindex="cell.date === activeDate ? 0 : -1"
                :aria-label="cellDescription(cell)"
                @click="emit('select', cell.date)"
                @mouseenter="showTooltip($event, cell)"
                @focus="focusCell($event, cell)"
                @blur="hideTooltip"
              ></button>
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
    <div
      v-if="tooltip"
      class="activity-heatmap__tooltip"
      role="tooltip"
      aria-hidden="true"
      :style="{ left: `${tooltip.left}px`, top: `${tooltip.top}px` }"
    >{{ tooltip.text }}</div>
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
