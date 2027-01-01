import { createRouter, createWebHistory }
  from "vue-router";
import type { RouteRecordRaw, Router, RouterHistory } from "vue-router";

import AppShell from "@/components/AppShell.vue";
import { useAuthStore, homeForRole } from "@/stores/auth";
import AdminHomeView from "@/views/AdminHomeView.vue";
import AdminUsageView from "@/views/AdminUsageView.vue";
import AssistantView from "@/views/AssistantView.vue";
import KnowledgeBaseView from "@/views/KnowledgeBaseView.vue";
import KnowledgeManagementView from "@/views/KnowledgeManagementView.vue";
import LoginView from "@/views/LoginView.vue";
import NotFoundView from "@/views/NotFoundView.vue";
import PresetManagementView from "@/views/PresetManagementView.vue";
import PresetPaperDetailView from "@/views/PresetPaperDetailView.vue";
import PresetPaperEditorView from "@/views/PresetPaperEditorView.vue";
import PresetShelfView from "@/views/PresetShelfView.vue";
import QuestionStatsView from "@/views/QuestionStatsView.vue";
import ReviewView from "@/views/ReviewView.vue";
import GenerationView from "@/views/GenerationView.vue";
import ExerciseView from "@/views/ExerciseView.vue";
import ExerciseResultView from "@/views/ExerciseResultView.vue";
import FeedbackView from "@/views/FeedbackView.vue";
import HistoryView from "@/views/HistoryView.vue";
import MasteryView from "@/views/MasteryView.vue";
import ModelSettingsView from "@/views/ModelSettingsView.vue";
import RecommendationView from "@/views/RecommendationView.vue";
import WrongReviewView from "@/views/WrongReviewView.vue";
import WorkbookExportView from "@/views/WorkbookExportView.vue";
import WorkbookView from "@/views/WorkbookView.vue";
import StudentHomeView from "@/views/StudentHomeView.vue";
import UserSettingsView from "@/views/UserSettingsView.vue";

export const routes: RouteRecordRaw[] = [
  {
    path: "/login",
    name: "login",
    component: LoginView,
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
        component: StudentHomeView,
      },
      {
        path: "generate",
        name: "generate",
        component: GenerationView,
      },
      { path: "assistant", name: "assistant", component: AssistantView },
      {
        path: "settings",
        name: "settings",
        component: UserSettingsView,
      },
      {
        path: "settings/model",
        name: "model-settings",
        component: ModelSettingsView,
      },
      {
        path: "workbook/new",
        name: "workbook-new",
        component: WorkbookView,
      },
      {
        path: "preset-papers",
        name: "preset-papers",
        component: PresetShelfView,
      },
      {
        path: "preset-papers/:id",
        name: "preset-paper-detail",
        component: PresetPaperDetailView,
      },
      { path: "history", name: "history", component: HistoryView },
      { path: "feedback", name: "feedback", component: FeedbackView },
      { path: "workbooks", name: "workbooks", component: WorkbookExportView },
      { path: "mastery", name: "mastery", component: MasteryView },
      {
        path: "recommendations",
        name: "recommendations",
        component: RecommendationView,
      },
      { path: "wrong", name: "wrong-review", component: WrongReviewView },
      { path: "exercises/:id", name: "exercise", component: ExerciseView },
      { path: "exercises/:id/result", name: "exercise-result", component: ExerciseResultView },
      {
        path: "admin",
        name: "admin",
        component: AdminHomeView,
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/knowledge",
        name: "admin-knowledge",
        component: KnowledgeManagementView,
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/knowledge-base",
        name: "admin-knowledge-base",
        component: KnowledgeBaseView,
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/review",
        name: "admin-review",
        component: ReviewView,
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/question-stats",
        name: "admin-question-stats",
        component: QuestionStatsView,
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/preset-papers",
        name: "admin-preset-papers",
        component: PresetManagementView,
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/usage",
        name: "admin-usage",
        component: AdminUsageView,
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/preset-papers/new",
        name: "admin-preset-paper-new",
        component: PresetPaperEditorView,
        meta: { roles: ["admin"] },
      },
      {
        path: "admin/preset-papers/:id",
        name: "admin-preset-paper-edit",
        component: PresetPaperEditorView,
        meta: { roles: ["admin"] },
      },
    ],
  },
  {
    path: "/:pathMatch(.*)*",
    name: "not-found",
    component: NotFoundView,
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
