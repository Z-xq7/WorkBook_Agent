<script setup lang="ts">
import { computed } from "vue";

import type {
  AttributionConclusion,
  AttributionResult,
} from "@/api/attribution";
import { bloomLabel } from "@/utils/displayLabels";
import ConceptHint from "@/components/ConceptHint.vue";

const props = withDefaults(
  defineProps<{
    attribution: AttributionResult | null;
    allowDiagnose?: boolean;
    diagnosing?: boolean;
    error?: string;
  }>(),
  {
    allowDiagnose: false,
    diagnosing: false,
    error: "",
  },
);
const emit = defineEmits<{
  diagnose: [];
}>();

const conclusionLabels: Record<AttributionConclusion, string> = {
  prerequisite_weak: "疑似前驱薄弱",
  self_weak: "当前考点薄弱",
  insufficient_data: "证据不足",
  not_triggered: "无需触发归因",
};

const label = computed(() =>
  props.attribution
    ? conclusionLabels[props.attribution.conclusion]
    : "尚未诊断",
);
const thresholds = computed(() =>
  props.attribution
    ? props.attribution.thresholds
    : { intervention: 0.6, attribution: 0.4 },
);

function percent(value: number | null): string {
  return value === null ? "暂无" : `${Math.round(value * 100)}%`;
}
</script>

<template>
  <section
    class="attribution-panel"
    :class="attribution ? `attribution-panel--${attribution.conclusion}` : ''"
    aria-label="错因诊断"
  >
    <ConceptHint
      name="attribution"
      text="错因归因：答错后系统会判断卡在哪个考点或前驱知识点，用于之后的出题与推荐。"
    />
    <header class="attribution-panel__head">
      <div>
        <p class="section-label">错因诊断</p>
        <h3>{{ label }}</h3>
      </div>
      <button
        v-if="allowDiagnose && !attribution"
        class="secondary-action"
        type="button"
        :disabled="diagnosing"
        @click="emit('diagnose')"
      >
        {{ diagnosing ? "正在诊断…" : "立即诊断" }}
      </button>
    </header>

    <p class="attribution-thresholds">
      干预阈值 {{ percent(thresholds.intervention) }} · 归因阈值
      {{ percent(thresholds.attribution) }}
    </p>
    <p v-if="attribution" class="attribution-reason">{{ attribution.reason }}</p>
    <p v-else class="helper-copy">尚无历史诊断结果，可基于当前学习数据立即诊断。</p>

    <p v-if="error" class="form-notice" role="alert">{{ error }}</p>

    <details v-if="attribution?.evidence.length" class="attribution-evidence">
      <summary>查看归因证据</summary>
      <ul>
        <li
          v-for="item in attribution.evidence"
          :key="`${item.role}-${item.kp_id}`"
        >
          <div>
            <strong>{{ item.kp_name }}</strong>
            <span class="tag">
              {{ item.role === "current" ? "当前考点" : "前驱考点" }}
            </span>
            <span class="tag sky">
              {{ bloomLabel(item.bloom_level) }}
            </span>
          </div>
          <p>
            掌握度 {{ percent(item.mastery) }}
            <template v-if="item.mastery_degraded"> · 降级汇总</template>
            · 近期正确率 {{ percent(item.recent_accuracy) }}（{{
              item.recent_sample_count
            }} 次）
            <template v-if="item.relation_strength !== null">
              · 关系强度 {{ percent(item.relation_strength) }}
            </template>
          </p>
        </li>
      </ul>
    </details>
  </section>
</template>
