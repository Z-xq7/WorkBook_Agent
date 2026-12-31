<script setup lang="ts">
import { computed } from "vue";

/** 智能出题与自动组卷共用的课程上下文：只有一个启用课程时显示静态名称，多课程时显示下拉。 */
const props = withDefaults(
  defineProps<{
    id: string;
    subjects: Array<{ id: string; name: string }>;
    modelValue: string;
    disabled?: boolean;
    label?: string;
  }>(),
  {
    disabled: false,
    label: "课程",
  },
);

const emit = defineEmits<{
  "update:modelValue": [value: string];
  change: [value: string];
}>();

const single = computed(() => props.subjects.length === 1);

function onChange(event: Event): void {
  const value = (event.target as HTMLSelectElement).value;
  emit("update:modelValue", value);
  emit("change", value);
}
</script>

<template>
  <div
    v-if="single"
    class="knowledge-field course-context-field generation-subject-static"
    :data-course-id="subjects[0]?.id"
  >
    <span>{{ label }}</span>
    <strong>{{ subjects[0]?.name }}</strong>
  </div>
  <label v-else class="knowledge-field course-context-field" :for="id">
    <span>{{ label }}</span>
    <select
      :id="id"
      name="subject"
      :value="modelValue"
      :disabled="disabled"
      @change="onChange"
    >
      <option v-for="subject in subjects" :key="subject.id" :value="subject.id">
        {{ subject.name }}
      </option>
    </select>
  </label>
</template>
