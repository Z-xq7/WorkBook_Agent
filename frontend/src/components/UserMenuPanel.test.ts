import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { useAuthStore } from "@/stores/auth";
import { useUserSettingsStore } from "@/stores/userSettings";

import UserMenuPanel from "./UserMenuPanel.vue";

const Empty = { template: "<div />" };

function makeRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/", name: "home", component: Empty },
      { path: "/login", name: "login", component: Empty },
      { path: "/settings", name: "settings", component: Empty },
      { path: "/workbooks", name: "workbooks", component: Empty },
      { path: "/wrong", name: "wrong-review", component: Empty },
      { path: "/mastery", name: "mastery", component: Empty },
      { path: "/admin", name: "admin", component: Empty },
      { path: "/admin/review", name: "admin-review", component: Empty },
      { path: "/admin/question-stats", name: "admin-question-stats", component: Empty },
      { path: "/admin/preset-papers", name: "admin-preset-papers", component: Empty },
    ],
  });
}

async function mountPanel() {
  const pinia = createPinia();
  setActivePinia(pinia);
  const router = makeRouter();
  await router.push("/");
  await router.isReady();
  const wrapper = mount(UserMenuPanel, {
    global: { plugins: [pinia, router] },
    attachTo: document.body,
  });
  return { wrapper, router };
}

function setUser(role: "student" | "admin") {
  const auth = useAuthStore();
  auth.accessToken = "token";
  auth.user = {
    id: role === "admin" ? "a1" : "s1",
    login: role === "admin" ? "admin@example.com" : "student@example.com",
    role,
  };
  auth.initialized = true;
  const settings = useUserSettingsStore();
  settings.settings = {
    account: {
      login: role === "admin" ? "admin@example.com" : "student@example.com",
      role,
    },
    profile: {
      nickname: role === "admin" ? "管理员" : "曾同学",
      display_name: role === "admin" ? "管理员" : "曾同学",
      gender: "unspecified",
      age: null,
      email: role === "admin" ? null : "bound@example.com",
      student_no: null,
    },
    preferences: settings.preferences,
    deletion: null,
  };
  settings.loaded = true;
}

describe("UserMenuPanel", () => {
  beforeEach(() => {
    document.body.innerHTML = "";
    vi.restoreAllMocks();
  });

  it("shows student shortcuts, personal settings and logout without admin entry", async () => {
    const { wrapper, router } = await mountPanel();
    setUser("student");
    await flushPromises();

    expect(wrapper.find(".user-menu__identity strong").text()).toBe("曾同学");
    expect(wrapper.find(".user-menu__identity span").text()).toBe(
      "学生 · bound@example.com",
    );
    expect(wrapper.find(".user-menu__avatar").text()).toBe("曾");
    const shortcutLabels = wrapper
      .findAll(".user-menu__shortcut")
      .map((link) => link.text());
    expect(shortcutLabels).toEqual(["我的组卷", "错题本", "学情报告"]);
    const items = wrapper.findAll(".user-menu__item").map((item) => item.text());
    expect(items).toEqual(["个人设置", "退出登录"]);
    expect(wrapper.text()).not.toContain("管理端");
    expect(wrapper.text()).not.toContain("深色");
    expect(document.activeElement).toBe(wrapper.element);

    await wrapper.find('a[href="/wrong"]').trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/wrong");
    expect(wrapper.emitted("close")).toBeTruthy();
    wrapper.unmount();
  });

  it("shows admin shortcuts and no admin entry for administrators", async () => {
    const { wrapper, router } = await mountPanel();
    setUser("admin");
    await flushPromises();
    const shortcuts = wrapper.findAll(".user-menu__shortcut");
    expect(shortcuts.map((link) => link.text())).toEqual([
      "题目审核",
      "题库统计",
      "预置卷管理",
    ]);
    expect(shortcuts.map((link) => link.attributes("href"))).toEqual([
      "/admin/review",
      "/admin/question-stats",
      "/admin/preset-papers",
    ]);
    const items = wrapper.findAll(".user-menu__item");
    expect(items.map((item) => item.text())).toEqual(["个人设置", "退出登录"]);
    expect(wrapper.text()).not.toContain("管理端");
    expect(wrapper.text()).not.toContain("我的组卷");
    expect(wrapper.text()).not.toContain("错题本");
    expect(wrapper.text()).not.toContain("学情报告");
    expect(wrapper.find(".user-menu__identity span").text()).toBe(
      "管理员 · admin@example.com",
    );

    await shortcuts[0]!.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/admin/review");
    wrapper.unmount();
  });

  it("closes on Escape and outside pointerdown but not inside clicks", async () => {
    const { wrapper } = await mountPanel();
    setUser("student");
    await flushPromises();

    await wrapper.trigger("pointerdown");
    expect(wrapper.emitted("close")).toBeFalsy();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(wrapper.emitted("close")).toHaveLength(1);

    wrapper.element.dispatchEvent(
      new Event("pointerdown", { bubbles: true }),
    );
    expect(wrapper.emitted("close")).toHaveLength(1);
    document.body.dispatchEvent(
      new Event("pointerdown", { bubbles: true }),
    );
    expect(wrapper.emitted("close")).toHaveLength(2);
    wrapper.unmount();
  });

  it("ignores pointerdown on the menu trigger and logs out", async () => {
    const { wrapper, router } = await mountPanel();
    setUser("student");
    await flushPromises();
    const auth = useAuthStore();
    const logoutSpy = vi.spyOn(auth, "logout").mockResolvedValue(true);

    const trigger = document.createElement("button");
    trigger.dataset.userMenuTrigger = "";
    document.body.append(trigger);
    trigger.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    expect(wrapper.emitted("close")).toBeFalsy();

    const logout = wrapper.find(".user-menu__logout");
    expect(logout.text()).toBe("退出登录");
    await logout.trigger("click");
    await flushPromises();
    expect(logoutSpy).toHaveBeenCalledTimes(1);
    expect(router.currentRoute.value.path).toBe("/login");
    expect(wrapper.emitted("close")).toBeTruthy();
    wrapper.unmount();
    trigger.remove();
  });
  it("moves focus between menu items with arrow keys", async () => {
    const { wrapper } = await mountPanel();
    setUser("student");
    await flushPromises();

    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }),
    );
    expect(document.activeElement?.textContent).toContain("我的组卷");
    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "End", bubbles: true }),
    );
    expect(document.activeElement?.textContent).toContain("退出登录");
    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true }),
    );
    expect(document.activeElement?.textContent).toContain("个人设置");
    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Home", bubbles: true }),
    );
    expect(document.activeElement?.textContent).toContain("我的组卷");
    wrapper.unmount();
  });

});
