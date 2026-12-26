<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";

import { homeForRole, useAuthStore } from "@/stores/auth";

type NavIconName =
  | "home"
  | "spark"
  | "chat"
  | "layers"
  | "book"
  | "history"
  | "download"
  | "chart"
  | "target"
  | "retry"
  | "feedback"
  | "sliders"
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
  target: [
    "M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17z",
    "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
    "M12 11.4a.6.6 0 1 0 0 1.2.6.6 0 0 0 0-1.2z",
  ],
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

const learningItems: NavItem[] = [
  { to: "/generate", label: "智能出题", icon: "spark" },
  { to: "/assistant", label: "AI 助手", icon: "chat" },
  { to: "/workbook/new", label: "自动组卷", icon: "layers" },
  { to: "/preset-papers", label: "预置练习册", icon: "book" },
];

const recordItems: NavItem[] = [
  { to: "/history", label: "练习记录", icon: "history" },
  { to: "/wrong", label: "错题复习", icon: "retry" },
  { to: "/mastery", label: "学情报告", icon: "chart" },
];

const studentUtilityItems: NavItem[] = [
  { to: "/recommendations", label: "薄弱点推荐", icon: "target" },
  { to: "/workbooks", label: "导出记录", icon: "download" },
  { to: "/feedback", label: "我的反馈", icon: "feedback" },
  { to: "/settings/model", label: "模型设置", icon: "sliders" },
];

const adminUtilityItems: NavItem[] = [
  { to: "/admin/question-stats", label: "题库统计", icon: "pie" },
  { to: "/settings/model", label: "模型设置", icon: "sliders" },
];

const auth = useAuthStore();
const router = useRouter();
const leaving = ref(false);
const homePath = computed(() =>
  auth.user ? homeForRole(auth.user.role) : "/",
);
const displayLogin = computed(() => {
  const login = auth.user?.login ?? "";
  if (!login) return "";
  return login.includes("@") ? login.split("@")[0] || login : login;
});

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
  return [
    {
      label: "学习",
      items: [
        { to: "/", label: "学习首页", icon: "home", exact: true },
        ...learningItems,
      ],
    },
    { label: "记录", items: recordItems },
  ];
});

const utilityItems = computed<NavItem[]>(() => {
  if (!auth.user) return [];
  return auth.user.role === "admin" ? adminUtilityItems : studentUtilityItems;
});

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
          class="topnav sidebar-nav"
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
          <div class="sidebar-utilities" aria-label="更多功能">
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
        <div v-if="auth.user" class="account sidebar-user">
          <span class="avatar" aria-hidden="true">{{
            displayLogin.slice(0, 1).toUpperCase()
          }}</span>
          <div class="account__identity">
            <span :title="auth.user.login">{{ displayLogin }}</span>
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
        <main class="app-main">
          <RouterView />
        </main>
      </div>
    </div>
  </div>
</template>