<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";

import { homeForRole, useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
const router = useRouter();
const leaving = ref(false);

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
      <RouterLink class="wordmark" :to="auth.user ? homeForRole(auth.user.role) : '/'">
        <span aria-hidden="true" class="wordmark__mark">习</span>
        <span>个性化练习册</span>
      </RouterLink>
      <div v-if="auth.user" class="account">
        <div class="account__identity">
          <span>{{ auth.user.login }}</span>
          <span class="role-tag">{{ auth.user.role === "admin" ? "管理员" : "学生" }}</span>
        </div>
        <button class="text-button" type="button" :disabled="leaving" @click="logout">
          {{ leaving ? "正在退出…" : "退出登录" }}
        </button>
      </div>
    </header>
    <main class="app-main">
      <RouterView />
    </main>
  </div>
</template>
