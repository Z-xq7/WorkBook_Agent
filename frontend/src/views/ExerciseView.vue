<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";

import { QUESTION_TYPE_LABELS } from "@/api/generation";
import { PRESET_SOURCE_LABELS } from "@/api/presetPapers";
import { useExerciseStore } from "@/stores/exercise";

const route = useRoute();
const router = useRouter();
const store = useExerciseStore();
const current = computed(() => store.currentItem);
const sourceLabel = computed(() => {
  const source = current.value?.paper_source;
  if (source === "preset" || source === "personal_weak") {
    return PRESET_SOURCE_LABELS[source];
  }
  return "";
});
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
  const blanks = Array.from(
    { length: current.value.blank_count ?? 1 },
    (_, position) => answer.value.blanks[position] ?? "",
  );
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
onBeforeUnmount(() => { void store.flushPending(); });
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
      <section v-if="store.detail.status !== 'ongoing'" class="kb-card exercise-question">
        <h2>{{ store.detail.status === "abandoned" ? "练习已放弃" : "练习当前不可作答" }}</h2>
        <p class="helper-copy">该练习不会计分，题目与历史快照仍保留在题库中。</p>
        <RouterLink class="secondary-action" to="/history">返回练习记录</RouterLink>
      </section>
      <section v-else-if="current" class="kb-card exercise-question">
        <header class="workspace-section-heading"><div><p class="section-label">{{ current.seq }} / {{ store.items.length }} · {{ QUESTION_TYPE_LABELS[current.type] ?? current.type }}<span v-if="sourceLabel" class="tag indigo exercise-source-tag">{{ sourceLabel }}</span></p><h2>第 {{ current.seq }} 题</h2></div><button class="quiet-button" type="button" @click="store.toggleMark()">{{ store.marks[current.id] ? "取消标记" : "标记疑难" }}</button></header>
        <h3>{{ current.stem }}</h3>
        <fieldset v-if="current.type === 'judge'" class="exercise-options">
          <legend class="visually-hidden">请选择判断结果</legend>
          <label class="exercise-option" :class="{ selected: answer.judge_value === true }"><input type="radio" name="judge-answer" :checked="answer.judge_value === true" @change="setJudge(true)" /><strong>正确</strong></label>
          <label class="exercise-option" :class="{ selected: answer.judge_value === false }"><input type="radio" name="judge-answer" :checked="answer.judge_value === false" @change="setJudge(false)" /><strong>错误</strong></label>
        </fieldset>
        <fieldset v-else-if="current.options.length" class="exercise-options">
          <legend class="visually-hidden">请选择答案</legend>
          <label v-for="option in current.options" :key="option.key" class="exercise-option" :class="{ selected: answer.keys.includes(option.key) }">
            <input :type="current.type === 'multiple_choice' ? 'checkbox' : 'radio'" :name="`answer-${current.id}`" :checked="answer.keys.includes(option.key)" @change="toggleOption(option.key)" />
            <span><strong>{{ option.key }}</strong> {{ option.text }}</span>
          </label>
        </fieldset>
        <fieldset v-else-if="current.type === 'fill_blank' || current.type === 'code_fill'" class="exercise-blank">
          <legend class="visually-hidden">请填写答案</legend>
          <label v-for="index in current.blank_count ?? 1" :key="index">
            第 {{ index }} 空
            <textarea
              v-if="current.type === 'code_fill'"
              :value="answer.blanks[index - 1] ?? ''"
              :aria-label="`第 ${index} 空`"
              class="exercise-code-input"
              rows="4"
              spellcheck="false"
              @input="setBlank(index - 1, ($event.target as HTMLTextAreaElement).value)"
            />
            <input
              v-else
              :value="answer.blanks[index - 1] ?? ''"
              :aria-label="`第 ${index} 空`"
              @input="setBlank(index - 1, ($event.target as HTMLInputElement).value)"
            />
          </label>
        </fieldset>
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
