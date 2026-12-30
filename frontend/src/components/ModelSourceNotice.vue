<script setup lang="ts">
import { computed, onMounted, ref } from "vue";

import { getModelSettings } from "@/api/modelSettings";

const props = withDefaults(
  defineProps<{
    scope?: "generation" | "assistant";
    defaultModel?: string;
  }>(),
  { scope: "generation", defaultModel: "deepseek-flash" },
);

const loading = ref(true);
const effective = ref<"official" | "custom">("official");
const effectiveModel = ref(props.defaultModel);

const label = computed(() =>
  props.scope === "assistant" ? "助手模型" : "题目生成模型",
);
const summary = computed(() =>
  effective.value === "custom"
    ? `${label.value}：自定义模型 ${effectiveModel.value}`
    : `${label.value}：平台默认模型 ${effectiveModel.value}`,
);

async function load(): Promise<void> {
  loading.value = true;
  try {
    const response = await getModelSettings();
    const view = response.scopes[props.scope];
    if (view) {
      effective.value = view.effective;
      effectiveModel.value = view.effective_model || props.defaultModel;
    }
  } catch {
    // 读取失败时静默使用平台默认文案，不阻塞主流程。
    effective.value = "official";
    effectiveModel.value = props.defaultModel;
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void load();
});

defineExpose({ load });
</script>

<template>
  <div class="model-source-notice" aria-live="polite">
    <span class="model-source-notice__dot" aria-hidden="true"></span>
    <span class="visually-hidden">{{ loading ? "正在读取模型设置…" : summary }}</span>
    <RouterLink class="model-source-notice__link" to="/settings/model">
      模型
    </RouterLink>
  </div>
</template>
