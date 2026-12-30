<script setup lang="ts">
import { computed, ref } from "vue";

import type {
  GenerationTask,
  GenerationTaskStatus,
} from "@/api/generation";
import type { GenerationStreamMode } from "@/api/generationStream";

import ConfirmDialog from "@/components/ConfirmDialog.vue";

const props = defineProps<{
  task: GenerationTask | null;
  mode: GenerationStreamMode;
  cancelling: boolean;
  error: string;
  readyCount: number;
}>();

const emit = defineEmits<{
  cancel: [];
}>();

const stages = [
  { value: "retrieving", label: "检索资料" },
  { value: "generating", label: "生成题目" },
  { value: "validating", label: "质量校验" },
  { value: "persisting", label: "保存题目" },
] as const;

const terminalStatuses: GenerationTaskStatus[] = [
  "succeeded",
  "partially_succeeded",
  "failed",
  "cancelled",
];

const isTerminal = computed(
  () => props.task !== null && terminalStatuses.includes(props.task.status),
);
const isActive = computed(
  () => props.task?.status === "pending" || props.task?.status === "running",
);
const hasFirstQuestion = computed(
  () => (props.task?.succeeded ?? 0) > 0 || props.readyCount > 0,
);
const currentStageIndex = computed(() =>
  Math.max(
    0,
    stages.findIndex((stage) => stage.value === props.task?.stage),
  ),
);
const heading = computed(() => {
  if (!props.task) {
    return "尚未开始生成";
  }
  if (props.task.status === "pending") {
    return "等待 Worker 领取";
  }
  if (props.task.status === "running") {
    return stages[currentStageIndex.value]?.label ?? "正在生成";
  }
  return {
    succeeded: "生成完成",
    partially_succeeded: "部分题目已就绪",
    failed: "生成未成功",
    cancelled: "任务已取消",
  }[props.task.status];
});
const summary = computed(() => {
  if (!props.task) {
    return "设置左侧范围后即可创建生成任务。";
  }
  if (props.task.status === "pending") {
    return "任务已进入队列，Worker 空闲后会立即处理。";
  }
  if (props.task.status === "partially_succeeded") {
    return "部分题目未通过校验，已通过的题目仍可正常查看。";
  }
  if (props.task.status === "succeeded") {
    return "全部题目都通过了自动校验。";
  }
  return props.task.error_message ?? props.error;
});

const cancelDialogOpen = ref(false);

function requestCancel(): void {
  if (!props.task || !isActive.value || props.cancelling) {
    return;
  }
  cancelDialogOpen.value = true;
}

function confirmCancel(): void {
  cancelDialogOpen.value = false;
  if (props.cancelling) return;
  emit("cancel");
}
</script>

<template>
  <section class="generation-card generation-progress-card" aria-labelledby="generation-progress-title">
    <header class="workspace-section-heading">
      <div>
        <p class="section-label">实时进度</p>
        <h2 id="generation-progress-title">{{ heading }}</h2>
      </div>
      <span v-if="task" class="tag" :class="isTerminal ? 'green' : 'indigo'">
        {{ task.status === "pending" ? "排队中" : isTerminal ? "已结束" : "处理中" }}
      </span>
    </header>

    <p v-if="!task" class="generation-progress-empty">{{ summary }}</p>
    <template v-else>
      <div class="generation-progress-count" aria-live="polite">
        <strong>{{ task.succeeded }} / {{ task.target }}</strong>
        <span>题已就绪<template v-if="task.failed > 0"> · {{ task.failed }} 题未通过</template></span>
      </div>
      <div
        class="generation-progress-track"
        role="progressbar"
        :aria-valuenow="task.succeeded"
        aria-valuemin="0"
        :aria-valuemax="task.target"
        aria-label="已就绪题目进度"
      >
        <span
          :style="{ width: `${task.target > 0 ? Math.min(100, task.succeeded / task.target * 100) : 0}%` }"
        ></span>
      </div>

      <ol class="generation-stages" aria-label="生成阶段">
        <li
          v-for="(stage, index) in stages"
          :key="stage.value"
          :class="{
            'generation-stage--done': isTerminal && index <= currentStageIndex,
            'generation-stage--active': !isTerminal && task.status === 'running' && index === currentStageIndex,
          }"
        >
          <span>{{ index + 1 }}</span>
          {{ stage.label }}
        </li>
      </ol>

      <div v-if="hasFirstQuestion" class="generation-ready-callout">
        <div>
          <strong>首题已就绪</strong>
          <span>无需等待整批完成，可以先查看通过校验的题目。</span>
        </div>
        <a class="secondary-action" href="#ready-questions">查看已就绪题目</a>
      </div>

      <p
        v-if="mode === 'polling'"
        class="generation-mode-note"
        role="status"
      >
        实时连接已切换为定时刷新，进度仍会持续更新。
      </p>
      <p
        v-else-if="mode === 'reconnecting'"
        class="generation-mode-note"
        role="status"
      >
        实时连接短暂中断，正在重新连接…
      </p>

      <p v-if="error && task.status === 'running'" class="form-notice" role="alert">
        {{ error }}
      </p>
      <p
        v-if="isTerminal && task.status !== 'succeeded'"
        class="generation-terminal-note"
        :class="{ 'generation-terminal-note--error': task.status === 'failed' }"
      >
        {{ summary }}
      </p>

      <button
        v-if="isActive"
        class="quiet-button quiet-button--danger generation-cancel"
        type="button"
        data-testid="cancel-generation"
        :disabled="cancelling || mode === 'idle'"
        @click="requestCancel"
      >
        {{ cancelling ? "正在取消…" : "取消任务" }}
      </button>
    </template>
  </section>
  <ConfirmDialog
    :open="cancelDialogOpen"
    title="取消本次生成？"
    confirm-text="取消任务"
    cancel-text="继续等待"
    danger
    :busy="cancelling"
    @confirm="confirmCancel"
    @cancel="cancelDialogOpen = false"
  >
    <p>取消后本次生成将停止，已生成的题目会保留。</p>
  </ConfirmDialog>
</template>
