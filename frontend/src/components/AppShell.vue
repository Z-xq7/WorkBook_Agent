<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import UserMenuPanel from "@/components/UserMenuPanel.vue";
import { ApiError } from "@/api/http";
import { homeForRole, useAuthStore } from "@/stores/auth";
import { useUserSettingsStore } from "@/stores/userSettings";
import { formatBeijingDate } from "@/utils/displayLabels";

type NavIconName =
  | "home"
  | "spark"
  | "chat"
  | "layers"
  | "book"
  | "history"
  | "download"
  | "chart"
  | "retry"
  | "feedback"
  | "sliders"
  | "gear"
  | "network"
  | "bookOpen"
  | "clipboard"
  | "pie"
  | "stack";

interface NavItem {
  to: string;
  label: string;
  icon: NavIconName;
  exact?: boolean;
}

interface NavGroup {
  label: string;
  items: NavItem[];
}

const NAV_ICONS: Record<NavIconName, string[]> = {
  home: ["M4 11.2 12 4l8 7.2", "M6 10v10h12V10", "M10 20v-5.5h4V20"],
  spark: [
    "M12 3.5l1.7 4.3 4.3 1.7-4.3 1.7L12 15.5l-1.7-4.3L6 9.5l4.3-1.7z",
    "M18.5 15.2l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z",
  ],
  chat: [
    "M4.5 5.5h15v10.5H9.5l-5 4z",
    "M8.5 10.5h.01",
    "M12 10.5h.01",
    "M15.5 10.5h.01",
  ],
  layers: ["M4 6.5h16v5.5H4z", "M4 14.5h7V19H4z", "M13 14.5h7V19h-7z"],
  book: [
    "M5 5.2A2.2 2.2 0 0 1 7.2 3H19v18H7.2A2.2 2.2 0 0 1 5 18.8z",
    "M5 18.8A2.2 2.2 0 0 1 7.2 16.6H19",
    "M9 7.2h6",
  ],
  history: [
    "M6.5 3.5h11v17h-11z",
    "M9.5 8.5h5",
    "M9.5 12.5h5",
    "M9.5 16.5h3.5",
  ],
  download: ["M12 4v11", "m8 11.5 4 4 4-4", "M5 19.5h14"],
  chart: ["M5 20V10.5", "M12 20V4.5", "M19 20v-7", "M3.5 20h17"],
  retry: [
    "M5 12a7.2 7.2 0 1 1 2.1 5.1",
    "M5 20v-4.2h4.2",
    "m9.8 9.8 4.4 4.4",
    "m14.2 9.8-4.4 4.4",
  ],
  feedback: [
    "M4.5 5.5h15v10.5H9.5l-5 4z",
    "m9.2 10.6 2 2 3.8-3.8",
  ],
  gear: [
    "M12 8.2a3.8 3.8 0 1 0 0 7.6 3.8 3.8 0 0 0 0-7.6z",
    "M12 3.2v2.4",
    "M12 18.4v2.4",
    "M3.2 12h2.4",
    "M18.4 12h2.4",
    "M5.8 5.8l1.7 1.7",
    "M16.5 16.5l1.7 1.7",
    "M18.2 5.8l-1.7 1.7",
    "M7.5 16.5l-1.7 1.7",
  ],
  sliders: [
    "M4 7.5h9",
    "M17 7.5h3",
    "M4 16.5h4",
    "M12 16.5h8",
    "M15 5.5a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    "M10 14.5a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
  ],
  network: [
    "M12 4.2a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    "M5.2 16a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    "M18.8 16a2 2 0 1 0 0 4 2 2 0 0 0 0-4z",
    "M12 8.2v3.6",
    "M10.2 13.4 7 16",
    "M13.8 13.4 17 16",
  ],
  bookOpen: [
    "M3.5 6.2c2.9-1.3 5.7-1.3 8.5 0 2.8-1.3 5.6-1.3 8.5 0v12c-2.9-1.3-5.7-1.3-8.5 0-2.8-1.3-5.6-1.3-8.5 0z",
    "M12 6.2v12",
  ],
  clipboard: [
    "M8.5 4.5h7v2.6h-7z",
    "M6.5 5.7H4.5v14.3h15V5.7h-2",
    "m9 13 2 2 4-4",
  ],
  pie: [
    "M12 3.5a8.5 8.5 0 1 0 8.5 8.5H12z",
    "M14 3.8a8.5 8.5 0 0 1 6.2 6.2H14z",
  ],
  stack: [
    "m12 3.8 8.5 4.7-8.5 4.7-8.5-4.7z",
    "m4 12.2 8 4.4 8-4.4",
    "m4 16.2 8 4.4 8-4.4",
  ],
};

