<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";

import { useExerciseStore } from "@/stores/exercise";

const route = useRoute();
const router = useRouter();
const store = useExerciseStore();
const current = computed(() => store.currentItem);
const answer = computed(() => current.value ? store.answers[current.value.id] ?? { keys: [], judge_value: null, blanks: [""], text: null } : { keys: [], judge_value: null, blanks: [""], text: null });

function toggleOption(key: string): void {
  if (!current.value) return;
  const value = answer.value;
  if (current.value.type === "multiple_choice") {
    const keys = value.keys.includes(key) ? value.keys.filter((item) => item !== key) : [...value.keys, key].sort();
    store.setAnswer({ ...value, keys });
  } else {
    store.setAnswer({ ...value, keys: [key] });
  }
}

function setJudge(value: boolean): void {
  store.setAnswer({ ...answer.value, judge_value: value });
}

function setBlank(index: number, value: string): void {
  if (!current.value) return;
  const blanks = [answer.value.blanks[0] ?? ""];
  blanks[index] = value;
  store.setAnswer({ ...answer.value, blanks });
}

async function submit(): Promise<void> {
  const unanswered = store.items.length - store.answeredCount;
  if (unanswered > 0 && !window.confirm(`还有 ${unanswered} 题未作答，仍要提交吗？`)) return;
  const result = await store.submit();
  if (result) await router.replace(`/exercises/${result.exercise_id}/result`);
}

async function abandon(): Promise<void> {
  if (!window.confirm("确定放弃本次练习吗？放弃后不计分。")) return;
  if (await store.abandon()) await router.replace("/history");
}

onMounted(async () => {
  const id = String(route.params.id);
  await store.load(id);
  if (store.detail?.status === "submitted") void router.replace(`/exercises/${id}/result`);
});
onBeforeUnmount(() => { void store.saveCurrent(); });
</script>

<template>
  <section class="exercise-workspace" aria-labelledby="exercise-title">
    <div class="workspace-title-row">
      <div><p class="section-label">练习作答</p><h1 id="exercise-title">{{ store.detail?.subject.name ?? "练习" }}</h1></div>
      <span class="save-state" role="status">{{ store.saveState === "saving" ? "正在保存…" : store.saveState === "saved" ? "草稿已保存" : store.saveState === "error" ? "保存失败" : "" }}</span>
    </div>
    <p v-if="store.error" class="form-notice" role="alert">{{ store.error }}</p>
    <p v-if="!store.detail" class="loading-line">正在加载练习…</p>
    <template v-else>
      <nav class="exercise-numbers" aria-label="题目导航">
        <button v-for="(item, index) in store.items" :key="item.id" type="button" :class="{ active: index === store.currentIndex, marked: store.marks[item.id], answered: Boolean(store.answers[item.id]?.keys?.length || store.answers[item.id]?.judge_value !== null || store.answers[item.id]?.blanks?.some(Boolean)) }" :aria-current="index === store.currentIndex ? 'step' : undefined" @click="store.selectIndex(index)">{{ item.seq }}</button>
      </nav>
      <section v-if="current" class="kb-card exercise-question">
        <header class="workspace-section-heading"><div><p class="section-label">{{ current.seq }} / {{ store.items.length }} · {{ current.type }}</p><h2>第 {{ current.seq }} 题</h2></div><button class="quiet-button" type="button" @click="store.toggleMark()">{{ store.marks[current.id] ? "取消标记" : "标记疑难" }}</button></header>
        <h3>{{ current.stem }}</h3>
        <div v-if="current.options.length" class="exercise-options">
          <button v-for="option in current.options" :key="option.key" type="button" class="exercise-option" :class="{ selected: answer.keys.includes(option.key) }" :aria-pressed="answer.keys.includes(option.key)" @click="toggleOption(option.key)"><strong>{{ option.key }}</strong><span>{{ option.text }}</span></button>
        </div>
        <div v-else-if="current.type === 'judge'" class="exercise-options">
          <button class="exercise-option" :class="{ selected: answer.judge_value === true }" type="button" @click="setJudge(true)"><strong>正确</strong></button>
          <button class="exercise-option" :class="{ selected: answer.judge_value === false }" type="button" @click="setJudge(false)"><strong>错误</strong></button>
        </div>
        <div v-else-if="current.type === 'fill_blank' || current.type === 'code_fill'" class="exercise-blank">
          <label>答案 <input :value="answer.blanks[0] ?? ''" @input="setBlank(0, ($event.target as HTMLInputElement).value)" /></label>
        </div>
        <p v-else class="helper-copy">本阶段暂不支持该题型在线评分。</p>
        <footer class="exercise-controls">
          <button class="secondary-action" type="button" :disabled="store.currentIndex === 0" @click="store.selectIndex(store.currentIndex - 1)">上一题</button>
          <button class="secondary-action" type="button" :disabled="store.currentIndex >= store.items.length - 1" @click="store.selectIndex(store.currentIndex + 1)">下一题</button>
          <button class="primary-action" type="button" :disabled="store.saving" @click="submit">{{ store.saving ? "正在提交…" : "提交整卷" }}</button>
        </footer>
      </section>
      <button class="quiet-button quiet-button--danger" type="button" @click="abandon">放弃练习</button>
    </template>
  </section>
</template>
