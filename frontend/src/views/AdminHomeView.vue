<script setup lang="ts">
</script>

<template>
  <section class="workspace-view" aria-labelledby="admin-title">
    <p class="section-label">管理空间</p>
    <h1 id="admin-title">管理后台已就绪</h1>
    <p class="workspace-lead">
      维护课程知识体系、审核题目、查看题库质量统计并编排预置练习卷。
    </p>
    <div class="status-card">
      <span class="status-card__index">知识体系</span>
      <h2>维护课程知识图谱</h2>
      <p>管理员可以维护课程、章节、考点和前置关系，并批量导入整门课程。</p>
      <RouterLink class="primary-link status-card__link" to="/admin/knowledge">
        进入知识体系管理
      </RouterLink>
    </div>
    <div class="status-card">
      <span class="status-card__index">题库治理</span>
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
    </div>
    <div class="status-card">
      <span class="status-card__index">预置卷管理</span>
      <h2>编排四类预置练习卷，校验后上架</h2>
      <p>按考点专项、章节综合、题型专练、期末模拟四类维护预置卷，校验通过后上架供学生秒开练习。</p>
      <RouterLink class="primary-link status-card__link" to="/admin/preset-papers">
        进入预置卷管理
      </RouterLink>
    </div>
  </section>
</template>
