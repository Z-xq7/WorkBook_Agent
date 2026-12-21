<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute } from "vue-router";

import { getExerciseResult, type ExerciseResult } from "@/api/exercises";
import AttributionPanel from "@/components/attribution/AttributionPanel.vue";

const route = useRoute();
const result = ref<ExerciseResult | null>(null);
const error = ref("");
function formatSubmitted(answer: ExerciseResult["items"][number]["submitted_answer"]): string {
  if (answer.keys.length) return answer.keys.join("、");
  if (answer.blanks.some((value) => value.trim())) return answer.blanks.join("、");
  if (answer.judge_value !== null) return answer.judge_value ? "正确" : "错误";
  if (answer.text?.trim()) return answer.text;
  return "未作答";
}

function formatCorrect(answer: Record<string, unknown>): string {
  if (Array.isArray(answer.correct_keys)) return answer.correct_keys.join("、");
  if (typeof answer.judge_value === "boolean") return answer.judge_value ? "正确" : "错误";
  if (Array.isArray(answer.blank_answers)) {
    return answer.blank_answers
      .map((group) => (Array.isArray(group) ? group.join(" / ") : String(group)))
      .join("；");
  }
  return "—";
}

function formatTime(value: string): string {
  return new Date(value).toLocaleString("zh-CN");
}
onMounted(async () => {
  try { result.value = await getExerciseResult(String(route.params.id)); }
  catch { error.value = "结果加载失败"; }
});
</script>

<template>
  <section class="exercise-workspace">
    <p class="section-label">练习结果</p><h1>作答结果</h1>
    <p v-if="error" class="form-notice" role="alert">{{ error }}</p>
    <template v-if="result">
      <section class="kb-card result-summary">
        <strong>{{ result.correct_count }} / {{ result.total }}</strong>
        <div><span>正确题数 · 共 {{ result.total }} 题</span><small>开始 {{ formatTime(result.started_at) }} · 提交 {{ formatTime(result.submitted_at) }}</small></div>
        <RouterLink class="secondary-action" to="/history">返回练习记录</RouterLink>
      </section>
      <section v-if="result.mastery_changes?.length" class="kb-card mastery-changes">
        <h2>本次掌握度变化</h2>
        <p v-for="change in result.mastery_changes" :key="`${change.knowledge_point_id}-${change.bloom_level}-${change.before_value}`">
          {{ change.knowledge_point_name }} · {{ change.bloom_level }}：{{ Math.round(change.before_value * 100) }}% → {{ Math.round(change.after_value * 100) }}%
        </p>
      </section>
      <article v-for="item in result.items" :key="item.item_id" class="kb-card result-item" :class="{ 'result-item--wrong': !item.is_correct }">
        <header><span class="tag" :class="item.is_correct ? 'green' : 'red'">{{ item.is_correct ? "回答正确" : "回答错误" }}</span><span>第 {{ item.seq }} 题 · 得分 {{ item.score.toFixed(2) }}</span></header>
        <h2>{{ item.stem }}</h2>
        <ol class="ready-question__options"><li v-for="option in item.options" :key="option.key" class="ready-question__option"><span>{{ option.key }}</span><p>{{ option.text }}</p></li></ol>
        <p>你的答案：{{ formatSubmitted(item.submitted_answer) }}</p>
        <p>正确答案：{{ formatCorrect(item.correct_answer) }}</p>
        <p>解析：{{ item.analysis }}</p>
        <p>错因提示：{{ item.error_cause_hint || "—" }}</p>
        <AttributionPanel :attribution="item.attribution" />
        <small>耗时 {{ item.duration_ms ? `${Math.round(item.duration_ms / 1000)} 秒` : "未记录" }}</small>
      </article>
    </template>
  </section>
</template>
