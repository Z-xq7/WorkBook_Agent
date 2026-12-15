import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as authApi from "@/api/auth";
import { useAuthStore } from "./auth";


vi.mock("@/api/auth", () => ({
  login: vi.fn(),
  refresh: vi.fn(),
  logout: vi.fn(),
  getMe: vi.fn(),
}));

const student = { id: "student-1", login: "student@example.com", role: "student" as const };
const session = {
  access_token: "access-1",
  token_type: "bearer" as const,
  expires_in: 1800,
  user: student,
};


describe("auth store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    sessionStorage.clear();
    localStorage.clear();
    vi.resetAllMocks();
  });

  it("restores a student session without persisting the access token", async () => {
    vi.mocked(authApi.refresh).mockResolvedValue(session);
    const store = useAuthStore();

    await store.restore();

    expect(store.accessToken).toBe("access-1");
    expect(store.user?.role).toBe("student");
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("tracks login pending state and exposes a stable failure message", async () => {
    vi.mocked(authApi.login).mockRejectedValue(new Error("server detail that must not be rendered"));
    const store = useAuthStore();

    const operation = store.login({ login: "student@example.com", password: "wrong password" });
    expect(store.isSubmitting).toBe(true);
    await operation;

    expect(store.isSubmitting).toBe(false);
    expect(store.accessToken).toBeNull();
    expect(store.notice).toBe("登录未成功，请检查账号和密码后重试");
  });

  it("clears local credentials and records a visible notice when logout cannot reach the server", async () => {
    vi.mocked(authApi.login).mockResolvedValue(session);
    vi.mocked(authApi.logout).mockRejectedValue(new Error("network unavailable"));
    const store = useAuthStore();
    await store.login({ login: "student@example.com", password: "correct password" });

    await store.logout();

    expect(store.accessToken).toBeNull();
    expect(store.user).toBeNull();
    expect(store.notice).toContain("未能通知服务器");
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.getItem("workbook.logoutPending")).toBe("1");
  });

  it("finishes a pending logout on restore instead of silently signing back in", async () => {
    sessionStorage.setItem("workbook.logoutPending", "1");
    vi.mocked(authApi.logout).mockResolvedValue();
    const store = useAuthStore();

    await store.restore();

    expect(authApi.logout).toHaveBeenCalledTimes(1);
    expect(authApi.refresh).not.toHaveBeenCalled();
    expect(store.accessToken).toBeNull();
    expect(sessionStorage.getItem("workbook.logoutPending")).toBeNull();
  });

  it("clears an expired session", async () => {
    vi.mocked(authApi.login).mockResolvedValue(session);
    const store = useAuthStore();
    await store.login({ login: "student@example.com", password: "correct password" });

    store.expireSession();

    expect(store.accessToken).toBeNull();
    expect(store.user).toBeNull();
    expect(store.initialized).toBe(true);
    expect(store.notice).toBe("登录已过期，请重新登录");
  });
});
