<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";

import { useAuthStore } from "@/stores/auth";
import { useUserSettingsStore } from "@/stores/userSettings";

const emit = defineEmits<{ close: [] }>();

const MENU_ICONS: Record<string, string[]> = {
  workbooks: ["M5 4.5h10l4 4V19.5H5z", "M15 4.5v4h4", "M8.5 12.5h7", "M8.5 16h5"],
  wrong: ["M6.5 4.5h11v15l-5.5-3.5-5.5 3.5z"],
  mastery: ["M5 19V11", "M12 19V5", "M19 19v-6", "M3.5 19h17"],
  settings: ["M4 7.5h9", "M17 7.5h3", "M4 16.5h4", "M12 16.5h8"],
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
  logout: ["M10 5H5v14h5", "M14 8l4 4-4 4", "M18 12H9"],
};

const studentShortcuts = [
  { to: "/workbooks", label: "我的组卷", icon: "workbooks" },
  { to: "/wrong", label: "错题本", icon: "wrong" },
  { to: "/mastery", label: "学情报告", icon: "mastery" },
];

// 管理端账号只给出管理端真实存在的页面，不再指向学生端功能。
const adminShortcuts = [
  { to: "/admin/review", label: "题目审核", icon: "clipboard" },
  { to: "/admin/question-stats", label: "题库统计", icon: "pie" },
  { to: "/admin/preset-papers", label: "预置卷管理", icon: "stack" },
];

const auth = useAuthStore();
const settings = useUserSettingsStore();
const router = useRouter();
const root = ref<HTMLElement | null>(null);
const loggingOut = ref(false);
const logoutError = ref("");

const displayName = computed(() => {
  const fromSettings = settings.settings?.profile.display_name;
  if (fromSettings) return fromSettings;
  const login = auth.user?.login ?? "";
  return login.includes("@") ? login.split("@")[0] || login : login;
});

const avatarText = computed(() =>
  (displayName.value || "?").slice(0, 1).toUpperCase(),
);

const subtitle = computed(() => {
  const role = auth.user?.role === "admin" ? "管理员" : "学生";
  const contact =
    settings.settings?.profile.email ?? auth.user?.login ?? "";
  return `${role} · ${contact}`;
});

const isAdmin = computed(() => auth.user?.role === "admin");

const shortcuts = computed(() =>
  isAdmin.value ? adminShortcuts : studentShortcuts,
);

async function logout(): Promise<void> {
  if (loggingOut.value) return;
  loggingOut.value = true;
  logoutError.value = "";
  try {
    await auth.logout();
    emit("close");
    await router.replace("/login");
  } catch {
    logoutError.value = "退出登录失败，请稍后重试";
  } finally {
    loggingOut.value = false;
  }
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape") {
    event.preventDefault();
    emit("close");
    return;
  }
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  const items = Array.from(
    root.value?.querySelectorAll<HTMLElement>(
      '[role="menuitem"]:not([disabled])',
    ) ?? [],
  );
  if (items.length === 0) return;
  event.preventDefault();
  const current = items.indexOf(document.activeElement as HTMLElement);
  let next = 0;
  if (event.key === "ArrowDown") {
    next = current < 0 ? 0 : (current + 1) % items.length;
  } else if (event.key === "ArrowUp") {
    next = current <= 0 ? items.length - 1 : current - 1;
  } else if (event.key === "End") {
    next = items.length - 1;
  }
  items[next]?.focus();
}

function onPointerDown(event: PointerEvent): void {
  const target = event.target;
  if (!(target instanceof Element)) return;
  if (root.value?.contains(target)) return;
  if (target.closest("[data-user-menu-trigger]")) return;
  emit("close");
}

onMounted(() => {
  document.addEventListener("keydown", onKeydown);
  document.addEventListener("pointerdown", onPointerDown);
  root.value?.focus();
});

onBeforeUnmount(() => {
  document.removeEventListener("keydown", onKeydown);
  document.removeEventListener("pointerdown", onPointerDown);
});
</script>

<template>
  <nav
    ref="root"
    class="user-menu"
    role="menu"
    aria-label="账号菜单"
    tabindex="-1"
  >
    <header class="user-menu__header">
      <span class="avatar user-menu__avatar" aria-hidden="true">{{ avatarText }}</span>
      <div class="user-menu__identity">
        <strong>{{ displayName }}</strong>
        <span>{{ subtitle }}</span>
      </div>
    </header>

    <div class="user-menu__shortcuts">
      <RouterLink
        v-for="item in shortcuts"
        :key="item.to"
        :to="item.to"
        class="user-menu__shortcut"
        role="menuitem"
        @click="emit('close')"
      >
        <span class="user-menu__shortcut-icon" aria-hidden="true">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="1.7"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path v-for="(d, index) in MENU_ICONS[item.icon]" :key="index" :d="d" />
          </svg>
        </span>
        <span>{{ item.label }}</span>
      </RouterLink>
    </div>

    <div class="user-menu__list">
      <RouterLink
        to="/settings"
        class="user-menu__item"
        role="menuitem"
        @click="emit('close')"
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
          <path v-for="(d, index) in MENU_ICONS.settings" :key="index" :d="d" />
        </svg>
        <span>个人设置</span>
      </RouterLink>
      <button
        class="user-menu__item user-menu__logout"
        type="button"
        role="menuitem"
        :disabled="loggingOut"
        @click="logout"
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
          <path v-for="(d, index) in MENU_ICONS.logout" :key="index" :d="d" />
        </svg>
        <span>{{ loggingOut ? "正在退出…" : "退出登录" }}</span>
      </button>
    </div>

    <p v-if="logoutError" class="form-notice" role="alert">{{ logoutError }}</p>
  </nav>
</template>
