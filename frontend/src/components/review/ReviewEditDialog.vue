<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";

import type { ReviewPatch, ReviewQuestion } from "@/api/review";
import type { BloomLevel, Difficulty } from "@/api/knowledge";

const props = withDefaults(
  defineProps<{
    open: boolean;
    question: ReviewQuestion;
    mutating: boolean;
    serverError: string;
    heading?: string;
    submitLabel?: string;
  }>(),
  { heading: "修改题目内容", submitLabel: "保存并提交审核" },
);
const emit = defineEmits<{ close: []; submit: [patch: ReviewPatch] }>();

const form = reactive({
  stem: "",
  optionA: "",
  optionB: "",
  optionC: "",
  optionD: "",
  answer: "A",
  referencePoints: "",
  referenceAnswer: "",
  analysis: "",
  errorCause: "",
  difficulty: "basic" as Difficulty,
  bloom: "understand" as BloomLevel,
  selfDifficulty: "basic" as Difficulty,
});
const error = ref("");
const isReference = computed(
  () =>
    props.question.type === "short_answer" || props.question.type === "coding",
);

function optionKey(key: string): "optionA" | "optionB" | "optionC" | "optionD" {
  return `option${key}` as "optionA" | "optionB" | "optionC" | "optionD";
}

watch(
  () => [props.open, props.question.id, props.question.version],
  () => {
    form.stem = props.question.stem;
    for (const [index, key] of ["optionA", "optionB", "optionC", "optionD"].entries()) {
      form[key as "optionA" | "optionB" | "optionC" | "optionD"] =
        props.question.options[index]?.text ?? "";
    }
    form.answer = (props.question.answer.correct_keys ?? [])[0] ?? "A";
    form.referencePoints = (props.question.answer.reference_points ?? []).join("\n");
    form.referenceAnswer = props.question.answer.reference_answer ?? "";
    form.analysis = props.question.analysis;
    form.errorCause = props.question.error_cause_hint;
    form.difficulty = props.question.difficulty;
    form.bloom = props.question.bloom_level;
    form.selfDifficulty = props.question.self_assessed_difficulty;
    error.value = "";
  },
  { immediate: true },
);

function submit(): void {
  error.value = "";
  if (!form.stem.trim() || !form.analysis.trim()) {
    error.value = "请填写题干和解析";
    return;
  }
  if (isReference.value) {
    const points = form.referencePoints
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    if (points.length < 3 || points.length > 5) {
      error.value = "请填写 3–5 条参考要点（每行一条）";
      return;
    }
    if (!form.referenceAnswer.trim()) {
      error.value =
        props.question.type === "coding" ? "请填写参考代码" : "请填写参考答案";
      return;
    }
    emit("submit", {
      stem: form.stem.trim(),
      options: [],
      answer: {
        reference_points: points,
        reference_answer: form.referenceAnswer.trim(),
      },
      analysis: form.analysis.trim(),
      error_cause_hint: form.errorCause.trim(),
      difficulty: form.difficulty,
      bloom_level: form.bloom,
      self_assessed_difficulty: form.selfDifficulty,
    });
    return;
  }
  const optionValues = [
    ["A", form.optionA],
    ["B", form.optionB],
    ["C", form.optionC],
    ["D", form.optionD],
  ] as const;
  if (optionValues.some(([, text]) => !text.trim())) {
    error.value = "请填写题干、四个选项和解析";
    return;
  }
  emit("submit", {
    stem: form.stem.trim(),
    options: optionValues.map(([key, text]) => ({ key, text: text.trim() })),
    answer: { correct_keys: [form.answer] },
    analysis: form.analysis.trim(),
    error_cause_hint: form.errorCause.trim(),
    difficulty: form.difficulty,
    bloom_level: form.bloom,
    self_assessed_difficulty: form.selfDifficulty,
  });
}
</script>

<template>
  <div v-if="open" class="dialog-backdrop" @click.self="emit('close')">
    <form class="review-edit-dialog" aria-label="编辑题目" novalidate @submit.prevent="submit">
      <header class="workspace-section-heading">
        <div>
          <p class="section-label">题目修订</p>
          <h2>{{ heading }}</h2>
        </div>
        <button class="quiet-button" type="button" @click="emit('close')">关闭</button>
      </header>
      <label class="knowledge-field" for="review-stem"><span>题干</span><textarea id="review-stem" v-model="form.stem" name="stem" /></label>
      <template v-if="isReference">
        <label class="knowledge-field" for="review-reference-points">
          <span>参考要点（每行一条，3–5 条）</span>
          <textarea id="review-reference-points" v-model="form.referencePoints" name="reference-points" rows="4" />
        </label>
        <label class="knowledge-field" for="review-reference-answer">
          <span>{{ question.type === "coding" ? "参考代码" : "参考答案" }}</span>
          <textarea
            id="review-reference-answer"
            v-model="form.referenceAnswer"
            name="reference-answer"
            rows="6"
            :class="{ 'review-code-textarea': question.type === 'coding' }"
          />
        </label>
      </template>
      <template v-else>
        <div class="review-option-grid">
          <label v-for="key in ['A', 'B', 'C', 'D']" :key="key" class="knowledge-field">
            <span>选项 {{ key }}</span>
            <input v-model="form[optionKey(key)]" :name="`option-${key}`" />
          </label>
        </div>
      </template>
      <div class="form-grid">
        <label v-if="!isReference" class="knowledge-field"><span>正确答案</span><select v-model="form.answer" name="answer"><option v-for="key in ['A', 'B', 'C', 'D']" :key="key" :value="key">{{ key }}</option></select></label>
        <label class="knowledge-field"><span>难度</span><select v-model="form.difficulty" name="difficulty"><option value="basic">基础</option><option value="intermediate">提高</option><option value="advanced">进阶</option></select></label>
        <label class="knowledge-field"><span>认知层次</span><select v-model="form.bloom" name="bloom"><option value="remember">记忆</option><option value="understand">理解</option><option value="apply">应用</option><option value="analyze">分析</option></select></label>
        <label class="knowledge-field"><span>自评难度</span><select v-model="form.selfDifficulty" name="self-difficulty"><option value="basic">基础</option><option value="intermediate">提高</option><option value="advanced">进阶</option></select></label>
      </div>
      <label class="knowledge-field"><span>解析</span><textarea v-model="form.analysis" name="analysis" /></label>
      <label class="knowledge-field"><span>错因提示</span><input v-model="form.errorCause" name="error-cause" /></label>
      <p v-if="error || serverError" class="form-notice" role="alert">{{ error || serverError }}</p>
      <footer class="dialog-actions">
        <button class="primary-action" type="submit" :disabled="mutating">{{ mutating ? "正在保存…" : submitLabel }}</button>
        <button class="secondary-action" type="button" :disabled="mutating" @click="emit('close')">取消</button>
      </footer>
    </form>
  </div>
</template>
