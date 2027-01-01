import { createRouter, createWebHistory }
  from "vue-router";
import type { RouteRecordRaw, Router, RouterHistory } from "vue-router";

import AppShell from "@/components/AppShell.vue";
import { useAuthStore, homeForRole } from "@/stores/auth";

export const routes: RouteRecordRaw[] = [
  {
    path: "/login",
    name: "login",
    component: () => import("@/views/LoginView.vue"),
    meta: { public: true },
  },
  {
    path: "/",
    component: AppShell,
    meta: { requiresAuth: true },
    children: [
      {
        path: "",
        name: "home",
        component: () => import("@/views/StudentHomeView.vue"),
      },
      {
        path: "generate",
        name: "generate",
        component: () => import("@/views/GenerationView.vue"),
      },
      { path: "assistant", name: "assistant", component: () => import("@/views/AssistantView.vue") },
      {
        path: "settings",
        name: "settings",
        component: () => import("@/views/UserSettingsView.vue"),
      },
      {
        path: "settings/model",
        name: "model-settings",
        component: () => import("@/views/ModelSettingsView.vue"),
      },
      {
        path: "workbook/new",
        name: "workbook-new",
        component: () => import("@/views/WorkbookView.vue"),
      },
      {
        path: "preset-papers",
        name: "preset-papers",
        component: () => import("@/views/PresetShelfView.vue"),
      },
      {
        path: "preset-papers/:id",
        name: "preset-paper-detail",
        component: () => import("@/views/PresetPaperDetailView.vue"),
      },
      { path: "history", name: "history", component: () => import("@/views/HistoryView.vue") },
      { path: "feedback", name: "feedback", component: () => import("@/views/FeedbackView.vue") },
      { path: "workbooks", name: "workbooks", component: () => import("@/views/WorkbookExportView.vue") },
      { path: "mastery", name: "mastery", component: () => import("@/views/MasteryView.vue") },
      {
        path: "recommendations",
        name: "recommendations",
        component: () => import("@/views/RecommendationView.vue"),
      },
      { path: "wrong", name: "wrong-review", component: () => import("@/views/WrongReviewView.vue") },
      { path: "exercises/:id", name: "exercise", component: () => import("@/views/ExerciseView.vue") },
      { path: "exercises/:id/result", name: "exercise-result", component: () => import("@/views/ExerciseResultView.vue") },
      {
        path: "admin",
        name: "admin",
        component: () => import("@/views/AdminHomeView.vue"),
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/knowledge",
        name: "admin-knowledge",
        component: () => import("@/views/KnowledgeManagementView.vue"),
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/knowledge-base",
        name: "admin-knowledge-base",
        component: () => import("@/views/KnowledgeBaseView.vue"),
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/review",
        name: "admin-review",
        component: () => import("@/views/ReviewView.vue"),
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/question-stats",
        name: "admin-question-stats",
        component: () => import("@/views/QuestionStatsView.vue"),
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/preset-papers",
        name: "admin-preset-papers",
        component: () => import("@/views/PresetManagementView.vue"),
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/usage",
        name: "admin-usage",
        component: () => import("@/views/AdminUsageView.vue"),
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/preset-papers/new",
        name: "admin-preset-paper-new",
        component: () => import("@/views/PresetPaperEditorView.vue"),
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/preset-papers/:id",
        name: "admin-preset-paper-edit",
        component: () => import("@/views/PresetPaperEditorView.vue"),
        meta: { roles: ["admin"] },
      },
    ],
  },
  {
    path: "/:pathMatch(.*)*",
    name: "not-found",
    component: () => import("@/views/NotFoundView.vue"),
    meta: { public: true },
  },
];

export const ROUTE_TITLES: Record<string, string> = {
  login: "账号登录",
  home: "学习首页",
  generate: "智能出题",
  assistant: "学习助手",
  settings: "个人设置",
  "model-settings": "模型设置",
  "workbook-new": "自动组卷",
  "preset-papers": "预置练习册",
  "preset-paper-detail": "预置练习册详情",
  history: "练习记录",
  feedback: "我的反馈",
  workbooks: "导出记录",
  mastery: "学情报告",
  recommendations: "薄弱点推荐",
  "wrong-review": "错题复习",
  exercise: "练习作答",
  "exercise-result": "练习报告",
  admin: "管理首页",
  "admin-knowledge": "知识体系",
  "admin-knowledge-base": "课程知识库",
  "admin-review": "题目审核",
  "admin-question-stats": "题库统计",
  "admin-usage": "用量与参数",
  "admin-preset-papers": "预置卷管理",
  "admin-preset-paper-new": "新建预置卷",
  "admin-preset-paper-edit": "编排预置卷",
  "not-found": "页面不存在",
};

export function createAppRouter(
  history: RouterHistory = createWebHistory(),
): Router {
  const router = createRouter({ history, routes });
  router.afterEach((to) => {
    if (typeof document === "undefined") return;
    const key = typeof to.name === "string" ? to.name : "";
    const title = ROUTE_TITLES[key];
    document.title = title ? `${title} · 个性化练习册` : "个性化练习册";
  });
  router.beforeEach(async (to) => {
    const auth = useAuthStore();
    await auth.restore();

    if (to.name === "login" && auth.user) {
      return homeForRole(auth.user.role);
    }
    if (to.matched.some((record) => record.meta.requiresAuth) && !auth.user) {
      return { name: "login" };
    }
    const roles = [...to.matched]
      .reverse()
      .map((record) => record.meta.roles)
      .find((value) => Array.isArray(value));
    if (roles && auth.user && !roles.includes(auth.user.role)) {
      return homeForRole(auth.user.role);
    }
    return true;
  });
  return router;
}
