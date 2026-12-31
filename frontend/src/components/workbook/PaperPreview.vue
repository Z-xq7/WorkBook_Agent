<script setup lang="ts">
import { computed } from "vue";

import type { PaperPreviewCount } from "./paperPreview";

/** 使用语境：自动组卷待预览、手动编排待选题、预置卷详情只展示真实结果。 */
export type PaperPreviewContext = "auto" | "manual" | "detail";

const props = withDefaults(
  defineProps<{
    subjectName: string;
    paperKind: string;
    count: number;
    targetCount?: number | null;
    typeBreakdown: PaperPreviewCount[];
    difficultyBreakdown: PaperPreviewCount[];
    strategyLabel: string;
    scopeLabel: string;
    title?: string;
    statusLabel?: string;
    statusTone?: "neutral" | "success" | "warning";
    context?: PaperPreviewContext;
    loading?: boolean;
  }>(),
  {
    targetCount: null,
    title: "",
    statusLabel: "",
    statusTone: "neutral",
    context: "auto",
    loading: false,
  },
);

const emptyHeader = computed(() => {
  if (props.context === "manual") return "待选题";
  if (props.context === "auto") return "待预览";
  return "0 题";
});
/** 未配置时的占位提示只出现一次，避免题型与难度两处重复。 */
const emptyHint = computed(() => {
  if (props.context === "manual") return "加入题目后显示真实配比";
  if (props.context === "auto") return "预览后显示真实配比";
  return "";
});

const totalCount = computed(() => Math.max(0, props.count));
const typeTotal = computed(() =>
  props.typeBreakdown.reduce((sum, item) => sum + item.count, 0),
);
const difficultyTotal = computed(() =>
  props.difficultyBreakdown.reduce((sum, item) => sum + item.count, 0),
);

function widthFor(count: number, total: number): string {
  if (total <= 0) return "0%";
  return `${Math.round((count / total) * 100)}%`;
}
</script>

<template>
  <section
    class="paper-preview"
    aria-label="卷面预览"
    :aria-labelledby="title ? 'paper-preview-title' : undefined"
  >
    <div class="paper-preview__sheet">
      <header class="paper-preview__head">
        <div>
          <span>{{ paperKind }}</span>
          <h2 v-if="title" id="paper-preview-title">{{ title }}</h2>
          <strong v-else>{{ subjectName }}</strong>
        </div>
        <span
          v-if="statusLabel"
          class="paper-preview__status"
          :class="`paper-preview__status--${statusTone}`"
        >
          {{ statusLabel }}
        </span>
      </header>

      <div v-if="loading" class="paper-preview__skeleton" role="status" aria-label="正在生成卷面预览">
        <span class="paper-preview__skeleton-block paper-preview__skeleton-block--count"></span>
        <span class="paper-preview__skeleton-block"></span>
        <span class="paper-preview__skeleton-block paper-preview__skeleton-block--short"></span>
        <span class="paper-preview__skeleton-block paper-preview__skeleton-block--tall"></span>
      </div>
      <template v-else>
      <div class="paper-preview__count">
        <span>卷面题量</span>
        <strong>
          {{ totalCount }}
          <small v-if="targetCount !== null">/ {{ targetCount }} 题</small>
          <small v-else>题</small>
        </strong>
      </div>

      <div class="paper-preview__section">
        <header>
          <h3>题型配比</h3>
          <span>{{ typeTotal > 0 ? `${typeTotal} 题` : emptyHeader }}</span>
        </header>
        <template v-if="typeTotal > 0">
          <div class="paper-preview__stack" aria-hidden="true">
            <i
              v-for="(item, index) in typeBreakdown.filter((row) => row.count > 0)"
              :key="item.label"
              :class="`paper-preview__tone-${(index % 4) + 1}`"
              :style="{ width: widthFor(item.count, typeTotal) }"
            ></i>
          </div>
          <ul class="paper-preview__breakdown">
            <li
              v-for="(item, index) in typeBreakdown.filter((row) => row.count > 0)"
              :key="item.label"
            >
              <i
                :class="`paper-preview__tone-${(index % 4) + 1}`"
                aria-hidden="true"
              ></i>
              <span>{{ item.label }}</span>
              <strong>{{ item.count }}</strong>
            </li>
          </ul>
        </template>
        <p v-else-if="emptyHint" class="paper-preview__empty">{{ emptyHint }}</p>
      </div>

      <div class="paper-preview__section">
        <header>
          <h3>难度配比</h3>
          <span>{{ difficultyTotal > 0 ? `${difficultyTotal} 题` : emptyHeader }}</span>
        </header>
        <div
          v-if="difficultyTotal > 0"
          class="paper-preview__difficulty"
        >
          <div
            v-for="item in difficultyBreakdown"
            :key="item.label"
            class="paper-preview__difficulty-item"
          >
            <span>{{ item.label }}</span>
            <i aria-hidden="true">
              <b :style="{ width: widthFor(item.count, difficultyTotal) }"></b>
            </i>
            <strong>{{ item.count }}</strong>
          </div>
        </div>
      </div>

      <dl class="paper-preview__facts">
        <div>
          <dt>策略</dt>
          <dd>{{ strategyLabel }}</dd>
        </div>
        <div>
          <dt>范围</dt>
          <dd :title="scopeLabel">{{ scopeLabel }}</dd>
        </div>
      </dl>
      </template>
    </div>
  </section>
</template>
