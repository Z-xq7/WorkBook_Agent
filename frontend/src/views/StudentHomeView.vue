<script setup lang="ts">
import { useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
</script>

<template>
  <section class="workspace-view" aria-labelledby="home-title">
    <p class="section-label">学生空间</p>
    <h1 id="home-title">{{ auth.user?.login }}，欢迎回来</h1>
    <p class="workspace-lead">
      账号和登录状态已经就绪。后续的课程、练习与学习记录会在这个学习空间中逐步接入。
    </p>
    <div class="status-card">
      <span class="status-card__index">当前阶段</span>
      <h2>账号入口已建立</h2>
      <p>后续开发将从 Python 程序设计的课程结构与知识点开始。</p>
    </div>
  </section>
</template>
