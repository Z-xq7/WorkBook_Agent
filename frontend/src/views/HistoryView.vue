<script setup lang="ts">
import { onMounted, ref } from "vue";
import { listExercises, type ExerciseHistory } from "@/api/exercises";

const history = ref<ExerciseHistory | null>(null);
onMounted(async () => { history.value = await listExercises(); });
</script>

<template>
  <section class="exercise-workspace">
    <p class="section-label">学习记录</p><h1>练习记录</h1>
    <div v-if="history" class="history-list">
      <article v-for="item in history.items" :key="item.id" class="kb-card history-item">
        <div><p class="section-label">{{ item.subject.name }}</p><h2>{{ item.status === "submitted" ? `${item.correct_count ?? 0} / ${item.item_count} 正确` : item.status === "ongoing" ? `已答 ${item.answered_count} / ${item.item_count}` : item.status }}</h2></div>
        <RouterLink v-if="item.status === 'submitted'" class="secondary-action" :to="`/exercises/${item.id}/result`">查看结果</RouterLink>
        <RouterLink v-else-if="item.status === 'ongoing'" class="primary-action" :to="`/exercises/${item.id}`">继续作答</RouterLink>
        <span v-else class="tag">不可继续</span>
      </article>
      <p v-if="history.items.length === 0" class="helper-copy">还没有练习记录。</p>
    </div>
  </section>
</template>
