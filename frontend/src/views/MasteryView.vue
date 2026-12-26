<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { getMasteryHistory, getMasteryOverview, type MasteryHistory, type MasteryOverview } from "@/api/mastery";
import { ApiError } from "@/api/http";
import { bloomLabel } from "@/utils/displayLabels";

const overview = ref<MasteryOverview | null>(null);
const selectedSubject = ref("");
const onlyCandidates = ref(false);
const pointQuery = ref("");
const error = ref("");
const loading = ref(true);
const history = ref<MasteryHistory | null>(null);
const historyPoint = ref<{ id: string; name: string } | null>(null);
const historyError = ref("");
const historyLoading = ref(false);
const historyPage = ref(1);
const subjects = computed(() => overview.value?.subjects.filter((subject) => !selectedSubject.value || subject.id === selectedSubject.value) ?? []);
const masterySummary = computed(() => {
  const points = overview.value?.subjects.flatMap((subject) => subject.knowledge_points) ?? [];
  const total = points.length;
  const answered = points.filter((point) => point.answered_count > 0);
  const average = answered.length
    ? Math.round((answered.reduce((sum, point) => sum + point.overall, 0) / answered.length) * 100)
    : 0;
  return {
    total,
    average,
    answered: answered.length,
    mastered: answered.filter((point) => point.overall >= 0.6).length,
    weak: answered.filter((point) => point.overall < 0.6).length,
    unlearned: total - answered.length,
  };
});
async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try { overview.value = await getMasteryOverview(); }
  catch (reason) { error.value = reason instanceof ApiError ? reason.message : "掌握度加载失败"; }
  finally { loading.value = false; }
}
function closeHistory(): void {
  historyPoint.value = null;
  historyError.value = "";
}
async function openHistory(id: string, name: string, page = 1): Promise<void> {
  historyPoint.value = { id, name };
  historyPage.value = page;
  historyError.value = "";
  historyLoading.value = true;
  try { history.value = await getMasteryHistory(id, page); }
  catch (reason) {
    historyError.value = reason instanceof ApiError ? reason.message : "历史加载失败，请稍后重试";
  } finally {
    historyLoading.value = false;
  }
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
function statusFor(point: { overall: number; answered_count: number }): {
  label: string;
  tone: string;
} {
  if (point.answered_count === 0) return { label: "未学习", tone: "idle" };
  if (point.overall >= 0.6) return { label: "已掌握", tone: "good" };
  return { label: "待加强", tone: "weak" };
}
onMounted(() => { void load(); });
</script>

<template>
  <section class="mastery-workspace">
    <header class="workspace-title-row mastery-head">
      <div>
        <h1>学情报告</h1>
        <p class="workspace-lead">基于每次练习的作答表现，观察各考点的掌握程度与薄弱环节。</p>
      </div>
    </header>

    <p v-if="loading && !overview" class="loading-line">正在加载学情报告…</p>
    <div v-if="error" class="mastery-load-error">
      <p class="form-notice" role="alert">{{ error }}</p>
      <button class="secondary-action" type="button" :disabled="loading" @click="load">
        重试
      </button>
    </div>

    <div v-if="overview" class="mastery-dashboard">
      <section class="kb-card mastery-overview-card" aria-label="掌握度概览">
        <div
          class="mastery-ring mastery-ring--lg"
          :style="{ '--progress': masterySummary.answered > 0 ? masterySummary.average : 0 }"
          role="img"
          :aria-label="`平均掌握度 ${masterySummary.answered > 0 ? `${masterySummary.average}%` : '暂无'}`"
        >
          <span>
            <strong>{{ masterySummary.answered > 0 ? `${masterySummary.average}%` : "—" }}</strong>
            <small>平均掌握度</small>
          </span>
        </div>
        <dl class="mastery-summary">
          <div class="mastery-summary__item mastery-summary__item--weak"><dt>待加强</dt><dd>{{ masterySummary.weak }}</dd></div>
          <div class="mastery-summary__item mastery-summary__item--good"><dt>已掌握</dt><dd>{{ masterySummary.mastered }}</dd></div>
          <div class="mastery-summary__item"><dt>未学习</dt><dd>{{ masterySummary.unlearned }}</dd></div>
        </dl>
      </section>
      <p class="helper-copy mastery-overview-note">
        平均掌握度按已作答考点计算：已作答 {{ masterySummary.answered }} / {{ masterySummary.total }} 个考点。
      </p>
    </div>

    <div class="mastery-filters">
      <label class="mastery-search">
        <span class="visually-hidden">搜索考点</span>
        <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="6.5" /><path d="m16 16 4 4" /></svg>
        <input
          v-model.trim="pointQuery"
          type="search"
          name="mastery-point-search"
          aria-label="搜索考点"
          placeholder="搜索考点名称或编码"
          autocomplete="off"
        />
      </label>
      <label class="mastery-course">
        <span class="visually-hidden">课程</span>
        <select v-model="selectedSubject" aria-label="选择课程">
          <option value="">全部课程</option>
          <option v-for="subject in overview?.subjects ?? []" :key="subject.id" :value="subject.id">{{ subject.name }}</option>
        </select>
      </label>
      <label class="mastery-check"><input v-model="onlyCandidates" type="checkbox" />仅看推荐候选</label>
      <span v-if="normalizedPointQuery" class="mastery-match-count">匹配 {{ visiblePointCount }} 个考点</span>
    </div>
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
            <header>
              <div class="mastery-card__title">
                <p class="section-label">{{ point.code }}</p>
                <h3>{{ point.name }}</h3>
              </div>
              <span class="mastery-pill" :class="`mastery-pill--${statusFor(point).tone}`">
                {{ statusFor(point).label }}
              </span>
            </header>
            <div class="mastery-card__body">
              <div
                class="mastery-ring mastery-ring--sm"
                :style="{ '--progress': Math.round(point.overall * 100) }"
                aria-hidden="true"
              >
                <span><strong>{{ Math.round(point.overall * 100) }}%</strong></span>
              </div>
              <div class="mastery-card__levels">
                <div v-for="level in point.levels" :key="level.bloom_level" class="mastery-level">
                  <div>
                    <span>{{ bloomLabel(level.bloom_level) }}</span>
                    <small>{{ Math.round(level.value * 100) }}%</small>
                  </div>
                  <div class="mastery-bar"><span :style="{ width: `${Math.round(level.value * 100)}%` }"></span></div>
                </div>
              </div>
            </div>
            <footer class="mastery-card__foot">
              <small>综合 · 已答 {{ point.answered_count }} 次</small>
              <button class="quiet-button" type="button" @click="openHistory(point.id, point.name)">查看历史</button>
            </footer>
          </article>
        </div>
      </section>
    </div>
    <div v-if="historyPoint" class="dialog-backdrop" @click.self="closeHistory">
      <aside class="kb-detail-drawer" role="dialog" aria-label="掌握度历史">
        <header class="workspace-section-heading"><div><p class="section-label">掌握度历史</p><h2>{{ historyPoint.name }}</h2></div><button class="quiet-button" type="button" @click="closeHistory">关闭</button></header>
        <p v-if="historyLoading" class="loading-line">正在加载掌握度历史…</p>
        <p v-else-if="historyError" class="form-notice" role="alert">{{ historyError }}</p>
        <p v-else-if="history?.items.length === 0" class="helper-copy">该考点还没有正式作答记录。</p>
        <article v-for="item in history?.items ?? []" :key="item.id" class="mastery-history-item">
          <strong>{{ bloomLabel(item.bloom_level) }} · {{ Math.round(item.before_value * 100) }}% → {{ Math.round(item.after_value * 100) }}%</strong>
          <span>滑窗正确率 {{ Math.round(item.window_rate * 100) }}% · {{ new Date(item.created_at).toLocaleString("zh-CN") }}</span>
        </article>
        <div v-if="history && history.total > history.size" class="pagination"><button class="secondary-action" :disabled="historyLoading || historyPage <= 1" @click="openHistory(historyPoint.id, historyPoint.name, historyPage - 1)">上一页</button><button class="secondary-action" :disabled="historyLoading || historyPage * history.size >= history.total" @click="openHistory(historyPoint.id, historyPoint.name, historyPage + 1)">下一页</button></div>
      </aside>
    </div>
  </section>
</template>
