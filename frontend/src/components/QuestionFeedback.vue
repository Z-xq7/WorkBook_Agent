<script lang="ts">
let feedbackInstanceSerial = 0;
</script>

<script setup lang="ts">
import { computed, ref, watch } from "vue";

import {
  FEEDBACK_TYPE_OPTIONS,
  listMyFeedbacks,
  submitQuestionFeedback,
  type FeedbackItem,
  type FeedbackType,
} from "@/api/feedback";
import { ApiError } from "@/api/http";

const props = defineProps<{
  exerciseId: string;
  questionId: string;
  autoExpand?: boolean;
}>();

const expanded = ref(false);
const loaded = ref(false);
const loading = ref(false);
const loadError = ref("");
const items = ref<FeedbackItem[]>([]);
const selectedType = ref<FeedbackType | "">("");
const description = ref("");
const submitting = ref(false);
const formError = ref("");
const actionError = ref("");
const notice = ref("");

const uid = `qf-${++feedbackInstanceSerial}`;
const panelId = computed(
  () => `question-feedback-panel-${props.questionId}-${uid}`,
);
const submittedByType = computed(
  () =>
    new Map<string, FeedbackItem>(
      items.value.map((item) => [item.feedback_type, item]),
    ),
);
function errorMessage(reason: unknown, fallback: string): string {
  return reason instanceof ApiError ? reason.message : fallback;
}

async function loadExisting(): Promise<void> {
  loading.value = true;
  loadError.value = "";
  try {
    const page = await listMyFeedbacks({
      questionId: props.questionId,
      page: 1,
      size: 20,
    });
    items.value = page.items;
    loaded.value = true;
  } catch (reason) {
    loadError.value = errorMessage(reason, "加载题目反馈失败，请稍后重试");
  } finally {
    loading.value = false;
  }
}

async function refreshExisting(): Promise<void> {
  try {
    const page = await listMyFeedbacks({
      questionId: props.questionId,
      page: 1,
      size: 20,
    });
    items.value = page.items;
    loaded.value = true;
  } catch {
    // 刷新失败保留当前已加载内容与提示，不打断表单。
  }
}

async function toggle(): Promise<void> {
  if (expanded.value) {
    expanded.value = false;
    return;
  }
  expanded.value = true;
  if (!loaded.value && !loading.value) await loadExisting();
}

watch(
  () => props.autoExpand,
  (value) => {
    if (value && !expanded.value) void toggle();
  },
  { immediate: true },
);

function selectType(value: FeedbackType): void {
  if (submitting.value || submittedByType.value.has(value)) return;
  selectedType.value = value;
  formError.value = "";
  actionError.value = "";
}

async function submit(): Promise<void> {
  if (submitting.value) return;
  formError.value = "";
  actionError.value = "";
  notice.value = "";
  const type = selectedType.value;
  if (!type) {
    formError.value = "请选择反馈类型";
    return;
  }
  if (submittedByType.value.has(type)) {
    formError.value = "你已提交过该类型反馈";
    return;
  }
  const clean = description.value.trim();
  if (type === "other" && !clean) {
    formError.value = "选择“其他”时必须填写补充说明";
    return;
  }
  if (clean.length > 500) {
    formError.value = "补充说明不能超过 500 字";
    return;
  }
  submitting.value = true;
  try {
    const result = await submitQuestionFeedback(props.questionId, {
      exercise_id: props.exerciseId,
      feedback_type: type,
      ...(clean ? { description: clean } : {}),
    });
    notice.value = result.already_submitted
      ? "你已提交过该类型反馈"
      : "反馈已提交，等待管理员处理";
    selectedType.value = "";
    description.value = "";
    await refreshExisting();
  } catch (reason) {
    actionError.value = errorMessage(reason, "提交反馈失败，请稍后重试");
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <section class="question-feedback" aria-label="题目反馈">
    <button
      class="question-feedback__toggle"
      type="button"
      :aria-expanded="expanded"
      :aria-controls="panelId"
      @click="toggle"
    >
      <span>题目反馈</span>
      <span class="question-feedback__toggle-hint">
        {{ expanded ? "收起" : "展开" }}
      </span>
    </button>

    <div
      v-if="expanded"
      :id="panelId"
      class="question-feedback__panel"
    >
      <p v-if="loading" class="loading-line" role="status">正在加载题目反馈…</p>
      <div v-else-if="loadError" class="question-feedback__load-error">
        <p class="form-notice" role="alert">{{ loadError }}</p>
        <button class="secondary-action" type="button" @click="loadExisting">
          重试
        </button>
      </div>
      <template v-else>
        <p class="question-feedback__intro">
          发现题目有问题？选择反馈类型提交给管理员复核；同一类型只需提交一次。
        </p>

        <p v-if="notice" class="question-feedback__notice" role="status">
          {{ notice }}
        </p>
        <p
          v-if="formError || actionError"
          class="form-notice"
          role="alert"
        >
          {{ formError || actionError }}
        </p>

        <fieldset class="question-feedback__types">
          <legend>反馈类型</legend>
          <label
            v-for="option in FEEDBACK_TYPE_OPTIONS"
            :key="option.value"
            class="question-feedback__type"
            :class="{ selected: selectedType === option.value }"
          >
            <input
              type="radio"
              :name="`feedback-type-${uid}`"
              :value="option.value"
              :checked="selectedType === option.value"
              :disabled="submitting || submittedByType.has(option.value)"
              @change="selectType(option.value)"
            />
            <span>{{ option.label }}</span>
            <small v-if="submittedByType.get(option.value)">
              {{ submittedByType.get(option.value)?.status_label }}
            </small>
          </label>
        </fieldset>

        <label class="question-feedback__desc">
          <span>
            补充说明
            <small v-if="selectedType === 'other'">（其他类型必填）</small>
            <small v-else>（可选）</small>
          </span>
          <textarea
            v-model="description"
            rows="3"
            maxlength="500"
            placeholder="描述你发现的问题，最多 500 字"
            :disabled="submitting"
          />
        </label>
        <p class="helper-copy question-feedback__count">
          {{ description.trim().length }}/500
        </p>

        <div class="question-feedback__actions">
          <button
            class="secondary-action"
            type="button"
            :disabled="submitting"
            @click="submit"
          >
            {{ submitting ? "正在提交…" : "提交反馈" }}
          </button>
        </div>

        <section
          v-if="items.length"
          class="question-feedback__submitted"
          aria-label="已提交反馈"
        >
          <h3>本题已提交的反馈</h3>
          <ul>
            <li
              v-for="item in items"
              :key="item.id"
              class="question-feedback__item"
            >
              <div>
                <strong>{{ item.feedback_type_label }}</strong>
                <span
                  class="tag"
                  :class="
                    item.status === 'adopted'
                      ? 'green'
                      : item.status === 'rejected'
                        ? 'red'
                        : 'amber'
                  "
                >
                  {{ item.status_label }}
                </span>
              </div>
              <p v-if="item.description">{{ item.description }}</p>
              <p
                v-if="item.status !== 'pending' && (item.resolution_label || item.resolution_note)"
                class="question-feedback__resolution"
              >
                处理结果：{{ item.resolution_label ?? item.status_label }}
                <template v-if="item.resolution_note">
                  · {{ item.resolution_note }}
                </template>
              </p>
            </li>
          </ul>
        </section>
      </template>
    </div>
  </section>
</template>
