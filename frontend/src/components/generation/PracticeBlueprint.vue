<script setup lang="ts">
import { computed } from "vue";

import type { PracticeBlueprintSummary } from "./practiceBlueprint";

const props = defineProps<{
  blueprint: PracticeBlueprintSummary;
  creating: boolean;
  conflictTaskId: string | null;
}>();

const emit = defineEmits<{
  "view-existing": [];
}>();

const configuredTypes = computed(() =>
  props.blueprint.typeCounts.filter((item) => item.count > 0),
);

const pointPreview = computed(() => props.blueprint.selectedPointNames.slice(0, 3));

const countState = computed(() => {
  const total = props.blueprint.totalCount;
  if (total < 5) return "还差至少 5 题才能生成";
  if (total > 20) return "总题量超过 20 题";
  return "";
});
</script>

<template>
  <section
    class="generation-card practice-blueprint"
    aria-labelledby="practice-blueprint-title"
  >
    <header class="practice-blueprint__head">
      <div>
        <h2 id="practice-blueprint-title">练习蓝图</h2>
      </div>
      <span
        class="practice-blueprint__state"
        :class="{ 'is-ready': blueprint.ready }"
      >
        {{ blueprint.ready ? "可生成" : "待配置" }}
      </span>
    </header>

    <div class="practice-blueprint__sheet">
      <div class="practice-blueprint__course">
        <span>课程</span>
        <strong>{{ blueprint.subjectName || "尚未选择" }}</strong>
      </div>

      <div class="practice-blueprint__section">
        <div class="practice-blueprint__section-head">
          <span>考点范围</span>
          <strong>{{ blueprint.selectedPointNames.length }} 个</strong>
        </div>
        <div
          v-if="blueprint.selectedPointNames.length > 0"
          class="practice-blueprint__points"
        >
          <span
            v-for="(name, index) in pointPreview"
            :key="`${name}-${index}`"
          >{{ name }}</span>
          <span v-if="blueprint.selectedPointNames.length > pointPreview.length">
            +{{ blueprint.selectedPointNames.length - pointPreview.length }}
          </span>
        </div>
        <p v-else class="practice-blueprint__empty">从左侧选择章节或考点</p>
      </div>

      <div class="practice-blueprint__total">
        <div>
          <span>总题量</span>
          <strong>
            <Transition name="value-swap" mode="out-in">
              <span :key="blueprint.totalCount" class="value-swap__num">{{ blueprint.totalCount }}</span>
            </Transition>
            <small> / 20 题</small>
          </strong>
        </div>
        <i aria-hidden="true">
          <b :style="{ width: `${Math.min(100, (blueprint.totalCount / 20) * 100)}%` }"></b>
        </i>
      </div>

      <div class="practice-blueprint__section">
        <div class="practice-blueprint__section-head">
          <span>题型配比</span>
          <strong>{{ configuredTypes.length }} 类</strong>
        </div>
        <ul v-if="configuredTypes.length > 0" class="practice-blueprint__types">
          <li v-for="item in configuredTypes" :key="item.label">
            <span>{{ item.label }}</span>
            <i aria-hidden="true">
              <b
                :style="{
                  width: `${Math.round((item.count / Math.max(1, blueprint.totalCount)) * 100)}%`,
                }"
              ></b>
            </i>
            <strong>{{ item.count }}</strong>
          </li>
        </ul>
        <p v-else class="practice-blueprint__empty">尚未配置题型数量</p>
      </div>

      <dl class="practice-blueprint__facts">
        <div>
          <dt>难度</dt>
          <dd>{{ blueprint.difficultyLabel }}</dd>
        </div>
        <div v-if="blueprint.bloomLabels.length > 0">
          <dt>认知层次</dt>
          <dd>{{ blueprint.bloomLabels.join("、") }}</dd>
        </div>
      </dl>
    </div>

    <p v-if="countState" class="practice-blueprint__notice">{{ countState }}</p>
    <button
      v-if="conflictTaskId"
      class="secondary-action practice-blueprint__existing"
      type="button"
      data-testid="view-existing-task"
      @click="emit('view-existing')"
    >
      查看当前任务
    </button>
    <button
      class="primary-action practice-blueprint__submit"
      type="submit"
      form="generation-form"
      :disabled="!blueprint.ready || creating"
    >
      <span>{{ creating ? "正在创建…" : "确认配置并生成" }}</span>
      <svg
        v-if="!creating"
        viewBox="0 0 24 24"
        width="18"
        height="18"
        fill="none"
        stroke="currentColor"
        stroke-width="1.8"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="M5 12h14M14 7l5 5-5 5" />
      </svg>
    </button>
  </section>
</template>
