<script setup lang="ts">
import type { ReviewAction, ReviewQuestion, ReviewQueueKind } from "@/api/review";

defineProps<{
  question: ReviewQuestion;
  queue: ReviewQueueKind;
  mutating: boolean;
  error: string;
  notice: string;
}>();

const emit = defineEmits<{
  close: [];
  edit: [];
  suspend: [];
  action: [action: ReviewAction];
}>();

const difficultyLabels = { basic: "基础", intermediate: "提高", advanced: "进阶" } as const;
const bloomLabels = { remember: "记忆", understand: "理解", apply: "应用", analyze: "分析" } as const;
</script>

<template>
  <aside class="review-detail" aria-label="题目审核详情">
    <header class="workspace-section-heading">
      <div>
        <p class="section-label">
          {{
            question.status === "auto_passed"
              ? "待公共化详情"
              : question.status === "suspended"
                ? "复核池详情"
                : "公共题目详情"
          }}
        </p>
        <h2>{{ question.subject.name }} · v{{ question.version }}</h2>
      </div>
      <button class="quiet-button" type="button" @click="emit('close')">关闭</button>
    </header>
    <p v-if="question.status === 'suspended'" class="review-origin-note">
      {{
        question.previous_status === "active"
          ? "将恢复为：公共可用"
          : "将恢复为：个人可用"
      }}
    </p>
    <div class="review-detail-body">
      <h3>{{ question.stem }}</h3>
      <ol class="ready-question__options">
        <li v-for="option in question.options" :key="option.key" class="ready-question__option">
          <span>{{ option.key }}</span><p>{{ option.text }}</p>
        </li>
      </ol>
      <dl class="review-facts">
        <div><dt>正确答案</dt><dd>{{ question.answer.correct_keys.join("、") }}</dd></div>
        <div><dt>解析</dt><dd>{{ question.analysis }}</dd></div>
        <div><dt>错因提示</dt><dd>{{ question.error_cause_hint || "—" }}</dd></div>
        <div><dt>难度 / 层次</dt><dd>{{ difficultyLabels[question.difficulty] }} · {{ bloomLabels[question.bloom_level] }}</dd></div>
        <div><dt>质量分</dt><dd>{{ question.quality_score?.toFixed(2) ?? "—" }}</dd></div>
        <div><dt>来源模型</dt><dd>{{ question.source_model ?? "—" }}</dd></div>
      </dl>
    </div>
    <p v-if="notice" class="review-notice" role="status">{{ notice }}</p>
    <p v-if="error" class="form-notice" role="alert">{{ error }}</p>
    <footer class="review-actions">
      <template v-if="question.status === 'auto_passed'">
        <button class="primary-action" data-action="publish" type="button" :disabled="mutating" @click="emit('action', 'publish')">公共化</button>
        <button class="secondary-action" data-action="edit" type="button" :disabled="mutating" @click="emit('edit')">修改后公共化</button>
        <button class="quiet-button quiet-button--danger" data-action="reject" type="button" :disabled="mutating" @click="emit('action', 'reject')">驳回</button>
        <button class="quiet-button" data-action="suspend" type="button" :disabled="mutating" @click="emit('suspend')">主动停用</button>
      </template>
      <template v-else-if="question.status === 'suspended'">
        <button class="primary-action" data-action="restore" type="button" :disabled="mutating" @click="emit('action', 'restore')">恢复原态</button>
        <button class="secondary-action" data-action="edit" type="button" :disabled="mutating" @click="emit('edit')">修改后恢复</button>
        <button class="quiet-button quiet-button--danger" data-action="discard" type="button" :disabled="mutating" @click="emit('action', 'discard')">废弃</button>
      </template>
      <button
        v-else-if="question.status === 'active'"
        class="secondary-action"
        data-action="suspend"
        type="button"
        :disabled="mutating"
        @click="emit('suspend')"
      >
        主动停用
      </button>
    </footer>
  </aside>
</template>
