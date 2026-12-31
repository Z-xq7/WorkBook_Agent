<script setup lang="ts">
import { reactive } from "vue";

import type { AdminQuestionFeedbacks } from "@/api/feedback";
import type { ReviewAction, ReviewQuestion, ReviewQueueKind } from "@/api/review";
import QuestionStem from "@/components/QuestionStem.vue";

withDefaults(
  defineProps<{
    question: ReviewQuestion;
    queue: ReviewQueueKind;
    mutating: boolean;
    error: string;
    notice: string;
    feedbacks?: AdminQuestionFeedbacks | null;
    feedbackLoading?: boolean;
    feedbackError?: string;
  }>(),
  {
    feedbacks: null,
    feedbackLoading: false,
    feedbackError: "",
  },
);

const emit = defineEmits<{
  close: [];
  edit: [];
  suspend: [];
  action: [action: ReviewAction];
  "retry-feedbacks": [];
  "adopt-edit": [feedbackId: string, note: string];
  "adopt-knowledge": [feedbackId: string, note: string];
  "reject-feedback": [feedbackId: string, note: string];
}>();

const difficultyLabels = { basic: "基础", intermediate: "提高", advanced: "进阶" } as const;
const bloomLabels = { remember: "记忆", understand: "理解", apply: "应用", analyze: "分析" } as const;
const notes = reactive<Record<string, string>>({});

function isReferenceType(type: string): boolean {
  return type === 'short_answer' || type === 'coding';
}

function noteOf(id: string): string {
  return notes[id] ?? "";
}

function setNote(id: string, value: string): void {
  notes[id] = value;
}

function statusTone(status: string): string {
  if (status === "adopted") return "green";
  if (status === "rejected") return "red";
  return "amber";
}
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
      <section class="review-block review-block--stem" aria-label="题干">
        <h3 class="review-block__label">题干</h3>
        <QuestionStem :stem="question.stem" />
        <ol v-if="question.options.length" class="ready-question__options">
          <li v-for="option in question.options" :key="option.key" class="ready-question__option">
            <span>{{ option.key }}</span><p>{{ option.text }}</p>
          </li>
        </ol>
      </section>

      <section class="review-block review-block--answer" aria-label="答案">
        <h3 class="review-block__label">答案</h3>
        <template v-if="isReferenceType(question.type)">
          <div class="review-answer-row">
            <span class="review-answer-row__label">参考要点</span>
            <ol v-if="question.answer.reference_points?.length" class="reference-point-list reference-point-list--plain">
              <li v-for="(point, index) in question.answer.reference_points" :key="index">
                <span>{{ point }}</span>
              </li>
            </ol>
            <span v-else>—</span>
          </div>
          <div class="review-answer-row">
            <span class="review-answer-row__label">
              {{ question.type === "coding" ? "参考代码" : "参考答案" }}
            </span>
            <pre v-if="question.type === 'coding'" class="result-code-block">{{ question.answer.reference_answer || "—" }}</pre>
            <span v-else class="reference-answer-text">{{ question.answer.reference_answer || "—" }}</span>
          </div>
        </template>
        <div v-else class="review-answer-row">
          <span class="review-answer-row__label">正确答案</span>
          <span class="review-answer-keys">{{ (question.answer.correct_keys ?? []).join("、") }}</span>
        </div>
      </section>

      <section class="review-block review-block--analysis" aria-label="解析">
        <h3 class="review-block__label">解析</h3>
        <p class="review-analysis-text">{{ question.analysis }}</p>
      </section>

      <dl class="review-facts" aria-label="题目元数据">
        <div><dt>错因提示</dt><dd>{{ question.error_cause_hint || "—" }}</dd></div>
        <div><dt>难度</dt><dd>{{ difficultyLabels[question.difficulty] }}</dd></div>
        <div><dt>认知层次</dt><dd>{{ bloomLabels[question.bloom_level] }}</dd></div>
        <div><dt>质量分</dt><dd>{{ question.quality_score?.toFixed(2) ?? "—" }}</dd></div>
        <div><dt>来源模型</dt><dd>{{ question.source_model ?? "—" }}</dd></div>
      </dl>
    </div>

    <section class="review-feedback" aria-labelledby="review-feedback-title">
      <header class="review-feedback__head">
        <div>
          <p class="section-label">学生反馈</p>
          <h3 id="review-feedback-title">题目反馈</h3>
        </div>
        <span v-if="feedbacks" class="review-feedback__summary">
          待处理 {{ feedbacks.summary.pending }} · 已采纳
          {{ feedbacks.summary.adopted }} · 不采纳
          {{ feedbacks.summary.rejected }}
        </span>
      </header>
      <p v-if="feedbackLoading" class="loading-line" role="status">
        正在加载题目反馈…
      </p>
      <div v-else-if="feedbackError" class="review-feedback__error">
        <p class="form-notice" role="alert">{{ feedbackError }}</p>
        <button
          class="secondary-action"
          type="button"
          @click="emit('retry-feedbacks')"
        >
          重试
        </button>
      </div>
      <p
        v-else-if="!feedbacks || feedbacks.items.length === 0"
        class="helper-copy"
      >
        暂无学生反馈。
      </p>
      <ul v-else class="review-feedback__list">
        <li
          v-for="item in feedbacks.items"
          :key="item.id"
          class="review-feedback__item"
        >
          <header>
            <div class="review-feedback__tags">
              <strong>{{ item.feedback_type_label }}</strong>
              <span class="tag" :class="statusTone(item.status)">
                {{ item.status_label }}
              </span>
            </div>
            <small>
              {{ item.student.login }} ·
              {{ new Date(item.created_at).toLocaleString("zh-CN") }}
            </small>
          </header>
          <p v-if="item.description">{{ item.description }}</p>
          <p
            v-if="item.status !== 'pending'"
            class="review-feedback__resolution"
          >
            处理结果：{{ item.resolution_label ?? item.status_label }}
            <template v-if="item.resolution_note">
              · {{ item.resolution_note }}
            </template>
            <template v-if="item.resolved_by_login">
              （{{ item.resolved_by_login }}）
            </template>
          </p>
          <template v-if="item.status === 'pending'">
            <label class="knowledge-field">
              <span>处理说明（可选）</span>
              <input
                :value="noteOf(item.id)"
                maxlength="500"
                placeholder="例如：已修正答案 / 考点归属确认无误"
                :aria-label="`反馈处理说明 ${item.feedback_type_label}`"
                :disabled="mutating"
                @input="setNote(item.id, ($event.target as HTMLInputElement).value)"
              />
            </label>
            <div class="review-feedback__actions">
              <button
                class="secondary-action"
                type="button"
                data-feedback-action="adopt-edit"
                :disabled="mutating"
                @click="emit('adopt-edit', item.id, noteOf(item.id).trim())"
              >
                采纳并改题
              </button>
              <button
                class="secondary-action"
                type="button"
                data-feedback-action="adopt-knowledge"
                :disabled="mutating"
                @click="emit('adopt-knowledge', item.id, noteOf(item.id).trim())"
              >
                采纳并改知识体系
              </button>
              <button
                class="quiet-button quiet-button--danger"
                type="button"
                data-feedback-action="reject"
                :disabled="mutating"
                @click="emit('reject-feedback', item.id, noteOf(item.id).trim())"
              >
                不采纳
              </button>
            </div>
          </template>
        </li>
      </ul>
    </section>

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
