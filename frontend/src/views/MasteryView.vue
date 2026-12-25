<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { getMasteryHistory, getMasteryOverview, type MasteryHistory, type MasteryOverview } from "@/api/mastery";
import { ApiError } from "@/api/http";

const bloomLabels: Record<string, string> = { remember: "记忆", understand: "理解", apply: "应用", analyze: "分析" };
const overview = ref<MasteryOverview | null>(null);
const selectedSubject = ref("");
const onlyCandidates = ref(false);
const pointQuery = ref("");
const error = ref("");
const history = ref<MasteryHistory | null>(null);
const historyPoint = ref<{ id: string; name: string } | null>(null);
const historyPage = ref(1);
const subjects = computed(() => overview.value?.subjects.filter((subject) => !selectedSubject.value || subject.id === selectedSubject.value) ?? []);
const masterySummary = computed(() => {
  const points = overview.value?.subjects.flatMap((subject) => subject.knowledge_points) ?? [];
  const total = points.length;
  const average = total
    ? Math.round((points.reduce((sum, point) => sum + point.overall, 0) / total) * 100)
    : 0;
  return {
    total,
    average,
    answered: points.filter((point) => point.answered_count > 0).length,
    candidates: points.filter((point) => point.is_recommendation_candidate).length,
  };
});
async function load(): Promise<void> {
  error.value = "";
  try { overview.value = await getMasteryOverview(); }
  catch (reason) { error.value = reason instanceof ApiError ? reason.message : "掌握度加载失败"; }
}
async function openHistory(id: string, name: string, page = 1): Promise<void> {
  historyPoint.value = { id, name };
  historyPage.value = page;
  try { history.value = await getMasteryHistory(id, page); }
  catch { error.value = "历史加载失败"; }
}
const normalizedPointQuery = computed(() => pointQuery.value.trim().toLowerCase());
function visiblePoints(subject: MasteryOverview["subjects"][number]) {
  const keyword = normalizedPointQuery.value;
  return subject.knowledge_points.filter(
    (point) =>
      (!onlyCandidates.value || point.is_recommendation_candidate) &&
      (!keyword ||
        point.name.toLowerCase().includes(keyword) ||
        point.code.toLowerCase().includes(keyword)),
  );
}
const visibleSubjects = computed(() =>
  subjects.value
    .map((subject) => ({
      ...subject,
      knowledge_points: visiblePoints(subject),
    }))
    .filter((subject) => subject.knowledge_points.length > 0),
);
const visiblePointCount = computed(() =>
  visibleSubjects.value.reduce(
    (total, subject) => total + subject.knowledge_points.length,
    0,
  ),
);
onMounted(() => { void load(); });
</script>

<template>
  <section class="mastery-workspace">
    <header class="home-hero mastery-hero">
      <div class="home-hero__copy">
        <p class="section-label">学情分析</p>
        <h1>分层掌握度</h1>
        <p class="workspace-lead">每个考点按 Bloom 层次独立计量；80% 为饱和、60% 以下进入推荐候选、40% 以下进入归因候选。</p>
      </div>
      <dl v-if="overview" class="mastery-summary" aria-label="掌握度概览">
        <div><dt>考点总数</dt><dd>{{ masterySummary.total }}</dd></div>
        <div><dt>平均掌握度</dt><dd>{{ masterySummary.average }}%</dd></div>
        <div><dt>已作答考点</dt><dd>{{ masterySummary.answered }}</dd></div>
        <div><dt>推荐候选</dt><dd>{{ masterySummary.candidates }}</dd></div>
      </dl>
    </header>
    <div class="mastery-filters">
      <label class="knowledge-field"><span>课程</span><select v-model="selectedSubject"><option value="">全部课程</option><option v-for="subject in overview?.subjects ?? []" :key="subject.id" :value="subject.id">{{ subject.name }}</option></select></label>
      <label class="mastery-search">
        <span class="visually-hidden">搜索考点</span>
        <input
          v-model.trim="pointQuery"
          type="search"
          name="mastery-point-search"
          aria-label="搜索考点"
          placeholder="搜索考点名称或编码"
          autocomplete="off"
        />
      </label>
      <label class="mastery-check"><input v-model="onlyCandidates" type="checkbox" />仅看推荐候选</label>
      <span v-if="normalizedPointQuery" class="mastery-match-count">匹配 {{ visiblePointCount }} 个考点</span>
    </div>
    <p v-if="error" class="form-notice" role="alert">{{ error }}</p>
    <p
      v-if="normalizedPointQuery && visibleSubjects.length === 0"
      class="helper-copy mastery-no-match"
    >
      没有匹配的考点，请调整关键词或取消“仅看推荐候选”。
    </p>
    <div v-if="visibleSubjects.length > 0" class="mastery-scroll">
      <section v-for="subject in visibleSubjects" :key="subject.id" class="mastery-subject">
        <h2>{{ subject.name }}</h2>
        <div class="mastery-grid">
          <article v-for="point in subject.knowledge_points" :key="point.id" class="kb-card mastery-card">
            <header><div><p class="section-label">{{ point.code }}</p><h3>{{ point.name }}</h3></div><button class="quiet-button" type="button" @click="openHistory(point.id, point.name)">查看历史</button></header>
            <div class="mastery-overall"><strong>{{ Math.round(point.overall * 100) }}%</strong><span>综合 · 已答 {{ point.answered_count }} 次</span></div>
            <div v-for="level in point.levels" :key="level.bloom_level" class="mastery-level">
              <div><span>{{ bloomLabels[level.bloom_level] }}</span><small>{{ level.answered_count === 0 ? "尚未作答 · 初值 30%" : `${Math.round(level.value * 100)}% · 版本 ${level.version}` }}</small></div>
              <div class="mastery-bar"><span :style="{ width: `${Math.round(level.value * 100)}%` }"></span></div>
            </div>
          </article>
        </div>
      </section>
    </div>
    <div v-if="historyPoint" class="dialog-backdrop" @click.self="historyPoint = null">
      <aside class="kb-detail-drawer" role="dialog" aria-label="掌握度历史">
        <header class="workspace-section-heading"><div><p class="section-label">掌握度历史</p><h2>{{ historyPoint.name }}</h2></div><button class="quiet-button" type="button" @click="historyPoint = null">关闭</button></header>
        <p v-if="history?.items.length === 0" class="helper-copy">该考点还没有正式作答记录。</p>
        <article v-for="item in history?.items ?? []" :key="item.id" class="mastery-history-item">
          <strong>{{ bloomLabels[item.bloom_level] }} · {{ Math.round(item.before_value * 100) }}% → {{ Math.round(item.after_value * 100) }}%</strong>
          <span>滑窗正确率 {{ Math.round(item.window_rate * 100) }}% · {{ new Date(item.created_at).toLocaleString("zh-CN") }}</span>
        </article>
        <div v-if="history && history.total > history.size" class="pagination"><button class="secondary-action" :disabled="historyPage <= 1" @click="openHistory(historyPoint.id, historyPoint.name, historyPage - 1)">上一页</button><button class="secondary-action" :disabled="historyPage * history.size >= history.total" @click="openHistory(historyPoint.id, historyPoint.name, historyPage + 1)">下一页</button></div>
      </aside>
    </div>
  </section>
</template>
