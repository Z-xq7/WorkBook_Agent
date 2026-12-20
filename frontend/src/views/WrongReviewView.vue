<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ApiError } from "@/api/http";
import { finishReview, listWrong, removeWrong, setFavorite, todayReviews, type ReviewItem, type WrongQuestion } from "@/api/wrongReview";

const tab = ref<"wrong" | "today">("wrong");
const wrong = ref<WrongQuestion[]>([]);
const reviews = ref<ReviewItem[]>([]);
const error = ref("");
const notice = ref("");
const selected = ref<Record<string, string[]>>({});
const started = ref<Record<string, number>>({});
const keys = ref<Record<string, string>>({});
const statusLabels: Record<string, string> = { active: "待复习", mastered: "已掌握", removed: "已移除" };
async function load(): Promise<void> {
  error.value = "";
  try {
    if (tab.value === "wrong") wrong.value = (await listWrong()).items;
    else reviews.value = (await todayReviews()).items;
  } catch (reason) { error.value = reason instanceof ApiError ? reason.message : "加载失败"; }
}
async function favorite(item: WrongQuestion): Promise<void> { await setFavorite(item.id, !item.is_favorite); await load(); }
async function remove(item: WrongQuestion): Promise<void> {
  if (!window.confirm("确定从错题本移除吗？此操作不影响掌握度。")) return;
  await removeWrong(item.id); notice.value = "已从错题本移除"; await load();
}
function choose(planId: string, key: string): void {
  if (!started.value[planId]) started.value[planId] = Date.now();
  selected.value[planId] = [key];
}
async function submitReview(item: ReviewItem): Promise<void> {
  const answer = selected.value[item.plan_id] ?? [];
  if (!answer.length) { error.value = "请先选择答案"; return; }
  keys.value[item.plan_id] ??= crypto.randomUUID().replaceAll("-", "");
  const result = await finishReview(item.plan_id, keys.value[item.plan_id], { keys: answer }, Date.now() - (started.value[item.plan_id] ?? Date.now()));
  notice.value = result.is_correct ? `回答正确 · ${result.wrong_status === "mastered" ? "已移出错题本" : `下次复习 ${result.next_due_date}`}` : `回答错误 · 下次复习 ${result.next_due_date}`;
  await load();
}
async function switchTab(next: "wrong" | "today"): Promise<void> { tab.value = next; notice.value = ""; await load(); }
onMounted(() => { void load(); });
</script>

<template>
  <section class="exercise-workspace">
    <p class="section-label">错题与间隔复习</p><h1>错题复习</h1>
    <div class="review-tabs" role="tablist"><button type="button" role="tab" :aria-selected="tab === 'wrong'" :class="{ active: tab === 'wrong' }" @click="switchTab('wrong')">错题本</button><button type="button" role="tab" :aria-selected="tab === 'today'" :class="{ active: tab === 'today' }" @click="switchTab('today')">今日复习</button></div>
    <p v-if="error" class="form-notice" role="alert">{{ error }}</p><p v-if="notice" class="review-notice" role="status">{{ notice }}</p>
    <template v-if="tab === 'wrong'">
      <article v-for="item in wrong" :key="item.id" class="kb-card wrong-card" :class="{ 'wrong-card--unavailable': !item.question_available }">
        <header><span class="tag red">错 {{ item.wrong_count }} 次</span><span v-if="!item.question_available" class="tag">题目已下架</span><span class="tag indigo">{{ statusLabels[item.status] ?? item.status }}</span></header>
        <h2>{{ item.stem }}</h2><p v-for="option in item.options" :key="option.key">{{ option.key }}. {{ option.text }}</p>
        <p>正确答案：{{ JSON.stringify(item.correct_answer) }} · 解析：{{ item.analysis }}</p>
        <footer><button class="secondary-action" type="button" @click="favorite(item)">{{ item.is_favorite ? "取消收藏" : "收藏" }}</button><button class="quiet-button quiet-button--danger" type="button" @click="remove(item)">移出错题本</button></footer>
      </article>
      <p v-if="wrong.length === 0" class="helper-copy">还没有错题，继续保持。</p>
    </template>
    <template v-else>
      <article v-for="item in reviews" :key="item.plan_id" class="kb-card wrong-card">
        <p class="section-label">第 {{ item.round }} 轮 · 到期 {{ item.due_date }}</p><h2>{{ item.stem }}</h2>
        <fieldset class="exercise-options"><legend class="visually-hidden">选择答案</legend><label v-for="option in item.options" :key="option.key" class="exercise-option" :class="{ selected: selected[item.plan_id]?.includes(option.key) }"><input type="radio" :name="`review-${item.plan_id}`" @change="choose(item.plan_id, option.key)" /><span><strong>{{ option.key }}</strong> {{ option.text }}</span></label></fieldset>
        <button class="primary-action" type="button" @click="submitReview(item)">提交复习</button>
      </article>
      <p v-if="reviews.length === 0" class="helper-copy">今天没有到期复习。</p>
    </template>
  </section>
</template>