const studentNavGroups: NavGroup[] = [
  {
    label: "学习",
    items: [
      { to: "/", label: "学习首页", icon: "home", exact: true },
      { to: "/generate", label: "智能出题", icon: "spark" },
      { to: "/workbook/new", label: "自动组卷", icon: "layers" },
      { to: "/preset-papers", label: "预置练习册", icon: "book" },
      { to: "/assistant", label: "AI 助手", icon: "chat" },
    ],
  },
  {
    label: "记录",
    items: [
      { to: "/history", label: "练习记录", icon: "history" },
      { to: "/wrong", label: "错题复习", icon: "retry" },
      { to: "/mastery", label: "学情报告", icon: "chart" },
    ],
  },
  {
    label: "工具",
    items: [
      { to: "/workbooks", label: "导出记录", icon: "download" },
      { to: "/feedback", label: "我的反馈", icon: "feedback" },
      { to: "/settings", label: "个人设置", icon: "gear" },
    ],
  },
];

const adminUtilityItems: NavItem[] = [
  { to: "/admin/question-stats", label: "题库统计", icon: "pie" },
  { to: "/settings/model", label: "模型设置", icon: "sliders" },
];

const auth = useAuthStore();
const settings = useUserSettingsStore();
const router = useRouter();
const route = useRoute();
const leaving = ref(false);
const menuOpen = ref(false);
const mobileNavOpen = ref(false);
const menuTrigger = ref<HTMLElement | null>(null);
const cancellingDeletion = ref(false);
const bannerError = ref("");
const deletion = computed(() => settings.deletion);
const homePath = computed(() =>
  auth.user ? homeForRole(auth.user.role) : "/",
);
const displayLogin = computed(() => {
  const login = auth.user?.login ?? "";
  if (!login) return "";
  return login.includes("@") ? login.split("@")[0] || login : login;
});
const displayName = computed(
  () => settings.displayName || displayLogin.value,
);
const avatarLetter = computed(() => {
  const name = displayName.value || "?";
  return name.slice(0, 1).toUpperCase();
});

watch(
  () => auth.user?.id ?? null,
  (userId) => {
    bannerError.value = "";
    if (userId) {
      void settings.load(true);
    } else {
      settings.reset();
    }
  },
  { immediate: true },
);

watch(
  () => route.fullPath,
  () => {
    if (menuOpen.value) closeMenu(false);
    mobileNavOpen.value = false;
  },
);

const navGroups = computed<NavGroup[]>(() => {
  if (!auth.user) {
    return [];
  }
  if (auth.user.role === "admin") {
    return [
      {
        label: "管理",
        items: [
          { to: "/admin", label: "管理首页", icon: "home", exact: true },
          { to: "/admin/knowledge", label: "知识体系", icon: "network" },
          { to: "/admin/knowledge-base", label: "知识库", icon: "bookOpen" },
          { to: "/admin/review", label: "题目审核", icon: "clipboard" },
          { to: "/admin/preset-papers", label: "预置卷管理", icon: "stack" },
        ],
      },
    ];
  }
  return studentNavGroups;
});

const utilityItems = computed<NavItem[]>(() => {
  if (!auth.user || auth.user.role !== "admin") return [];
  return adminUtilityItems;
});

function openMenu(event: MouseEvent): void {
  menuTrigger.value = event.currentTarget as HTMLElement | null;
  bannerError.value = "";
  menuOpen.value = true;
}

function closeMenu(refocus = true): void {
  const trigger = menuTrigger.value;
  menuOpen.value = false;
  if (refocus && trigger) {
    void nextTick(() => trigger.focus());
  }
}

function toggleMenu(event: MouseEvent): void {
  if (menuOpen.value) {
    closeMenu(false);
  } else {
    openMenu(event);
  }
}

async function logout(): Promise<void> {
  if (leaving.value) {
    return;
  }
  leaving.value = true;
  await auth.logout();
  leaving.value = false;
  await router.replace("/login");
}

async function undoDeletion(): Promise<void> {
  if (cancellingDeletion.value) return;
  cancellingDeletion.value = true;
  bannerError.value = "";
  try {
    await settings.cancelDeletion();
  } catch (reason) {
    bannerError.value =
      reason instanceof ApiError && reason.message
        ? reason.message
        : "撤销注销申请失败，请稍后重试";
  } finally {
    cancellingDeletion.value = false;
  }
}

