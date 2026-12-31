<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import GenerationForm from "@/components/generation/GenerationForm.vue";
import ModelSourceNotice from "@/components/ModelSourceNotice.vue";
import GenerationProgress from "@/components/generation/GenerationProgress.vue";
import PracticeBlueprint from "@/components/generation/PracticeBlueprint.vue";
import ReadyQuestionList from "@/components/generation/ReadyQuestionList.vue";
import type { PracticeBlueprintSummary } from "@/components/generation/practiceBlueprint";
import type { GenerationInput } from "@/stores/generation";
import { useGenerationStore } from "@/stores/generation";

const route = useRoute();
const router = useRouter();
const store = useGenerationStore();
const blueprint = ref<PracticeBlueprintSummary>({
  subjectName: "",
  selectedPointNames: [],
  totalCount: 0,
  typeCounts: [],
  difficultyLabel: "自动",
  bloomLabels: [],
  ready: false,
});

watch(
  () => route.query.task,
  (rawTaskId) => {
    const taskId = typeof rawTaskId === "string" ? rawTaskId : "";
    if (taskId) {
      void store.attachTask(taskId);
    } else {
      store.stop();
      store.task = null;
      store.exercise = null;
    }
  },
  { immediate: true },
);

void store.loadKnowledge();

async function submit(input: GenerationInput): Promise<void> {
  const created = await store.createTask(input);
  if (!created) {
    return;
  }
  await router.replace({ query: { ...route.query, task: created.task_id } });
}

function viewExisting(): void {
  if (store.conflictTaskId) {
    void router.replace({
      query: { ...route.query, task: store.conflictTaskId },
    });
  }
}

function clearCurrent(): void {
  store.clearCurrent();
  void router.replace({ query: {} });
}

onBeforeUnmount(() => store.stop());
</script>

<template>
  <section class="generation-workspace" aria-labelledby="generation-title">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">智能出题</p>
        <h1 id="generation-title">智能出题</h1>
      </div>
      <div class="title-actions generation-title-actions">
        <ModelSourceNotice scope="generation" />
        <button
          v-if="store.task"
          class="secondary-action"
          type="button"
          @click="clearCurrent"
        >
          返回出题条件
        </button>
      </div>
    </div>

    <div v-if="store.streamMode !== 'idle'" class="generation-live-line" role="status">
      <span aria-hidden="true"></span>
      {{ store.streamMode === "polling" ? "正在定时同步生成进度" : "正在接收实时生成进度" }}
    </div>
    <p
      v-if="store.error && store.tree.subjects.length === 0"
      class="form-notice"
      role="alert"
    >
      {{ store.error }}
    </p>

    <div class="generation-grid">
      <GenerationForm
        :subjects="store.tree.subjects"
        :chapters="store.currentChapters"
        :selected-subject-id="store.currentSubjectId"
        :loading="store.loading"
        :creating="store.creating"
        :server-error="store.error"
        @select-subject="store.selectSubject"
        @blueprint="blueprint = $event"
        @submit="submit"
      />

      <div class="generation-main-column">
        <template v-if="store.task">
          <GenerationProgress
            :task="store.task"
            :mode="store.streamMode"
            :cancelling="store.cancelling"
            :error="store.error"
            :ready-count="store.exercise?.items.length ?? 0"
            @cancel="store.cancelCurrent"
          />
          <ReadyQuestionList v-if="store.task" :exercise="store.exercise" />
        </template>
        <PracticeBlueprint
          v-else
          :blueprint="blueprint"
          :creating="store.creating"
          :conflict-task-id="store.conflictTaskId"
          @view-existing="viewExisting"
        />
      </div>
    </div>
  </section>
</template>
