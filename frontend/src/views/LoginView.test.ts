import ElementPlus from "element-plus";
import { createPinia, setActivePinia } from "pinia";
import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as authApi from "@/api/auth";
import { ApiError } from "@/api/http";
import { createAppRouter } from "@/router";
import { useAuthStore } from "@/stores/auth";
import LoginView from "./LoginView.vue";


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


describe("login view", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
  });

  it("submits with keyboard-accessible form controls and disables duplicate submits", async () => {
    let resolveLogin: ((value: typeof session) => void) | undefined;
    vi.mocked(authApi.login).mockReturnValue(
      new Promise((resolve) => {
        resolveLogin = resolve;
      }),
    );
    const router = createAppRouter();
    await router.push("/login");
    await router.isReady();
    const wrapper = mount(LoginView, {
      global: { plugins: [ElementPlus, router] },
    });

    await wrapper.get<HTMLInputElement>("#login").setValue("student@example.com");
    await wrapper.get<HTMLInputElement>("#password").setValue("correct password");
    await wrapper.get("form").trigger("submit");

    expect((wrapper.get("button[type=submit]").element as HTMLButtonElement).disabled).toBe(true);
    resolveLogin?.(session);
    await flushPromises();
    expect(authApi.login).toHaveBeenCalledWith({
      login: "student@example.com",
      password: "correct password",
    });
    expect((wrapper.get("button[type=submit]").element as HTMLButtonElement).disabled).toBe(false);
  });

  it("shows and focuses an accessible error summary associated with both fields", async () => {
    vi.mocked(authApi.login).mockRejectedValue(
      new ApiError(401, "AUTH_INVALID_CREDENTIALS", "登录名或密码错误", "trace"),
    );
    const router = createAppRouter();
    await router.push("/login");
    await router.isReady();
    const wrapper = mount(LoginView, {
      attachTo: document.body,
      global: { plugins: [ElementPlus, router] },
    });

    await wrapper.get("#login").setValue("student@example.com");
    await wrapper.get("#password").setValue("wrong password");
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    const alert = wrapper.get("[role=alert]");
    expect(alert.text()).toContain("登录名或密码错误");
    expect(document.activeElement).toBe(alert.element);
    expect(wrapper.get("#login").attributes("aria-describedby")).toContain("login-error");
    expect(wrapper.get("#password").attributes("aria-describedby")).toContain("login-error");
    wrapper.unmount();
  });
});