onBeforeUnmount(() => {
  menuOpen.value = false;
});
</script>

<template>
  <div class="app-shell">
    <div class="app-frame">
      <aside class="app-sidebar">
        <RouterLink class="wordmark" :to="homePath">
          <span aria-hidden="true" class="wordmark__mark">习</span>
          <span class="wordmark__text">
            <strong>WorkBook</strong>
            <small>个性化练习册</small>
          </span>
        </RouterLink>
        <nav
          v-if="auth.user"
          id="primary-navigation"
          class="topnav sidebar-nav"
          :class="{ 'sidebar-nav--expanded': mobileNavOpen }"
          aria-label="主导航"
        >
          <div
            v-for="group in navGroups"
            :key="group.label"
            class="sidebar-group"
          >
            <p class="sidebar-group__label">{{ group.label }}</p>
            <RouterLink
              v-for="item in group.items"
              :key="item.to"
              :to="item.to"
              :active-class="item.exact ? '' : 'router-link-active'"
              :exact-active-class="'router-link-active'"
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
                <path v-for="(d, i) in NAV_ICONS[item.icon]" :key="i" :d="d" />
              </svg>
              <span>{{ item.label }}</span>
            </RouterLink>
          </div>
          <div
            v-if="utilityItems.length > 0"
            class="sidebar-utilities"
            aria-label="更多功能"
          >
            <RouterLink
              v-for="item in utilityItems"
              :key="item.to"
              :to="item.to"
              class="sidebar-utility"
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
                <path v-for="(d, i) in NAV_ICONS[item.icon]" :key="i" :d="d" />
              </svg>
              <span>{{ item.label }}</span>
            </RouterLink>
          </div>
        </nav>
        <button
          v-if="auth.user?.role === 'student'"
          class="mobile-nav-more"
          type="button"
          :aria-expanded="mobileNavOpen"
          aria-controls="primary-navigation"
          @click="mobileNavOpen = !mobileNavOpen"
        >
          {{ mobileNavOpen ? "收起导航" : "更多功能" }}
        </button>
        <div v-if="auth.user" class="account sidebar-user">
          <button
            class="sidebar-user__avatar"
            type="button"
            data-user-menu-trigger
            aria-haspopup="menu"
            :aria-expanded="menuOpen"
            aria-label="打开账号菜单"
            @click="toggleMenu"
          >
            <span class="avatar" aria-hidden="true">{{ avatarLetter }}</span>
          </button>
          <div class="account__identity">
            <span :title="auth.user.login">{{ displayName }}</span>
            <span class="tag indigo">{{
              auth.user.role === "admin" ? "管理员" : "学生"
            }}</span>
          </div>
          <button
            class="text-button"
            type="button"
            :disabled="leaving"
            @click="logout"
          >
            {{ leaving ? "正在退出…" : "退出" }}
          </button>
        </div>
      </aside>
      <div class="app-stage">
        <header v-if="auth.user" class="shell-topbar">
          <RouterLink
            class="shell-bell"
            to="/feedback"
            aria-label="我的反馈"
            title="我的反馈"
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
              <path d="M6 10a6 6 0 0 1 12 0c0 4 1.5 5.5 2 6.5H4c.5-1 2-2.5 2-6.5z" />
              <path d="M10 19.5a2.2 2.2 0 0 0 4 0" />
            </svg>
          </RouterLink>
          <button
            class="avatar-shell"
            type="button"
            data-user-menu-trigger
            aria-haspopup="menu"
            :aria-expanded="menuOpen"
            aria-label="打开账号菜单"
            :title="displayName"
            @click="toggleMenu"
          >
            {{ avatarLetter }}
          </button>
        </header>
        <div
          v-if="auth.user && deletion"
          class="account-pending-banner"
        >
          <p role="status">
            账号已申请注销，将于
            <strong>{{ formatBeijingDate(deletion.scheduled_at) }}</strong>
            清理；30 天内重新登录可撤销。
          </p>
          <button
            class="text-button account-pending-banner__undo"
            type="button"
            :disabled="cancellingDeletion"
            @click="undoDeletion"
          >
            {{ cancellingDeletion ? "正在撤销…" : "撤销注销" }}
          </button>
          <p v-if="bannerError" class="form-notice" role="alert">
            {{ bannerError }}
          </p>
        </div>
        <UserMenuPanel
          v-if="auth.user && menuOpen"
          @close="closeMenu()"
        />
        <main class="app-main">
          <RouterView />
        </main>
      </div>
    </div>
  </div>
</template>
