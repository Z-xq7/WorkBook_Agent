<script setup lang="ts">
import { reactive, watch } from "vue";

import {
  BLOOM_OPTIONS,
  canonicalBloomLevels,
} from "@/api/knowledge";
import type {
  BloomLevel,
  Chapter,
  Difficulty,
  KnowledgePoint,
  Subject,
} from "@/api/knowledge";

export interface EditorValue {
  kind: "subject" | "chapter" | "point";
  record: Subject | Chapter | KnowledgePoint | null;
  parentId?: string;
}

export interface EditorPayload {
  code: string;
  name: string;
  description: string;
  sort_order: number;
  reference_difficulty?: Difficulty;
  bloom_levels?: BloomLevel[];
}

const props = defineProps<{
  value: EditorValue;
  submitting: boolean;
}>();

const emit = defineEmits<{
  save: [payload: EditorPayload];
  toggle: [];
  cancel: [];
}>();

const form = reactive({
  code: "",
  name: "",
  description: "",
  sort_order: 0,
  reference_difficulty: "basic" as Difficulty,
  bloom_levels: ["remember"] as BloomLevel[],
});

watch(
  () => props.value,
  (value) => {
    const record = value.record;
    form.code = record?.code ?? "";
    form.name = record?.name ?? "";
    form.description = record?.description ?? "";
    form.sort_order = record?.sort_order ?? 0;
    form.reference_difficulty =
      value.kind === "point"
        ? ((record as KnowledgePoint | null)?.reference_difficulty ?? "basic")
        : "basic";
    form.bloom_levels =
      value.kind === "point"
        ? [...((record as KnowledgePoint | null)?.bloom_levels ?? ["remember"])]
        : ["remember"];
  },
  { immediate: true },
);

function selectedBloom(value: BloomLevel): boolean {
  return form.bloom_levels.includes(value);
}

function toggleBloom(value: BloomLevel): void {
  if (selectedBloom(value)) {
    if (form.bloom_levels.length === 1) {
      return;
    }
    form.bloom_levels = form.bloom_levels.filter((item) => item !== value);
  } else if (form.bloom_levels.length < 2) {
    form.bloom_levels = canonicalBloomLevels([...form.bloom_levels, value]);
  }
}

function submit(): void {
  emit("save", {
    code: form.code,
    name: form.name,
    description: form.description,
    sort_order: form.sort_order,
    ...(props.value.kind === "point"
      ? {
          reference_difficulty: form.reference_difficulty,
          bloom_levels: canonicalBloomLevels(form.bloom_levels),
        }
      : {}),
  });
}

const kindLabels = {
  subject: "课程",
  chapter: "章节",
  point: "考点",
} as const;
</script>

<template>
  <form class="knowledge-editor" novalidate @submit.prevent="submit">
    <div class="workspace-section-heading">
      <div>
        <p class="section-label">
          {{ value.record ? "编辑" : "新建" }}{{ kindLabels[value.kind] }}
        </p>
        <h2>{{ value.record?.name ?? `新${kindLabels[value.kind]}` }}</h2>
      </div>
      <button class="quiet-button" type="button" @click="emit('cancel')">关闭编辑</button>
    </div>

    <div class="form-grid">
      <label class="knowledge-field">
        <span>编码</span>
        <input v-model.trim="form.code" required maxlength="64" placeholder="如 loops.break" />
      </label>
      <label class="knowledge-field">
        <span>名称</span>
        <input v-model.trim="form.name" required maxlength="100" />
      </label>
      <label class="knowledge-field knowledge-field--wide">
        <span>说明</span>
        <textarea v-model="form.description" maxlength="1000" rows="3" />
      </label>
      <label class="knowledge-field">
        <span>排序值</span>
        <input v-model.number="form.sort_order" type="number" min="0" step="1" required />
      </label>
      <label v-if="value.kind === 'point'" class="knowledge-field">
        <span>参考难度</span>
        <select v-model="form.reference_difficulty">
          <option value="basic">基础</option>
          <option value="intermediate">提高</option>
          <option value="advanced">综合</option>
        </select>
      </label>
    </div>

    <fieldset v-if="value.kind === 'point'" class="bloom-fieldset">
      <legend>认知层次（选择 1–2 项）</legend>
      <label v-for="option in BLOOM_OPTIONS" :key="option.value" class="bloom-option">
        <input
          type="checkbox"
          :value="option.value"
          :checked="selectedBloom(option.value)"
          :disabled="
            (selectedBloom(option.value) && form.bloom_levels.length <= 1) ||
            (!selectedBloom(option.value) && form.bloom_levels.length >= 2)
          "
          @change="toggleBloom(option.value)"
        />
        <span>{{ option.label }}</span>
      </label>
    </fieldset>

    <div class="editor-actions">
      <button class="primary-action" type="submit" :disabled="submitting">
        {{ submitting ? "正在保存" : "保存修改" }}
      </button>
      <button
        v-if="value.record"
        class="secondary-action"
        type="button"
        :disabled="submitting"
        @click="emit('toggle')"
      >
        {{ value.record.is_active ? "停用该项" : "恢复启用" }}
      </button>
    </div>
  </form>
</template>
