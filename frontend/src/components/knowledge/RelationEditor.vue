<script setup lang="ts">
import { reactive, ref, watch } from "vue";

import type { KnowledgePoint, Relation } from "@/api/knowledge";

const props = defineProps<{
  point: KnowledgePoint;
  points: KnowledgePoint[];
  relations: Relation[];
  submitting: boolean;
}>();

const emit = defineEmits<{
  create: [payload: { prerequisite_id: string; knowledge_point_id: string; strength: string }];
  update: [id: string, strength: string];
  remove: [id: string];
}>();

const prerequisiteId = ref("");
const newStrength = ref("0.80");
const strengths = reactive<Record<string, string>>({});

watch(
  () => props.point.id,
  () => {
    prerequisiteId.value = "";
  },
);
watch(
  () => props.relations,
  (relations) => {
    for (const relation of relations) {
      strengths[relation.id] = relation.strength;
    }
  },
  { immediate: true },
);

function submit(): void {
  if (!prerequisiteId.value) {
    return;
  }
  emit("create", {
    prerequisite_id: prerequisiteId.value,
    knowledge_point_id: props.point.id,
    strength: newStrength.value,
  });
  prerequisiteId.value = "";
}
</script>

<template>
  <section class="relation-panel" aria-labelledby="relation-title">
    <div class="workspace-section-heading">
      <div>
        <p class="section-label">前置关系</p>
        <h2 id="relation-title">{{ point.name }} 的学习顺序</h2>
      </div>
    </div>
    <p class="helper-copy">前置考点应先于当前考点学习；系统不会保存任何循环依赖。</p>

    <form class="relation-create" @submit.prevent="submit">
      <label class="knowledge-field">
        <span>先学习</span>
        <select v-model="prerequisiteId">
          <option value="">选择同课程考点</option>
          <option
            v-for="candidate in points.filter((item) => item.id !== point.id)"
            :key="candidate.id"
            :value="candidate.id"
          >
            {{ candidate.name }}（{{ candidate.code }}）
          </option>
        </select>
      </label>
      <label class="knowledge-field knowledge-field--strength">
        <span>关系强度</span>
        <input
          v-model="newStrength"
          type="number"
          min="0.01"
          max="1"
          step="0.01"
        />
      </label>
      <button class="secondary-action" type="submit" :disabled="submitting || !prerequisiteId">
        添加前置关系
      </button>
    </form>

    <div class="relation-groups">
      <div>
        <h3>先学习</h3>
        <p v-if="(point.prerequisites ?? []).length === 0" class="empty-copy">暂无前置考点。</p>
        <article
          v-for="relation in point.prerequisites ?? []"
          :key="relation.id"
          class="relation-row"
        >
          <span>{{ relation.prerequisite_code }}</span>
          <input
            v-model="strengths[relation.id]"
            type="number"
            min="0.01"
            max="1"
            step="0.01"
            :aria-label="`${relation.prerequisite_code} 的关系强度`"
          />
          <button
            class="quiet-button"
            type="button"
            :disabled="submitting"
            @click="emit('update', relation.id, strengths[relation.id])"
          >
            保存强度
          </button>
          <button
            class="quiet-button quiet-button--danger"
            type="button"
            :disabled="submitting"
            @click="emit('remove', relation.id)"
          >
            删除
          </button>
        </article>
      </div>
      <div>
        <h3>学习它之后</h3>
        <p v-if="(point.dependents ?? []).length === 0" class="empty-copy">暂无后继考点。</p>
        <ul class="dependent-list">
          <li v-for="relation in point.dependents ?? []" :key="relation.id">
            {{ relation.knowledge_point_code }}
          </li>
        </ul>
      </div>
    </div>
  </section>
</template>
