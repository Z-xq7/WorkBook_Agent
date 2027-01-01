<script setup lang="ts">
import { onMounted, ref } from "vue";

import { listTree } from "@/api/knowledge";
import { listAdminPresetPapers } from "@/api/presetPapers";
import { getQuestionStats } from "@/api/questionStats";
import { listReviewQueue } from "@/api/review";

const subjectCount = ref<number | null>(null);
const pointCount = ref<number | null>(null);
const pendingReviewCount = ref<number | null>(null);
const revisionCount = ref<number | null>(null);
const questionTotal = ref<number | null>(null);
const pendingPublic = ref<number | null>(null);
const pendingFeedbackCount = ref<number | null>(null);
const presetTotal = ref<number | null>(null);
const maintenanceCount = ref<number | null>(null);

async function loadStats(): Promise<void> {
  const [treeResult, reviewResult, presetResult, maintenanceResult] =
    await Promise.allSettled([
      listTree(true),
      listReviewQueue({ queue: "pending", page: 1, size: 1, sort: "quality_desc" }),
      listAdminPresetPapers({ page: 1, size: 1 }),
      listAdminPresetPapers({ page: 1, size: 1, status: "maintenance" }),
    ]);

  if (treeResult.status === "fulfilled") {
    const activeSubjects = treeResult.value.subjects.filter(
      (subject) => subject.is_active,
    );
    subjectCount.value = activeSubjects.length;
    pointCount.value = activeSubjects.reduce(
      (total, subject) =>
        total +
        (subject.chapters ?? [])
          .filter((chapter) => chapter.is_active)
          .reduce(
            (chapterTotal, chapter) =>
              chapterTotal +
              (chapter.knowledge_points ?? []).filter(
                (point) => point.is_active,
              ).length,
            0,
          ),
      0,
    );
    if (activeSubjects.length === 0) {
      questionTotal.value = 0;
      pendingPublic.value = 0;
      pendingFeedbackCount.value = 0;
    } else {
      const statsResults = await Promise.allSettled(
        activeSubjects.map((subject) => getQuestionStats(subject.id)),
      );
      if (statsResults.every((result) => result.status === "fulfilled")) {
        questionTotal.value = statsResults.reduce(
          (total, result) =>
            total +
            (result.status === "fulfilled" ? result.value.overview.pool_total : 0),
          0,
        );
        pendingPublic.value = statsResults.reduce(
          (total, result) =>
            total +
            (result.status === "fulfilled"
              ? result.value.overview.pending_public
              : 0),
          0,
        );
        pendingFeedbackCount.value = statsResults.reduce(
          (total, result) =>
            total +
            (result.status === "fulfilled"
              ? result.value.overview.pending_feedback
              : 0),
          0,
        );
      } else {
        questionTotal.value = null;
        pendingPublic.value = null;
        pendingFeedbackCount.value = null;
      }
    }
  }
  if (reviewResult.status === "fulfilled") {
    pendingReviewCount.value = reviewResult.value.counts.pending;
    revisionCount.value = reviewResult.value.counts.revision;
  }
  if (presetResult.status === "fulfilled") {
    presetTotal.value = presetResult.value.total;
  }
  if (maintenanceResult.status === "fulfilled") {
    maintenanceCount.value = maintenanceResult.value.total;
  }
}

onMounted(() => {
  void loadStats();
});
</script>

