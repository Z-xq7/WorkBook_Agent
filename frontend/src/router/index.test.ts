import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as authApi from "@/api/auth";
import { useAuthStore } from "@/stores/auth";
import { ROUTE_TITLES, createAppRouter } from "./index";


vi.mock("@/api/auth", () => ({
  login: vi.fn(),
  refresh: vi.fn(),
  logout: vi.fn(),
  getMe: vi.fn(),
}));


describe("role routes", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(authApi.refresh).mockRejectedValue(new Error("not signed in"));
  });

  it("sends unauthenticated visitors to login", async () => {
    const router = createAppRouter();
    await router.push("/");
    expect(router.currentRoute.value.name).toBe("login");
  });

  it("denies the admin route to a student and returns them home", async () => {
    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    const router = createAppRouter();

    await router.push("/admin");
    expect(router.currentRoute.value.name).toBe("home");
  });

  it("admits an administrator and redirects them away from login", async () => {
    const store = useAuthStore();
    store.accessToken = "admin-token";
    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    store.initialized = true;
    const router = createAppRouter();

    await router.push("/admin");
    expect(router.currentRoute.value.name).toBe("admin");
    await router.push("/login");
    expect(router.currentRoute.value.name).toBe("admin");
  });

  it("protects the knowledge workspace with the administrator role", async () => {
    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    const router = createAppRouter();

    await router.push("/admin/knowledge");
    expect(router.currentRoute.value.name).toBe("home");

    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/admin/knowledge");
    expect(router.currentRoute.value.name).toBe("admin-knowledge");
  });

  it("protects the knowledge base workspace with the administrator role", async () => {
    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    const router = createAppRouter();

    await router.push("/admin/knowledge-base");
    expect(router.currentRoute.value.name).toBe("home");

    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/admin/knowledge-base");
    expect(router.currentRoute.value.name).toBe("admin-knowledge-base");
  });

  it("shows the fallback page but redirects signed-in users away from login", async () => {
    const store = useAuthStore();
    store.accessToken = "admin-token";
    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    store.initialized = true;
    const router = createAppRouter();

    await router.push("/unknown");
    expect(router.currentRoute.value.name).toBe("not-found");
    await router.push("/login");
    expect(router.currentRoute.value.name).toBe("admin");
  });

  it("admits students and administrators to the generation workspace", async () => {
    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    const router = createAppRouter();

    await router.push("/generate");
    expect(router.currentRoute.value.name).toBe("generate");

    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/generate");
    expect(router.currentRoute.value.name).toBe("generate");
  });

  it("admits students and administrators to the recommendation workspace", async () => {
    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    const router = createAppRouter();

    await router.push("/recommendations");
    expect(router.currentRoute.value.name).toBe("recommendations");

    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/recommendations");
    expect(router.currentRoute.value.name).toBe("recommendations");
  });

  it("requires login for the workbook assembly workspace", async () => {
    const router = createAppRouter();
    await router.push("/workbook/new");
    expect(router.currentRoute.value.name).toBe("login");

    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    await router.push("/workbook/new");
    expect(router.currentRoute.value.name).toBe("workbook-new");

    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/workbook/new");
    expect(router.currentRoute.value.name).toBe("workbook-new");
  });

  it("protects the review workspace with the administrator role", async () => {
    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    const router = createAppRouter();

    await router.push("/admin/review");
    expect(router.currentRoute.value.name).toBe("home");
    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/admin/review");
    expect(router.currentRoute.value.name).toBe("admin-review");
  });

  it("protects the question statistics workspace with the administrator role", async () => {
    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    const router = createAppRouter();

    await router.push("/admin/question-stats");
    expect(router.currentRoute.value.name).toBe("home");
    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/admin/question-stats");
    expect(router.currentRoute.value.name).toBe("admin-question-stats");
  });

  it("requires login for preset paper shelf and detail routes", async () => {
    const router = createAppRouter();
    await router.push("/preset-papers");
    expect(router.currentRoute.value.name).toBe("login");
    await router.push("/preset-papers/paper-1");
    expect(router.currentRoute.value.name).toBe("login");

    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    await router.push("/preset-papers");
    expect(router.currentRoute.value.name).toBe("preset-papers");
    await router.push("/preset-papers/paper-1");
    expect(router.currentRoute.value.name).toBe("preset-paper-detail");

    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/preset-papers");
    expect(router.currentRoute.value.name).toBe("preset-papers");
  });

  it("protects preset paper management routes with the administrator role", async () => {
    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    const router = createAppRouter();

    for (const path of [
      "/admin/preset-papers",
      "/admin/preset-papers/new",
      "/admin/preset-papers/paper-1",
    ]) {
      await router.push(path);
      expect(router.currentRoute.value.name).toBe("home");
    }

    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/admin/preset-papers");
    expect(router.currentRoute.value.name).toBe("admin-preset-papers");
    await router.push("/admin/preset-papers/new");
    expect(router.currentRoute.value.name).toBe("admin-preset-paper-new");
    await router.push("/admin/preset-papers/paper-1");
    expect(router.currentRoute.value.name).toBe("admin-preset-paper-edit");
  });

  it("requires login for the export records route", async () => {
    const router = createAppRouter();
    await router.push("/workbooks");
    expect(router.currentRoute.value.name).toBe("login");

    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    await router.push("/workbooks");
    expect(router.currentRoute.value.name).toBe("workbooks");
  });
});

