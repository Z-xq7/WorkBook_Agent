<script setup lang="ts">
import { useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
</script>

<template>
  <section class="workspace-view" aria-labelledby="home-title">
    <p class="section-label">学生空间</p>
    <h1 id="home-title">{{ auth.user?.login }}，欢迎回来</h1>
    <p class="workspace-lead">
      从课程考点出发，逐题生成、校验并即时查看属于你的练习。
    </p>
    <div class="status-card">
      <span class="status-card__index">智能出题</span>
      <h2>选择考点，开始生成个性化练习</h2>
      <p>系统会先展示首题，再持续保存通过校验的其余题目。</p>
      <RouterLink class="primary-link status-card__link" to="/generate">
        开始生成练习
      </RouterLink>
    </div>
    <ol class="student-steps" aria-label="生成练习步骤">
      <li><span>1</span><strong>选择考点</strong><small>确定课程范围、题量与难度</small></li>
      <li><span>2</span><strong>逐题校验</strong><small>检查结构、去重、答案和评分</small></li>
      <li><span>3</span><strong>即时查看</strong><small>首题就绪即可先看题干与选项</small></li>
    </ol>
  </section>
</template>
