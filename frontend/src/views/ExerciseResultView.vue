<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute } from "vue-router";

import { getExerciseResult, type ExerciseResult } from "@/api/exercises";

const route = useRoute();
const result = ref<ExerciseResult | null>(null);
const error = ref("");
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
      <section class="kb-card result-summary"><strong>{{ result.correct_count }} / {{ result.total }}</strong><span>正确题数</span><RouterLink class="secondary-action" to="/history">返回练习记录</RouterLink></section>
      <article v-for="item in result.items" :key="item.item_id" class="kb-card result-item" :class="{ 'result-item--wrong': !item.is_correct }">
        <header><span class="tag" :class="item.is_correct ? 'green' : 'red'">{{ item.is_correct ? "回答正确" : "回答错误" }}</span><span>第 {{ item.seq }} 题</span></header>
        <h2>{{ item.stem }}</h2>
        <p>你的答案：{{ item.submitted_answer.keys.join("、") || item.submitted_answer.blanks.join("、") || (item.submitted_answer.judge_value ?? "未作答") }}</p>
        <p>正确答案：{{ item.correct_answer.correct_keys ?? item.correct_answer.judge_value ?? item.correct_answer.blank_answers }}</p>
        <p>解析：{{ item.analysis }}</p>
        <small>耗时 {{ item.duration_ms ? `${Math.round(item.duration_ms / 1000)} 秒` : "未记录" }}</small>
      </article>
    </template>
  </section>
</template>
