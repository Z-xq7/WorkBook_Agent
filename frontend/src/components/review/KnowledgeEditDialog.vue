<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";

import type { KnowledgePoint } from "@/api/knowledge";
import type { ReviewQuestion } from "@/api/review";

const props = withDefaults(
  defineProps<{
    open: boolean;
    question: ReviewQuestion;
    points: KnowledgePoint[];
    mutating: boolean;
    serverError: string;
    pointsError?: string;
  }>(),
  { pointsError: "" },
);

const emit = defineEmits<{
  close: [];
  "retry-points": [];
  submit: [
    patch: {
      primary_knowledge_point_id: string;
      knowledge_point_ids: string[];
    },
  ];
}>();

const primary = ref("");
const selected = reactive<string[]>([]);
const error = ref("");

const activePoints = computed(() => props.points.filter((point) => point.is_active));
const selectedPoints = computed(() =>
  selected.map((id) => props.points.find((point) => point.id === id)).filter(Boolean),
);

watch(
  () => [
    props.open,
    props.question.id,
    props.question.version,
    props.points.length,
  ],
  () => {
    const currentIds = props.question.knowledge_points.map((point) => point.id);
    const currentPrimary = props.question.knowledge_points.find(
      (point) => point.is_primary,
    )?.id;
    const activeIds = new Set(
      props.points.filter((point) => point.is_active).map((point) => point.id),
    );
    selected.splice(
      0,
      selected.length,
      ...currentIds.filter((id) => activeIds.has(id)),
    );
    primary.value =
      currentPrimary && activeIds.has(currentPrimary) ? currentPrimary : "";
    error.value = "";
  },
  { immediate: true },
);

function toggle(id: string, checked: boolean): void {
  if (checked) {
    if (!selected.includes(id)) selected.push(id);
  } else {
    const index = selected.indexOf(id);
    if (index >= 0) selected.splice(index, 1);
    if (primary.value === id) primary.value = "";
  }
  error.value = "";
}

function submit(): void {
  error.value = "";
  if (!primary.value) {
    error.value = "请选择主考点";
    return;
  }
  if (!selected.includes(primary.value)) {
    error.value = "主考点必须包含在关联考点中";
    return;
  }
  if (selected.length === 0) {
    error.value = "请至少选择一个关联考点";
    return;
  }
  if (selected.length > 5) {
    error.value = "关联考点不能超过 5 个";
    return;
  }
  const inactiveSelected = selectedPoints.value.some(
    (point) => point && !point.is_active,
  );
  if (inactiveSelected) {
    error.value = "请移除停用的考点";
    return;
  }
  emit("submit", {
    primary_knowledge_point_id: primary.value,
    knowledge_point_ids: [...selected],
  });
}
</script>

<template>
  <div v-if="open" class="dialog-backdrop" @click.self="emit('close')">
    <form
      class="knowledge-edit-dialog"
      aria-label="调整题目考点"
      novalidate
      @submit.prevent="submit"
    >
      <header class="workspace-section-heading">
        <div>
          <p class="section-label">改知识体系</p>
          <h2>调整题目考点</h2>
        </div>
        <button class="quiet-button" type="button" @click="emit('close')">
          关闭
        </button>
      </header>
      <p class="helper-copy">
        仅影响后续作答与组卷的考点归属，历史练习快照与已产生掌握度不会回滚。
      </p>
      <div v-if="pointsError" class="knowledge-edit-dialog__error">
        <p class="form-notice" role="alert">{{ pointsError }}</p>
        <button
          class="secondary-action"
          type="button"
          :disabled="mutating"
          @click="emit('retry-points')"
        >
          重试加载考点
        </button>
      </div>
      <label class="knowledge-field">
        <span>主考点</span>
        <select v-model="primary" name="primary-knowledge-point">
          <option value="">请选择主考点</option>
          <option
            v-for="point in activePoints"
            :key="point.id"
            :value="point.id"
          >
            {{ point.code }} · {{ point.name }}
          </option>
        </select>
      </label>
      <fieldset class="knowledge-edit-dialog__points">
        <legend>关联考点（1—5 个，主考点必须选中）</legend>
        <label
          v-for="point in points"
          :key="point.id"
          class="preset-check"
          :class="{ 'knowledge-edit-dialog__disabled': !point.is_active }"
        >
          <input
            type="checkbox"
            :name="`knowledge-point-${point.id}`"
            :value="point.id"
            :checked="selected.includes(point.id)"
            :disabled="!point.is_active"
            @change="toggle(point.id, ($event.target as HTMLInputElement).checked)"
          />
          <span>
            {{ point.code }} · {{ point.name }}
            <small v-if="!point.is_active">（已停用）</small>
          </span>
        </label>
      </fieldset>
      <p v-if="error || serverError" class="form-notice" role="alert">
        {{ error || serverError }}
      </p>
      <footer class="dialog-actions">
        <button class="primary-action" type="submit" :disabled="mutating">
          {{ mutating ? "正在保存…" : "保存考点并采纳" }}
        </button>
        <button
          class="secondary-action"
          type="button"
          :disabled="mutating"
          @click="emit('close')"
        >
          取消
        </button>
        <RouterLink
          class="secondary-action"
          to="/admin/knowledge"
          @click="emit('close')"
        >
          前往知识体系管理
        </RouterLink>
      </footer>
    </form>
  </div>
</template>
