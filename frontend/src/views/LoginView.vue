<script setup lang="ts">
import { ElButton } from "element-plus";
import { computed, nextTick, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { homeForRole, useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
const router = useRouter();
const form = reactive({ login: "", password: "" });
const errorSummary = ref<HTMLElement | null>(null);
const hasNotice = computed(() => auth.notice.length > 0);

async function submit(): Promise<void> {
  if (auth.isSubmitting) {
    return;
  }
  const success = await auth.login({
    login: form.login,
    password: form.password,
  });
  if (success && auth.user) {
    await router.replace(homeForRole(auth.user.role));
    return;
  }
  await nextTick();
  errorSummary.value?.focus();
}
</script>

<template>
  <div class="auth-wrap">
    <main class="auth-card" aria-labelledby="login-title">
      <div class="auth-logo" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">
          <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
          <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
        </svg>
      </div>
      <header class="auth-hero">
        <h1 id="login-title">个性化练习册</h1>
        <p>Python 程序设计 · 学情驱动的练习与复习</p>
      </header>

      <form novalidate @submit.prevent="submit">
        <div class="field">
          <label for="login">学号 / 邮箱</label>
          <input
            id="login"
            v-model.trim="form.login"
            name="login"
            type="text"
            autocomplete="username"
            placeholder="请输入学号或邮箱"
            :aria-invalid="hasNotice"
            :aria-describedby="hasNotice ? 'login-error' : undefined"
            :disabled="auth.isSubmitting"
            required
          />
        </div>
        <div class="field">
          <label for="password">密码</label>
          <input
            id="password"
            v-model="form.password"
            name="password"
            type="password"
            autocomplete="current-password"
            placeholder="请输入密码"
            :aria-invalid="hasNotice"
            :aria-describedby="hasNotice ? 'login-error' : undefined"
            :disabled="auth.isSubmitting"
            required
          />
        </div>

        <p
          v-if="hasNotice"
          id="login-error"
          ref="errorSummary"
          class="form-notice"
          role="alert"
          tabindex="-1"
        >
          {{ auth.notice }}
        </p>

        <el-button
          class="login-submit"
          native-type="submit"
          type="primary"
          :loading="auth.isSubmitting"
          :disabled="auth.isSubmitting"
        >
          {{ auth.isSubmitting ? "正在验证账号" : "登录" }}
        </el-button>
      </form>

      <p class="auth-foot">使用管理员创建的账号登录 · 个人学习记录仅当前账号可见</p>
    </main>
  </div>
</template>
