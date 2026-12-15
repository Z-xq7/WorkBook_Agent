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
  <div class="login-page">
    <header class="login-brand">
      <span aria-hidden="true" class="wordmark__mark">习</span>
      <span>个性化练习册</span>
    </header>

    <main class="login-stage">
      <section class="login-intro" aria-labelledby="intro-title">
        <p class="section-label">Python 程序设计 · 学习入口</p>
        <h1 id="intro-title">面向高校学生的个性化练习册系统</h1>
        <p class="intro-copy">
          把课程知识点、个人掌握情况和练习反馈组织在同一条学习路径中，形成可练习、可回顾、可打印的练习册。
        </p>
        <div class="study-note" aria-label="系统工作方式">
          <span class="study-note__number">01</span>
          <p><strong>围绕课程</strong>练习范围由课程知识点确定。</p>
          <span class="study-note__number">02</span>
          <p><strong>依据作答</strong>学习记录只供当前账号查看。</p>
          <span class="study-note__number">03</span>
          <p><strong>形成练习册</strong>练习结果可回到复习与组卷。</p>
        </div>
      </section>

      <section class="login-panel" aria-labelledby="login-title">
        <div class="login-panel__heading">
          <p class="section-label">账号认证</p>
          <h2 id="login-title">进入学习空间</h2>
          <p>使用管理员创建的账号登录。</p>
        </div>

        <form novalidate @submit.prevent="submit">
          <div class="field">
            <label for="login">登录名</label>
            <input
              id="login"
              v-model.trim="form.login"
              name="login"
              type="text"
              autocomplete="username"
              placeholder="学号或邮箱"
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
              placeholder="输入账号密码"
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
            {{ auth.isSubmitting ? "正在验证账号" : "进入学习空间" }}
          </el-button>
        </form>
        <p class="privacy-note">登录状态仅用于保护个人学习记录，不会写入浏览器本地存储。</p>
      </section>
    </main>
  </div>
</template>
