<script setup lang="ts">
import { computed, ref } from "vue";
import { RouterLink } from "vue-router";
import type { ExerciseDetail } from "@/api/generation";

const props = defineProps<{
  exercise: ExerciseDetail | null;
}>();

const collapsed = ref(false);
const totalCount = computed(() => props.exercise?.items.length ?? 0);
const typeSummary = computed(() => {
  const counts = new Map<string, number>();
  for (const item of props.exercise?.items ?? []) {
    const label = typeLabels[item.type] ?? item.type;
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  return [...counts.entries()]
    .map(([label, count]) => `${label} ${count}`)
    .join(" · ");
});

const difficultyLabels = {
  basic: "基础",
  intermediate: "提高",
  advanced: "进阶",
} as const;

const bloomLabels = {
  remember: "记忆",
  understand: "理解",
  apply: "应用",
  analyze: "分析",
} as const;

const typeLabels: Record<string, string> = {
  single_choice: "单选题",
  multiple_choice: "多选题",
  judge: "判断题",
  fill_blank: "填空题",
  code_fill: "代码填空题",
  short_answer: "简答题",
  coding: "代码编写题",
};
</script>

<template>
  <section
    id="ready-questions"
    class="generation-card ready-question-card"
    aria-labelledby="ready-questions-title"
  >
    <header class="workspace-section-heading">
      <div>
        <p class="section-label">已就绪题目</p>
        <h2 id="ready-questions-title">通过校验的个人练习</h2>
      </div>
      <span class="kb-count">已就绪 {{ totalCount }} 题</span>
    </header>

    <div v-if="totalCount > 0" class="ready-question-summary">
      <span class="ready-question-summary__types">{{ typeSummary }}</span>
      <button
        class="text-button ready-question-toggle"
        type="button"
        :aria-expanded="!collapsed"
        aria-controls="ready-question-list"
        @click="collapsed = !collapsed"
      >
        {{ collapsed ? `展开全部 ${totalCount} 题` : "收起题目" }}
      </button>
    </div>

    <div v-if="!exercise || exercise.items.length === 0" class="generation-ready-empty">
      <strong>题目通过校验后会出现在这里</strong>
    </div>

    <div v-show="!collapsed" v-else id="ready-question-list" class="ready-question-list">
      <article
        v-for="item in exercise.items"
        :key="item.id"
        class="ready-question"
      >
        <header class="ready-question__head">
          <span class="ready-question__number">第 {{ item.seq }} 题</span>
          <div class="ready-question__tags">
            <span class="tag">{{ typeLabels[item.type] ?? item.type }}</span>
            <span
              v-if="['short_answer', 'coding'].includes(item.type)"
              class="tag amber"
            >AI 参考评分</span>
            <span class="tag">{{ difficultyLabels[item.difficulty] }}</span>
            <span class="tag sky">{{ bloomLabels[item.bloom_level] }}</span>
          </div>
        </header>
        <h3>{{ item.stem }}</h3>
        <ol v-if="item.options.length" class="ready-question__options">
          <li
            v-for="option in item.options"
            :key="option.key"
            class="ready-question__option"
          >
            <span>{{ option.key }}</span>
            <p>{{ option.text }}</p>
          </li>
        </ol>
        <div
          v-else-if="item.type === 'fill_blank' || item.type === 'code_fill'"
          class="ready-question__blank-note"
        >
          <strong>共 {{ item.blank_count ?? 1 }} 空</strong>
        </div>
        <footer class="ready-question__foot">
          <span>{{ item.disclaimer }}</span>
        </footer>
      </article>
    </div>

    <div v-if="exercise?.status === 'ongoing'" class="result-action-bar">
      <span class="result-action-bar__meta">共 {{ totalCount }} 题·已通过校验</span>
      <RouterLink class="primary-action" :to="`/exercises/${exercise.id}`">开始作答</RouterLink>
    </div>
  </section>
</template>
