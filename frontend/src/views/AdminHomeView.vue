<script setup lang="ts">
</script>

<template>
  <section class="workspace-view" aria-labelledby="admin-title">
    <p class="section-label">管理空间</p>
    <h1 id="admin-title">管理后台已就绪</h1>
    <p class="workspace-lead">
      这里已配置管理员角色保护。课程知识体系管理已经开放，题库审核和模型用量管理将在对应模块完成后接入。
    </p>
    <div class="status-card">
      <span class="status-card__index">知识体系</span>
      <h2>维护课程知识图谱</h2>
      <p>管理员可以维护课程、章节、考点和前置关系，并批量导入整门课程。</p>
      <RouterLink class="primary-link status-card__link" to="/admin/knowledge">
        进入知识体系管理
      </RouterLink>
    </div>
  </section>
</template>