<template>
  <section class="workspace-view admin-home" aria-labelledby="admin-title">
    <header class="workspace-title-row admin-home__head">
      <div>
        <h1 id="admin-title">管理首页</h1>
      </div>
    </header>

    <section class="admin-todo" aria-label="待办事项">
      <div class="admin-todo__head">
        <h2>待办事项</h2>
        <span>按先后顺序处理</span>
      </div>
      <div class="admin-todo-grid">
        <RouterLink
          class="admin-todo-card"
          :class="{ 'admin-todo-card--clear': pendingReviewCount === 0 }"
          to="/admin/review"
        >
          <span class="admin-todo-card__head">
            <span class="admin-todo-card__label">待审核题目</span>
            <span v-if="pendingReviewCount === 0" class="admin-todo-card__clear-tag">已清空</span>
          </span>
          <strong class="admin-todo-card__value">{{ pendingReviewCount === null ? "—" : pendingReviewCount }}</strong>
          <span class="admin-todo-card__meta">复核池 {{ revisionCount === null ? "—" : revisionCount }} 道</span>
          <span class="admin-todo-card__cta">去审核 →</span>
        </RouterLink>

        <RouterLink
          class="admin-todo-card"
          :class="{ 'admin-todo-card--clear': pendingFeedbackCount === 0 }"
          to="/admin/review?queue=revision"
        >
          <span class="admin-todo-card__head">
            <span class="admin-todo-card__label">待处理反馈</span>
            <span v-if="pendingFeedbackCount === 0" class="admin-todo-card__clear-tag">已清空</span>
          </span>
          <strong class="admin-todo-card__value">{{ pendingFeedbackCount === null ? "—" : pendingFeedbackCount }}</strong>
          <span class="admin-todo-card__meta">有效题目上的待处理反馈</span>
          <span class="admin-todo-card__cta">去处理 →</span>
        </RouterLink>

        <RouterLink
          class="admin-todo-card"
          :class="{ 'admin-todo-card--clear': maintenanceCount === 0 }"
          to="/admin/preset-papers?status=maintenance"
        >
          <span class="admin-todo-card__head">
            <span class="admin-todo-card__label">维护中预置卷</span>
            <span v-if="maintenanceCount === 0" class="admin-todo-card__clear-tag">已清空</span>
          </span>
          <strong class="admin-todo-card__value">{{ maintenanceCount === null ? "—" : maintenanceCount }}</strong>
          <span class="admin-todo-card__meta">已上架后进入维护的预置卷</span>
          <span class="admin-todo-card__cta">去查看 →</span>
        </RouterLink>
      </div>
    </section>

    <section class="admin-stats-section" aria-labelledby="admin-stats-title">
      <h2 id="admin-stats-title" class="admin-section-title">数据概览</h2>
      <div class="admin-stats">
      <article class="admin-stat-card admin-stat-card--blue">
        <div class="admin-stat-card__top">
          <span class="admin-stat-card__icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5" /><path d="M12 12V3.5M12 12l7.4 4.2" /></svg>
          </span>
          <span class="admin-stat-card__label">知识体系</span>
        </div>
        <strong class="admin-stat-card__value">{{ pointCount === null ? "—" : pointCount }}</strong>
        <p class="admin-stat-card__meta">个考点 · {{ subjectCount === null ? "—" : subjectCount }} 门启用课程</p>
      </article>

      <article class="admin-stat-card admin-stat-card--amber">
        <div class="admin-stat-card__top">
          <span class="admin-stat-card__icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 5.2A2.2 2.2 0 0 1 7.2 3H19v18H7.2A2.2 2.2 0 0 1 5 18.8z" /><path d="M5 18.8A2.2 2.2 0 0 1 7.2 16.6H19" /><path d="M9 7.2h6" /></svg>
          </span>
          <span class="admin-stat-card__label">题库总量</span>
        </div>
        <strong class="admin-stat-card__value">{{ questionTotal === null ? "—" : questionTotal }}</strong>
        <p class="admin-stat-card__meta">道题目 · 待公共化 {{ pendingPublic ?? "—" }} 道</p>
      </article>

      <article class="admin-stat-card admin-stat-card--green">
        <div class="admin-stat-card__top">
          <span class="admin-stat-card__icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3.8 8.5 4.7-8.5 4.7-8.5-4.7z" /><path d="m4 12.2 8 4.4 8-4.4" /><path d="m4 16.2 8 4.4 8-4.4" /></svg>
          </span>
          <span class="admin-stat-card__label">预置练习卷</span>
        </div>
        <strong class="admin-stat-card__value">{{ presetTotal === null ? "—" : presetTotal }}</strong>
        <p class="admin-stat-card__meta">份预置卷 · 四类卷种统一维护</p>
      </article>
      </div>
    </section>

    <section class="admin-modules" aria-labelledby="admin-modules-title">
      <h2 id="admin-modules-title">管理模块</h2>
      <div class="admin-module-grid">
        <article class="admin-module-card admin-module-card--blue">
          <div class="admin-module-card__head">
            <span class="admin-module-card__icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4.2a2 2 0 1 0 0 4 2 2 0 0 0 0-4z" /><path d="M5.2 16a2 2 0 1 0 0 4 2 2 0 0 0 0-4z" /><path d="M18.8 16a2 2 0 1 0 0 4 2 2 0 0 0 0-4z" /><path d="M12 8.2v3.6M10.2 13.4 7 16M13.8 13.4 17 16" /></svg>
            </span>
          </div>
          <h3>知识体系管理</h3>
          <RouterLink class="admin-module-card__link" to="/admin/knowledge">
            进入知识体系管理 <span aria-hidden="true">→</span>
          </RouterLink>
        </article>

        <article class="admin-module-card admin-module-card--violet">
          <div class="admin-module-card__head">
            <span class="admin-module-card__icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 6.2c2.9-1.3 5.7-1.3 8.5 0 2.8-1.3 5.6-1.3 8.5 0v12c-2.9-1.3-5.7-1.3-8.5 0-2.8-1.3-5.6-1.3-8.5 0z" /><path d="M12 6.2v12" /></svg>
            </span>
          </div>
          <h3>课程知识库</h3>
          <RouterLink class="admin-module-card__link" to="/admin/knowledge-base">
            进入课程知识库 <span aria-hidden="true">→</span>
          </RouterLink>
        </article>

        <article class="admin-module-card admin-module-card--pink">
          <div class="admin-module-card__head">
            <span class="admin-module-card__icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M8.5 4.5h7v2.6h-7z" /><path d="M6.5 5.7H4.5v14.3h15V5.7h-2" /><path d="m9 13 2 2 4-4" /></svg>
            </span>
          </div>
          <h3>题目审核与治理</h3>
          <div class="admin-module-card__actions">
            <RouterLink class="admin-module-card__link" to="/admin/review">
              进入审核队列 <span aria-hidden="true">→</span>
            </RouterLink>
            <RouterLink class="admin-module-card__sublink" to="/admin/question-stats">
              查看题库统计
            </RouterLink>
          </div>
        </article>

        <article class="admin-module-card admin-module-card--green">
          <div class="admin-module-card__head">
            <span class="admin-module-card__icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m12 3.8 8.5 4.7-8.5 4.7-8.5-4.7z" /><path d="m4 12.2 8 4.4 8-4.4" /><path d="m4 16.2 8 4.4 8-4.4" /></svg>
            </span>
          </div>
          <h3>预置卷管理</h3>
          <RouterLink class="admin-module-card__link" to="/admin/preset-papers">
            进入预置卷管理 <span aria-hidden="true">→</span>
          </RouterLink>
        </article>

        <article class="admin-module-card admin-module-card--amber">
          <div class="admin-module-card__head">
            <span class="admin-module-card__icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5h16" /><path d="M7.5 16V9.5" /><path d="M12 16V5.5" /><path d="M16.5 16v-3.5" /></svg>
            </span>
          </div>
          <h3>用量与运行参数</h3>
          <RouterLink class="admin-module-card__link" to="/admin/usage">
            查看用量与参数 <span aria-hidden="true">→</span>
          </RouterLink>
        </article>
      </div>
    </section>
  </section>
</template>
