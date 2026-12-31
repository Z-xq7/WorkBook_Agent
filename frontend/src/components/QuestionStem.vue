<script setup lang="ts">
import { computed } from "vue";

import { parseQuestionStem } from "@/utils/questionStem";

const props = defineProps<{ stem: string }>();
const segments = computed(() => parseQuestionStem(props.stem));
</script>

<template>
  <div class="question-stem">
    <template v-for="(segment, index) in segments" :key="index">
      <div v-if="segment.kind === 'code'" class="question-stem__code-wrap">
        <span class="question-stem__language">
          {{ segment.language || "代码" }}
        </span>
        <pre
          class="question-stem__code"
          tabindex="0"
        ><code>{{ segment.content }}</code></pre>
      </div>
      <p v-else class="question-stem__text">{{ segment.content }}</p>
    </template>
  </div>
</template>
