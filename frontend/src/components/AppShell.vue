<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";

import { homeForRole, useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
const router = useRouter();
const leaving = ref(false);
const homePath = computed(() =>
  auth.user ? homeForRole(auth.user.role) : "/",
);

async function logout(): Promise<void> {
  if (leaving.value) {
    return;
  }
  leaving.value = true;
  await auth.logout();
  leaving.value = false;
  await router.replace("/login");
}
</script>

<template>
  <div class="app-shell">
    <header class="app-header">
      <RouterLink class="wordmark" :to="homePath">
        <span aria-hidden="true" class="wordmark__mark">习</span>
        <span>个性化练习册</span>
      </RouterLink>
      <nav v-if="auth.user" class="topnav" aria-label="主导航">
        <RouterLink
          :to="homePath"
          active-class=""
          exact-active-class="router-link-active"
        >
          {{ auth.user.role === "admin" ? "管理首页" : "学习首页" }}
        </RouterLink>
        <RouterLink to="/generate">智能出题</RouterLink>
        <RouterLink to="/assistant">AI 助手</RouterLink>
        <RouterLink to="/workbook/new">自动组卷</RouterLink>
        <RouterLink to="/preset-papers">预置练习册</RouterLink>
        <RouterLink to="/history">练习记录</RouterLink>
        <RouterLink to="/workbooks">导出记录</RouterLink>
        <RouterLink to="/mastery">掌握度</RouterLink>
        <RouterLink to="/recommendations">薄弱点推荐</RouterLink>
        <RouterLink to="/wrong">错题复习</RouterLink>
        <RouterLink v-if="auth.user.role === 'student'" to="/feedback">
          我的反馈
        </RouterLink>
        <RouterLink to="/settings/model">模型设置</RouterLink>
        <RouterLink v-if="auth.user.role === 'admin'" to="/admin/knowledge">
          知识体系
        </RouterLink>
        <RouterLink v-if="auth.user.role === 'admin'" to="/admin/knowledge-base">
          知识库
        </RouterLink>
        <RouterLink v-if="auth.user.role === 'admin'" to="/admin/review">
          题目审核
        </RouterLink>
        <RouterLink v-if="auth.user.role === 'admin'" to="/admin/question-stats">
          题库统计
        </RouterLink>
        <RouterLink v-if="auth.user.role === 'admin'" to="/admin/preset-papers">
          预置卷管理
        </RouterLink>
      </nav>
      <div v-if="auth.user" class="account">
        <span class="avatar" aria-hidden="true">{{ auth.user.login.slice(0, 1).toUpperCase() }}</span>
        <div class="account__identity">
          <span>{{ auth.user.login }}</span>
          <span class="tag indigo">{{ auth.user.role === "admin" ? "管理员" : "学生" }}</span>
        </div>
        <button class="text-button" type="button" :disabled="leaving" @click="logout">
          {{ leaving ? "正在退出…" : "退出" }}
        </button>
      </div>
    </header>
    <main class="app-main">
      <RouterView />
    </main>
  </div>
</template>
