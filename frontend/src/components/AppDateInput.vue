<script setup lang="ts">
withDefaults(
  defineProps<{
    label: string;
    placeholder?: string;
  }>(),
  { placeholder: "选择日期" },
);

const model = defineModel<string>({ default: "" });
</script>

<template>
  <span class="app-date-field" :class="{ 'is-empty': !model }">
    <input
      :value="model"
      type="date"
      class="app-date-input"
      :aria-label="label"
      :data-placeholder="placeholder"
      @input="model = ($event.target as HTMLInputElement).value"
    />
    <button
      v-if="model"
      class="app-date-clear"
      type="button"
      :aria-label="`清除${label}`"
      @click="model = ''"
    >
      清除
    </button>
  </span>
</template>