describe("assistant and model settings routes", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(authApi.refresh).mockRejectedValue(new Error("not signed in"));
  });

  it("requires login for assistant and model settings routes", async () => {
    const router = createAppRouter();
    await router.push("/assistant");
    expect(router.currentRoute.value.name).toBe("login");
    await router.push("/settings/model");
    expect(router.currentRoute.value.name).toBe("login");
  });

  it("admits students and administrators to assistant and model settings", async () => {
    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    const router = createAppRouter();

    await router.push("/assistant");
    expect(router.currentRoute.value.name).toBe("assistant");
    await router.push("/settings/model");
    expect(router.currentRoute.value.name).toBe("model-settings");

    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/assistant");
    expect(router.currentRoute.value.name).toBe("assistant");
    await router.push("/settings/model");
    expect(router.currentRoute.value.name).toBe("model-settings");
  });
});

describe("页面标题", () => {
  it("学情报告路由标题与页面 h1 保持一致", () => {
    expect(ROUTE_TITLES.mastery).toBe("学情报告");
    expect(ROUTE_TITLES["admin-question-stats"]).toBe("题库统计");
  });

  it("个人设置路由标题", () => {
    expect(ROUTE_TITLES.settings).toBe("个人设置");
  });
});

describe("个人设置路由", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(authApi.refresh).mockRejectedValue(new Error("not signed in"));
  });

  it("requires login for the personal settings route", async () => {
    const router = createAppRouter();
    await router.push("/settings");
    expect(router.currentRoute.value.name).toBe("login");
  });

  it("admits students and administrators to personal settings", async () => {
    const store = useAuthStore();
    store.accessToken = "student-token";
    store.user = { id: "s1", login: "student@example.com", role: "student" };
    store.initialized = true;
    const router = createAppRouter();
    await router.push("/settings");
    expect(router.currentRoute.value.name).toBe("settings");
    await router.push("/settings/model");
    expect(router.currentRoute.value.name).toBe("model-settings");

    store.user = { id: "a1", login: "admin@example.com", role: "admin" };
    await router.push("/settings");
    expect(router.currentRoute.value.name).toBe("settings");
  });
});

describe("route lazy loading", () => {
  it("视图路由按需加载，仅布局外壳保持静态导入", async () => {
    const { routes } = await import("./index");
    const shell = routes.find((route) => route.path === "/");
    expect(typeof shell?.component).toBe("object");
    const children = (shell?.children ?? []).filter((route) => route.component);
    expect(children.length).toBeGreaterThanOrEqual(24);
    for (const child of children) {
      expect(typeof child.component).toBe("function");
    }
    expect(typeof routes.find((route) => route.path === "/login")?.component).toBe(
      "function",
    );
    expect(typeof routes.find((route) => route.path === "/:pathMatch(.*)*")?.component).toBe(
      "function",
    );
  });
});
