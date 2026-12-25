<script setup lang="ts">
</script>

<template>
  <section class="workspace-view admin-home" aria-labelledby="admin-title">
    <header class="home-hero">
      <div class="home-hero__copy">
        <p class="section-label">管理空间</p>
        <h1 id="admin-title">管理后台已就绪</h1>
        <p class="workspace-lead">
          维护课程知识体系、审核题目、查看题库质量统计并编排预置练习卷。
        </p>
      </div>
      <div class="home-hero__badge home-hero__badge--admin" aria-hidden="true">
        <span>WorkBook</span>
        <strong>管理后台</strong>
      </div>
    </header>

    <div class="admin-home-grid">
      <section class="status-card">
        <div class="status-card__top">
          <span class="entry-icon entry-icon--blue" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 4.2a2 2 0 1 0 0 4 2 2 0 0 0 0-4z" />
              <path d="M5.2 16a2 2 0 1 0 0 4 2 2 0 0 0 0-4z" />
              <path d="M18.8 16a2 2 0 1 0 0 4 2 2 0 0 0 0-4z" />
              <path d="M12 8.2v3.6M10.2 13.4 7 16M13.8 13.4 17 16" />
            </svg>
          </span>
          <span class="status-card__index">知识体系</span>
        </div>
        <h2>维护课程知识图谱</h2>
        <p>管理员可以维护课程、章节、考点和前置关系，并批量导入整门课程。</p>
        <RouterLink class="primary-link status-card__link" to="/admin/knowledge">
          进入知识体系管理
        </RouterLink>
      </section>

      <section class="status-card">
        <div class="status-card__top">
          <span class="entry-icon entry-icon--purple" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M3.5 6.2c2.9-1.3 5.7-1.3 8.5 0 2.8-1.3 5.6-1.3 8.5 0v12c-2.9-1.3-5.7-1.3-8.5 0-2.8-1.3-5.6-1.3-8.5 0z" />
              <path d="M12 6.2v12" />
            </svg>
          </span>
          <span class="status-card__index">课程资料</span>
        </div>
        <h2>管理课程知识库</h2>
        <p>上传课程资料并检索知识片段，为智能出题提供课程范围内的依据。</p>
        <RouterLink class="secondary-action status-card__link" to="/admin/knowledge-base">
          进入课程知识库
        </RouterLink>
      </section>

      <section class="status-card status-card--wide">
        <div class="status-card__top">
          <span class="entry-icon entry-icon--pink" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="M8.5 4.5h7v2.6h-7z" />
              <path d="M6.5 5.7H4.5v14.3h15V5.7h-2" />
              <path d="m9 13 2 2 4-4" />
            </svg>
          </span>
          <span class="status-card__index">题库治理</span>
        </div>
        <h2>审核题目并查看题库统计</h2>
        <p>处理待公共化题目、复核池与题目反馈，按课程查看题库结构分布与反馈治理热点。</p>
        <div class="status-card__actions">
          <RouterLink class="primary-link" to="/admin/review">
            进入审核队列
          </RouterLink>
          <RouterLink class="secondary-action" to="/admin/question-stats">
            查看题库统计
          </RouterLink>
        </div>
      </section>

      <section class="status-card status-card--wide">
        <div class="status-card__top">
          <span class="entry-icon entry-icon--blue" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path d="m12 3.8 8.5 4.7-8.5 4.7-8.5-4.7z" />
              <path d="m4 12.2 8 4.4 8-4.4" />
              <path d="m4 16.2 8 4.4 8-4.4" />
            </svg>
          </span>
          <span class="status-card__index">预置卷管理</span>
        </div>
        <h2>编排四类预置练习卷，校验后上架</h2>
        <p>按考点专项、章节综合、题型专练、期末模拟四类维护预置卷，校验通过后上架供学生秒开练习。</p>
        <RouterLink class="secondary-action status-card__link" to="/admin/preset-papers">
          进入预置卷管理
        </RouterLink>
      </section>
    </div>
  </section>
</template>