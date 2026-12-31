<script setup lang="ts">
import { ElButton } from "element-plus";
import { computed, nextTick, reactive, ref } from "vue";
import { useRouter } from "vue-router";

import { homeForRole, useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
const router = useRouter();
const form = reactive({ login: "", password: "" });
const errorSummary = ref<HTMLElement | null>(null);
const showPassword = ref(false);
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
    <div class="auth-shell">
      <aside class="auth-hero-panel">
        <div class="auth-hero-brand">
          <span aria-hidden="true" class="wordmark__mark">
            <img src="/brand/workbook-mark.png" alt="" width="44" height="44" />
          </span>
          <h1 id="login-title">
            <strong>WorkBook</strong>
            <span>个性化练习册</span>
          </h1>
        </div>

        <div class="auth-hero-copy">
          <h2 class="auth-hero-slogan">练习跟着掌握度走</h2>
          <p class="auth-hero-sub">
            从学习记录找到薄弱点，再决定下一次出题、作答与复习。
          </p>
        </div>

        <ol class="auth-flow" aria-label="学习闭环">
          <li class="auth-flow__step">
            <span class="auth-flow__index">01</span>
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.7"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M5 20V10.5" />
              <path d="M12 20V4.5" />
              <path d="M19 20v-7" />
            </svg>
            <strong>看学情</strong>
            <small>掌握度与错因</small>
          </li>
          <li class="auth-flow__step">
            <span class="auth-flow__index">02</span>
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.7"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M5 12a7.2 7.2 0 1 1 2.1 5.1" />
              <path d="M5 20v-4.2h4.2" />
              <path d="M8 12h8" />
              <path d="m12.5 9 3 3-3 3" />
            </svg>
            <strong>组练习</strong>
            <small>按薄弱点出题</small>
          </li>
          <li class="auth-flow__step">
            <span class="auth-flow__index">03</span>
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.7"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M6 4.5h9l3.5 3.5v11.5H6z" />
              <path d="M9 11h6" />
              <path d="M9 14.5h4" />
            </svg>
            <strong>做练习</strong>
            <small>逐题判断与讲解</small>
          </li>
          <li class="auth-flow__step">
            <span class="auth-flow__index">04</span>
            <svg
              aria-hidden="true"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.7"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <path d="M5 12a7.2 7.2 0 1 1 2.1 5.1" />
              <path d="M5 20v-4.2h4.2" />
            </svg>
            <strong>再巩固</strong>
            <small>错题复习与变式</small>
          </li>
        </ol>

        <p class="auth-hero-foot">西北农林科技大学 · 软件工程</p>
      </aside>

      <main class="auth-card" aria-labelledby="login-card-title">
        <header class="auth-hero">
          <h2 id="login-card-title">登录</h2>
          <p>使用学号或邮箱登录</p>
        </header>

        <form novalidate @submit.prevent="submit">
          <div class="field">
            <label for="login">学号 / 邮箱</label>
            <div class="auth-input-wrap">
              <svg
                class="auth-input-icon"
                aria-hidden="true"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.7"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <rect x="3" y="5.5" width="18" height="13" rx="2.5" />
                <path d="M4 7.5l8 5.5 8-5.5" />
              </svg>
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
          </div>
          <div class="field">
            <label for="password">密码</label>
            <div class="auth-input-wrap">
              <svg
                class="auth-input-icon"
                aria-hidden="true"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.7"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <path d="M6.5 10.5h11a1.5 1.5 0 0 1 1.5 1.5v7a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19v-7a1.5 1.5 0 0 1 1.5-1.5z" />
                <path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5" />
              </svg>
              <input
                id="password"
                v-model="form.password"
                name="password"
                :type="showPassword ? 'text' : 'password'"
                autocomplete="current-password"
                placeholder="请输入密码"
                :aria-invalid="hasNotice"
                :aria-describedby="hasNotice ? 'login-error' : undefined"
                :disabled="auth.isSubmitting"
                required
              />
              <button
                class="auth-password-toggle"
                type="button"
                :aria-label="showPassword ? '隐藏口令' : '显示口令'"
                :aria-pressed="showPassword"
                @click="showPassword = !showPassword"
              >
                <svg
                  aria-hidden="true"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.7"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                >
                  <path d="M2.8 12S6.2 5.8 12 5.8 21.2 12 21.2 12 17.8 18.2 12 18.2 2.8 12 2.8 12z" />
                  <circle cx="12" cy="12" r="2.8" />
                  <path v-if="!showPassword" d="m4.5 4.5 15 15" />
                </svg>
              </button>
            </div>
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
            {{ auth.isSubmitting ? "正在验证账号" : "登录" }}<span v-if="!auth.isSubmitting" class="login-submit__arrow" aria-hidden="true">→</span>
          </el-button>
        </form>

        <p class="auth-foot">
          还没有账号？请联系任课教师或管理员开通
        </p>
      </main>
    </div>
  </div>
</template>
