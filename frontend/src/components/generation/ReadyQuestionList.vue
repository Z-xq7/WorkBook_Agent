<script setup lang="ts">
import { RouterLink } from "vue-router";
import type { ExerciseDetail } from "@/api/generation";

defineProps<{
  exercise: ExerciseDetail | null;
}>();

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
      <span class="kb-count">已就绪 {{ exercise?.items.length ?? 0 }} 题</span>
      <RouterLink v-if="exercise?.status === 'ongoing'" class="primary-action" :to="`/exercises/${exercise.id}`">开始作答</RouterLink>
    </header>

    <div v-if="!exercise || exercise.items.length === 0" class="generation-ready-empty">
      <strong>题目通过校验后会出现在这里</strong>
      <span>每道题独立校验和保存，首题完成即可先查看。</span>
    </div>

    <div v-else class="ready-question-list">
      <article
        v-for="item in exercise.items"
        :key="item.id"
        class="ready-question"
      >
        <header class="ready-question__head">
          <span class="ready-question__number">第 {{ item.seq }} 题</span>
          <div class="ready-question__tags">
            <span class="tag">{{ typeLabels[item.type] ?? item.type }}</span>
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
          <span>进入作答后填写，提交前不显示标准答案</span>
        </div>
        <p
          v-else-if="item.type === 'short_answer' || item.type === 'coding'"
          class="helper-copy"
        >
          参考评分题：提交后由 AI 给出参考评分，代码编写题不执行代码。
        </p>
        <footer class="ready-question__foot">
          <span>{{ item.disclaimer }}</span>
          <span>答案与解析将在提交作答后显示</span>
        </footer>
      </article>
    </div>
  </section>
</template>
