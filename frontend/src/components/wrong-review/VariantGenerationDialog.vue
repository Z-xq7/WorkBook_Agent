<script setup lang="ts">
import { computed, ref } from "vue";

import type { GenerationTaskCreated } from "@/api/generation";
import { ApiError } from "@/api/http";
import {
  createVariants,
  type ErrorCause,
  type WrongQuestion,
} from "@/api/wrongReview";
import QuestionStem from "@/components/QuestionStem.vue";
import ConceptHint from "@/components/ConceptHint.vue";

const props = defineProps<{
  wrong: WrongQuestion;
}>();
const emit = defineEmits<{
  created: [value: GenerationTaskCreated];
  close: [];
}>();

const causeLabels: Record<ErrorCause, string> = {
  concept: "概念不清",
  review: "审题失误",
  calculation: "计算或语法错误",
  method: "方法未掌握",
};
const strategyCopy: Record<
  ErrorCause,
  { title: string; description: string; defaultCount: 1 | 2 | 3 }
> = {
  concept: {
    title: "更换情境与表述",
    description: "保持同一考点和考察概念，更换应用情境并重写题干。",
    defaultCount: 3,
  },
  review: {
    title: "增强限定与干扰",
    description: "保留原题核心结构，增加必要限定条件和更有迷惑性的干扰项。",
    defaultCount: 3,
  },
  calculation: {
    title: "同结构替换数据",
    description: "保持解题结构，替换数据、常量或标识符并同步重算答案。",
    defaultCount: 3,
  },
  method: {
    title: "拆解为引导性子题",
    description: "先降低步骤跨度，再回到原题难度，帮助逐步掌握解题方法。",
    defaultCount: 2,
  },
};

const cause = ref<ErrorCause | "">(props.wrong.error_cause ?? "");
const count = ref<1 | 2 | 3>(
  cause.value ? strategyCopy[cause.value].defaultCount : 3,
);
const countTouched = ref(false);
const submitting = ref(false);
const error = ref("");
const idempotencyKey = ref(newIdempotencyKey());

const strategy = computed(() =>
  cause.value ? strategyCopy[cause.value] : null,
);

function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `variant-${crypto.randomUUID().replaceAll("-", "")}`.slice(0, 64);
  }
  return `variant-${Date.now()}${Math.random()}`.replaceAll(".", "").slice(0, 48);
}

function rotateKey(): void {
  idempotencyKey.value = newIdempotencyKey();
  error.value = "";
}

function changeCause(): void {
  rotateKey();
  if (!countTouched.value && cause.value) {
    count.value = strategyCopy[cause.value].defaultCount;
  }
}

function changeCount(): void {
  countTouched.value = true;
  rotateKey();
}

function close(): void {
  if (!submitting.value) emit("close");
}

async function submit(): Promise<void> {
  if (submitting.value) return;
  if (!cause.value) {
    error.value = "请选择错因后再生成";
    return;
  }
  submitting.value = true;
  error.value = "";
  try {
    const created = await createVariants(
      props.wrong.id,
      {
        error_cause: cause.value,
        count: count.value,
      },
      idempotencyKey.value,
    );
    emit("created", created);
  } catch (reason) {
    error.value =
      reason instanceof ApiError ? reason.message : "变式任务创建失败，请稍后重试";
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <div class="dialog-backdrop" @click.self="close">
    <section
      class="kb-card variant-dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="variant-dialog-title"
    >
      <form class="variant-dialog__form" @submit.prevent="submit">
        <header class="workspace-section-heading">
          <div>
            <p class="section-label">错因驱动变式</p>
            <h2 id="variant-dialog-title">生成变式练习</h2>
          </div>
          <button
            class="quiet-button"
            type="button"
            :disabled="submitting"
            @click="close"
          >
            关闭
          </button>
        </header>

        <ConceptHint
          name="variant"
          text="变式训练：基于这道错题生成同类型的新题，用来检验是否真正掌握。"
        />

        <div class="variant-source">
          <span>原题</span>
          <QuestionStem class="variant-source__stem" :stem="wrong.stem" />
        </div>

        <label class="knowledge-field">
          <span>错因标签</span>
          <select
            v-model="cause"
            aria-label="变式错因"
            :disabled="submitting"
            @change="changeCause"
          >
            <option value="">请选择错因</option>
            <option v-for="(label, value) in causeLabels" :key="value" :value="value">
              {{ label }}
            </option>
          </select>
        </label>

        <label class="knowledge-field">
          <span>生成数量</span>
          <select
            v-model.number="count"
            aria-label="变式数量"
            :disabled="submitting"
            @change="changeCount"
          >
            <option :value="1">1 道</option>
            <option :value="2">2 道</option>
            <option :value="3">3 道</option>
          </select>
        </label>

        <section v-if="strategy" class="variant-strategy">
          <strong>{{ strategy.title }}</strong>
          <p>{{ strategy.description }}</p>
        </section>
        <p v-else class="helper-copy">请选择错因后再生成，系统不会自动猜测错因。</p>

        <p v-if="error" class="form-notice" role="alert">{{ error }}</p>

        <footer class="variant-dialog__actions">
          <button
            class="secondary-action"
            type="button"
            :disabled="submitting"
            @click="close"
          >
            取消
          </button>
          <button
            class="primary-action"
            type="submit"
            :disabled="!cause || submitting"
          >
            {{ submitting ? "正在创建…" : "生成变式练习" }}
          </button>
        </footer>
      </form>
    </section>
  </div>
</template>
