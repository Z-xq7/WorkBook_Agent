<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { getMasteryHistory, getMasteryOverview, type MasteryHistory, type MasteryOverview } from "@/api/mastery";
import { ApiError } from "@/api/http";
import { bloomLabel } from "@/utils/displayLabels";

type Point = MasteryOverview["subjects"][number]["knowledge_points"][number];
interface LevelSummary {
  bloom_level: string;
  value: number;
}
interface ChapterCard {
  key: string;
  subjectName: string;
  chapterName: string;
  chapterCode: string;
  chapterSortOrder: number;
  points: Point[];
  overall: number;
  answered: number;
  levels: LevelSummary[];
}

const BLOOM_ORDER = ["remember", "understand", "apply", "analyze"];
const overview = ref<MasteryOverview | null>(null);
const selectedSubject = ref("");
const onlyCandidates = ref(false);
const pointQuery = ref("");
const error = ref("");
const loading = ref(true);
const history = ref<MasteryHistory | null>(null);
const historyChapter = ref<ChapterCard | null>(null);
const historyError = ref("");
const historyLoading = ref(false);

const subjectOptions = computed(() => overview.value?.subjects ?? []);
const allPoints = computed<Point[]>(() =>
  subjectOptions.value.flatMap((subject) => subject.knowledge_points),
);
const masterySummary = computed(() => {
  const points = allPoints.value;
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

function chapterOverall(points: Point[]): number {
  if (points.length === 0) return 0;
  return points.reduce((sum, point) => sum + point.overall, 0) / points.length;
}

function chapterLevels(points: Point[]): LevelSummary[] {
  const values = new Map<string, number[]>();
  for (const point of points) {
    for (const level of point.levels) {
      const list = values.get(level.bloom_level) ?? [];
      list.push(level.value);
      values.set(level.bloom_level, list);
    }
  }
  const order = [
    ...BLOOM_ORDER.filter((bloom) => values.has(bloom)),
    ...[...values.keys()].filter((bloom) => !BLOOM_ORDER.includes(bloom)),
  ];
  return order.map((bloom) => {
    const list = values.get(bloom) ?? [];
    return {
      bloom_level: bloom,
      value: list.length ? list.reduce((sum, value) => sum + value, 0) / list.length : 0,
    };
  });
}

const chapters = computed<ChapterCard[]>(() => {
  const map = new Map<string, ChapterCard>();
  for (const subject of subjectOptions.value) {
    for (const point of subject.knowledge_points) {
      const key = point.chapter_id ? `${subject.id}:${point.chapter_id}` : `${subject.id}:point:${point.id}`;
      let card = map.get(key);
      if (!card) {
        card = {
          key,
          subjectName: subject.name,
          chapterName: point.chapter_name ?? point.name,
          chapterCode: point.chapter_code ?? point.code,
          chapterSortOrder: point.chapter_sort_order ?? 0,
          points: [],
          overall: 0,
          answered: 0,
          levels: [],
        };
        map.set(key, card);
      }
      card.points.push(point);
    }
  }
  return [...map.values()]
    .map((card) => ({
      ...card,
      overall: chapterOverall(card.points),
      answered: card.points.reduce((sum, point) => sum + point.answered_count, 0),
      levels: chapterLevels(card.points),
    }))
    .sort((a, b) => a.chapterSortOrder - b.chapterSortOrder || a.chapterCode.localeCompare(b.chapterCode) || a.subjectName.localeCompare(b.subjectName));
});

const normalizedPointQuery = computed(() => pointQuery.value.trim().toLowerCase());

function pointMatches(point: Point, keyword: string): boolean {
  return (
    point.name.toLowerCase().includes(keyword) ||
    point.code.toLowerCase().includes(keyword)
  );
}

function visiblePoints(card: ChapterCard): Point[] {
  const keyword = normalizedPointQuery.value;
  const chapterMatches =
    keyword.length > 0 &&
    (card.chapterName.toLowerCase().includes(keyword) ||
      card.chapterCode.toLowerCase().includes(keyword));
  return card.points.filter((point) => {
    if (onlyCandidates.value && !point.is_recommendation_candidate) return false;
    if (!keyword || chapterMatches) return true;
    return pointMatches(point, keyword);
  });
}

const visibleChapters = computed(() => {
  const subject = selectedSubject.value;
  return chapters.value
    .filter((card) => !subject || card.key.startsWith(`${subject}:`))
    .map((card) => ({ card, points: visiblePoints(card) }))
    .filter((entry) => entry.points.length > 0);
});
const visiblePointCount = computed(() =>
  visibleChapters.value.reduce((total, entry) => total + entry.points.length, 0),
);

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try { overview.value = await getMasteryOverview(); }
  catch (reason) { error.value = reason instanceof ApiError ? reason.message : "掌握度加载失败"; }
  finally { loading.value = false; }
}

function closeHistory(): void {
  historyChapter.value = null;
  history.value = null;
  historyError.value = "";
}

async function openHistory(card: ChapterCard): Promise<void> {
  historyChapter.value = card;
  history.value = null;
  historyError.value = "";
  historyLoading.value = true;
  try {
    const activePoints = card.points.filter((point) => point.answered_count > 0);
    if (activePoints.length === 0) {
      history.value = { items: [], total: 0, page: 1, size: 20 };
      return;
    }
    const results = await Promise.all(
      activePoints.map((point) => getMasteryHistory(point.id, 1, 20)),
    );
    const items = results
      .flatMap((result) => result.items)
      .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
    history.value = { items, total: items.length, page: 1, size: 20 };
  } catch (reason) {
    historyError.value = reason instanceof ApiError ? reason.message : "历史加载失败，请稍后重试";
  } finally {
    historyLoading.value = false;
  }
}

onMounted(() => { void load(); });
</script>

<template>
  <section class="mastery-workspace">
    <header class="workspace-title-row mastery-head">
      <div>
        <h1>学情报告</h1>
        <p class="workspace-lead">按章节与认知层次，查看你的真实掌握情况。</p>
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
        <div class="mastery-overview-copy">
          <strong>已评估 {{ masterySummary.total }} 个考点</strong>
          <p>已作答 {{ masterySummary.answered }} 个 · 待加强 {{ masterySummary.weak }} 个</p>
        </div>
        <dl class="mastery-summary">
          <div class="mastery-summary__item mastery-summary__item--weak"><dt>薄弱考点</dt><dd>{{ masterySummary.weak }}</dd></div>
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
          placeholder="搜索章节、考点名称或编码"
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
      v-if="normalizedPointQuery && visibleChapters.length === 0"
      class="helper-copy mastery-no-match"
    >
      没有匹配的考点，请调整关键词或取消“仅看推荐候选”。
    </p>
    <div v-if="visibleChapters.length > 0" class="mastery-chapters mastery-grid">
      <article v-for="entry in visibleChapters" :key="entry.card.key" class="kb-card mastery-card mastery-chapter-card">
        <header class="mastery-chapter-card__head">
          <div>
            <h2>{{ entry.card.chapterName }}</h2>
            <p class="helper-copy">
              {{ entry.card.subjectName }}
              <template v-if="entry.card.chapterSortOrder > 0">· 第 {{ entry.card.chapterSortOrder }} 章</template>
              · {{ entry.card.points.length }} 个考点
            </p>
          </div>
          <span class="tag">{{ entry.card.chapterCode }}</span>
        </header>
        <div class="mastery-chapter-card__levels">
          <div v-for="level in entry.card.levels" :key="level.bloom_level" class="mastery-level">
            <div>
              <span>{{ bloomLabel(level.bloom_level) }}</span>
              <small>{{ percent(level.value) }}</small>
            </div>
            <div class="mastery-bar"><span :style="{ width: `${Math.round(level.value * 100)}%` }"></span></div>
          </div>
        </div>
        <p class="visually-hidden">
          章节考点：{{ entry.card.points.map((point) => point.name).join("、") }}
        </p>
        <footer class="mastery-chapter-card__foot">
          <div>
            <small>综合掌握度</small>
            <strong>{{ percent(entry.card.overall) }}</strong>
          </div>
          <button class="quiet-button" type="button" @click="openHistory(entry.card)">
            查看历史 ›
          </button>
        </footer>
      </article>
    </div>
    <div v-if="historyChapter" class="dialog-backdrop" @click.self="closeHistory">
      <aside class="kb-detail-drawer" role="dialog" aria-label="掌握度历史">
        <header class="workspace-section-heading">
          <div>
            <p class="section-label">掌握度历史</p>
            <h2>{{ historyChapter.chapterName }}</h2>
          </div>
          <button class="quiet-button" type="button" @click="closeHistory">关闭</button>
        </header>
        <p v-if="historyLoading" class="loading-line">正在加载掌握度历史…</p>
        <p v-else-if="historyError" class="form-notice" role="alert">{{ historyError }}</p>
        <p v-else-if="history && history.items.length === 0" class="helper-copy">
          该章节还没有正式作答记录。
        </p>
        <article v-for="item in history?.items ?? []" :key="item.id" class="mastery-history-item">
          <strong>{{ item.knowledge_point_name }} · {{ bloomLabel(item.bloom_level) }} · {{ Math.round(item.before_value * 100) }}% → {{ Math.round(item.after_value * 100) }}%</strong>
          <span>滑窗正确率 {{ Math.round(item.window_rate * 100) }}% · {{ new Date(item.created_at).toLocaleString("zh-CN") }}</span>
        </article>
      </aside>
    </div>
  </section>
</template>
