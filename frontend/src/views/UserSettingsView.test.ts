import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as api from "@/api/userSettings";
import type { UserSettingsView as UserSettingsData } from "@/api/userSettings";
import { ApiError } from "@/api/http";
import { useAuthStore } from "@/stores/auth";
import { usePetStore } from "@/stores/pagePet";
import { useUserSettingsStore } from "@/stores/userSettings";
import { triggerBlobDownload } from "@/utils/download";
import { readPetSettings } from "@/utils/pagePagePet";
import UserSettingsView from "./UserSettingsView.vue";

vi.mock("@/api/userSettings", () => ({
  getUserSettings: vi.fn(),
  updateProfile: vi.fn(),
  updatePreferences: vi.fn(),
  changePassword: vi.fn(),
  downloadUserData: vi.fn(),
  requestAccountDeletion: vi.fn(),
  cancelAccountDeletion: vi.fn(),
  parseUserSettings: vi.fn(),
}));

vi.mock("@/api/auth", () => ({
  login: vi.fn(),
  refresh: vi.fn(),
  logout: vi.fn().mockResolvedValue(undefined),
  getMe: vi.fn(),
}));

vi.mock("@/utils/download", () => ({
  triggerBlobDownload: vi.fn(),
}));

const Empty = { template: "<div />" };

function makeView(overrides: Partial<UserSettingsData> = {}): UserSettingsData {
  return {
    account: { login: "student@example.com", role: "student" },
    profile: {
      nickname: "曾同学",
      display_name: "曾同学",
      gender: "female",
      age: 20,
      email: "student@example.com",
      student_no: "2023013419",
    },
    preferences: {
      daily_goal: 15,
      default_question_count: 15,
      default_difficulty: "auto",
      reference_mastery_enabled: true,
      default_question_type_counts: null,
      feedback_notice_enabled: true,
      review_due_notice_enabled: true,
      daily_reminder_enabled: false,
      daily_reminder_time: null,
    },
    deletion: null,
    ...overrides,
  };
}

async function mountSettings(options: {
  role?: "student" | "admin";
  initialView?: UserSettingsData;
} = {}) {
  const pinia = createPinia();
  setActivePinia(pinia);
  const auth = useAuthStore();
  const role = options.role ?? "student";
  auth.accessToken = "token";
  auth.user = {
    id: role === "admin" ? "a1" : "s1",
    login: role === "admin" ? "admin@example.com" : "student@example.com",
    role,
  };
  auth.initialized = true;
  const initialView = options.initialView ?? makeView();
  vi.mocked(api.getUserSettings).mockResolvedValueOnce(initialView);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/settings", name: "settings", component: Empty },
      { path: "/settings/model", name: "model-settings", component: Empty },
      { path: "/login", name: "login", component: Empty },
      { path: "/", name: "home", component: Empty },
    ],
  });
  await router.push("/settings");
  await router.isReady();
  const wrapper = mount(UserSettingsView, {
    global: { plugins: [pinia, router] },
  });
  await flushPromises();
  return { wrapper, router, auth, store: useUserSettingsStore(), initialView };
}

describe("UserSettingsView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows loading, error and retry states", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const auth = useAuthStore();
    auth.accessToken = "token";
    auth.user = { id: "s1", login: "student@example.com", role: "student" };
    auth.initialized = true;
    let rejectFirst: (reason: unknown) => void = () => undefined;
    vi.mocked(api.getUserSettings).mockReturnValueOnce(
      new Promise<UserSettingsData>((_resolve, reject) => {
        rejectFirst = reject;
      }),
    );
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/settings", name: "settings", component: Empty },
        { path: "/settings/model", name: "model-settings", component: Empty },
        { path: "/login", name: "login", component: Empty },
      ],
    });
    await router.push("/settings");
    await router.isReady();
    const wrapper = mount(UserSettingsView, {
      global: { plugins: [pinia, router] },
    });
    expect(wrapper.text()).toContain("正在加载个人设置…");

    rejectFirst(new ApiError(500, "INTERNAL_ERROR", "个人设置加载失败"));
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("个人设置加载失败");
    expect(wrapper.findAll(".settings-card")).toHaveLength(0);

    vi.mocked(api.getUserSettings).mockResolvedValueOnce(makeView());
    const retry = wrapper
      .findAll("button")
      .find((button) => button.text() === "重试");
    expect(retry).toBeTruthy();
    await retry!.trigger("click");
    await flushPromises();
    expect(wrapper.find("#settings-title").text()).toBe("个人设置");
    expect(wrapper.find("#settings-nickname").element).toHaveProperty(
      "value",
      "曾同学",
    );
    wrapper.unmount();
  });

  it("renders six sections including companion and navigates section buttons", async () => {
    const { wrapper } = await mountSettings();
    expect(wrapper.findAll(".settings-card")).toHaveLength(6);
    expect(wrapper.findAll(".settings-nav__item").map((item) => item.text())).toEqual([
      "个人资料",
      "账号与安全",
      "学习偏好",
      "学习伙伴",
      "通知提醒",
      "数据与隐私",
    ]);
    const navButtons = wrapper.findAll(".settings-nav__item");
    expect(navButtons[0].attributes("aria-selected")).toBe("true");
    await navButtons[3].trigger("click");
    expect(navButtons[3].attributes("aria-selected")).toBe("true");
    expect(navButtons[0].attributes("aria-selected")).toBe("false");
    wrapper.unmount();
  });

  it("学习伙伴分区即时修改桌宠总开关、显示范围与主动程度并存入本机", async () => {
    const { wrapper } = await mountSettings();
    const navButtons = wrapper.findAll(".settings-nav__item");
    await navButtons[3]!.trigger("click");
    const card = wrapper.find("#settings-companion");
    expect(card.text()).toContain("学习伙伴");
    expect(card.text()).toContain("页页的设置保存在本机，只对当前账号生效");

    const pet = usePetStore();
    expect(pet.userId).toBe("s1");
    expect(pet.settings).toEqual({
      enabled: true,
      scope: "all",
      temperament: "standard",
      seasonal: true,
    });

    await card.find("#settings-pet-enabled").setValue(false);
    expect(pet.settings.enabled).toBe(false);
    await card.find("#settings-pet-enabled").setValue(true);
    expect(pet.settings.enabled).toBe(true);

    const segmented = card.findAll(".settings-segmented");
    expect(segmented).toHaveLength(2);
    expect(segmented[0]!.findAll("button").map((b) => b.text())).toEqual([
      "全站跟随",
      "仅首页显示",
    ]);
    expect(segmented[1]!.findAll("button").map((b) => b.text())).toEqual([
      "安静",
      "标准",
      "活泼",
    ]);
    await segmented[0]!.findAll("button")[1]!.trigger("click");
    expect(pet.settings.scope).toBe("home");
    await segmented[1]!.findAll("button")[0]!.trigger("click");
    expect(pet.settings.temperament).toBe("quiet");
    expect(card.text()).toContain("安静：不主动搭话");
    expect(readPetSettings("s1")).toMatchObject({ scope: "home", temperament: "quiet" });
    expect(readPetSettings("other-user").scope).toBe("all");
    wrapper.unmount();
  });

  it("validates and saves profile fields, updating the shared display name", async () => {
    const { wrapper, store } = await mountSettings();
    const updated = makeView({
      profile: {
        ...makeView().profile,
        nickname: "新昵称",
        display_name: "新昵称",
        gender: "male",
        age: 21,
        student_no: "2024_abc",
      },
    });
    vi.mocked(api.updateProfile).mockResolvedValueOnce(updated);

    await wrapper.find("#settings-age").setValue("101");
    await wrapper.find("#settings-profile form").trigger("submit");
    expect(wrapper.find("#settings-profile [role='alert']").text()).toContain(
      "年龄必须在 10 到 100 之间",
    );
    expect(api.updateProfile).not.toHaveBeenCalled();

    await wrapper.find("#settings-nickname").setValue("  新昵称  ");
    await wrapper.find("#settings-gender").setValue("male");
    await wrapper.find("#settings-age").setValue("21");
    await wrapper.find("#settings-student-no").setValue(" 2024_abc ");
    await wrapper.find("#settings-profile form").trigger("submit");
    await flushPromises();

    expect(api.updateProfile).toHaveBeenCalledWith({
      nickname: "新昵称",
      gender: "male",
      age: 21,
      email: "student@example.com",
      student_no: "2024_abc",
    });
    expect(wrapper.find("#settings-profile [role='status']").text()).toBe(
      "资料已保存",
    );
    expect(store.displayName).toBe("新昵称");
    expect(wrapper.find(".settings-profile-preview strong").text()).toBe("新昵称");
    expect(wrapper.find(".settings-avatar").text()).toBe("新");
    wrapper.unmount();
  });

  it("shows server profile errors and saves or clears the bound email", async () => {
    const { wrapper } = await mountSettings();
    const failed = new ApiError(409, "EMAIL_ALREADY_IN_USE", "该邮箱已被其他账号绑定");
    vi.mocked(api.updateProfile).mockRejectedValueOnce(failed);
    await wrapper.find("#settings-email").setValue("taken@example.com");
    const saveButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "保存邮箱");
    await saveButton!.trigger("click");
    await flushPromises();
    expect(wrapper.find("#settings-security [role='alert']").text()).toBe(
      "该邮箱已被其他账号绑定",
    );

    const savedView = makeView({
      profile: { ...makeView().profile, email: "new@example.com" },
    });
    vi.mocked(api.updateProfile).mockResolvedValueOnce(savedView);
    await wrapper.find("#settings-email").setValue(" new@example.com ");
    await saveButton!.trigger("click");
    await flushPromises();
    expect(api.updateProfile).toHaveBeenLastCalledWith({
      nickname: "曾同学",
      gender: "female",
      age: 20,
      email: "new@example.com",
      student_no: "2023013419",
    });
    expect(wrapper.find("#settings-security [role='status']").text()).toBe(
      "邮箱已保存",
    );

    const clearedView = makeView({
      profile: { ...makeView().profile, email: null },
    });
    vi.mocked(api.updateProfile).mockResolvedValueOnce(clearedView);
    const clearButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "解除绑定");
    expect(clearButton).toBeTruthy();
    await clearButton!.trigger("click");
    await flushPromises();
    expect(api.updateProfile).toHaveBeenLastCalledWith(
      expect.objectContaining({ email: null }),
    );
    expect(wrapper.find("#settings-security [role='status']").text()).toBe(
      "邮箱已解除绑定",
    );
    expect(
      wrapper.findAll("button").some((button) => button.text() === "解除绑定"),
    ).toBe(false);
    wrapper.unmount();
  });

  it("validates password form and redirects to login after success", async () => {
    const { wrapper, router, auth } = await mountSettings();
    const form = wrapper.find("#settings-security form");
    const submit = async () => {
      await form.trigger("submit");
      await flushPromises();
    };
    await submit();
    expect(wrapper.find("#settings-security [role='alert']").text()).toBe(
      "请输入当前密码",
    );
    await wrapper.find("#settings-current-password").setValue("old password value");
    await wrapper.find("#settings-new-password").setValue("short");
    await wrapper.find("#settings-confirm-password").setValue("short");
    await submit();
    expect(wrapper.find("#settings-security [role='alert']").text()).toContain(
      "新密码长度必须在 12 到 256 个字符之间",
    );
    await wrapper.find("#settings-new-password").setValue("new password value");
    await wrapper.find("#settings-confirm-password").setValue("different password");
    await submit();
    expect(wrapper.find("#settings-security [role='alert']").text()).toBe(
      "两次输入的新密码不一致",
    );
    await wrapper.find("#settings-confirm-password").setValue("old password value");
    await wrapper.find("#settings-new-password").setValue("old password value");
    await submit();
    expect(wrapper.find("#settings-security [role='alert']").text()).toBe(
      "新密码不能与当前密码相同",
    );
    expect(api.changePassword).not.toHaveBeenCalled();

    await wrapper.find("#settings-new-password").setValue("new password value");
    await wrapper.find("#settings-confirm-password").setValue("new password value");
    vi.mocked(api.changePassword).mockRejectedValueOnce(
      new ApiError(400, "CURRENT_PASSWORD_INVALID", "当前密码不正确"),
    );
    await submit();
    expect(wrapper.find("#settings-security [role='alert']").text()).toBe(
      "当前密码不正确",
    );
    expect(router.currentRoute.value.path).toBe("/settings");

    vi.mocked(api.changePassword).mockResolvedValueOnce(undefined);
    await submit();
    expect(api.changePassword).toHaveBeenLastCalledWith({
      current_password: "old password value",
      new_password: "new password value",
    });
    expect(router.currentRoute.value.path).toBe("/login");
    expect(auth.notice).toBe("密码已修改，请使用新密码重新登录");
    expect(auth.user).toBeNull();
    wrapper.unmount();
  });

  it("页面不再提供默认导出格式设置", async () => {
    const { wrapper } = await mountSettings();
    expect(wrapper.text()).not.toContain("默认导出格式");
    expect(wrapper.find("#settings-format-docx").exists()).toBe(false);
    expect(wrapper.find("#settings-format-pdf").exists()).toBe(false);
    expect(wrapper.find("#settings-format-markdown").exists()).toBe(false);
    wrapper.unmount();
  });

  it("validates and saves learning preferences while preserving saved notification fields", async () => {
    const { wrapper } = await mountSettings({
      initialView: makeView({
        preferences: {
          ...makeView().preferences,
          feedback_notice_enabled: false,
          daily_reminder_enabled: true,
          daily_reminder_time: "07:30",
        },
      }),
    });
    const form = wrapper.find("#settings-preferences form");
    const submit = async () => {
      await form.trigger("submit");
      await flushPromises();
    };
    await wrapper.find("#settings-daily-goal").setValue("4");
    await submit();
    expect(wrapper.find("#settings-preferences [role='alert']").text()).toBe(
      "每日目标题量必须在 5 到 50 之间",
    );
    await wrapper.find("#settings-daily-goal").setValue("30");
    await wrapper.find("#settings-default-count").setValue("10");
    await wrapper.find("#settings-default-difficulty").setValue("intermediate");
    expect(api.updatePreferences).not.toHaveBeenCalled();

    const updated = makeView({
      preferences: {
        ...makeView().preferences,
        daily_goal: 30,
        default_question_count: 10,
        default_difficulty: "intermediate",
        feedback_notice_enabled: false,
        daily_reminder_enabled: true,
        daily_reminder_time: "07:30",
      },
    });
    vi.mocked(api.updatePreferences).mockResolvedValueOnce(updated);
    await submit();
    expect(api.updatePreferences).toHaveBeenCalledWith({
      daily_goal: 30,
      default_question_count: 10,
      default_difficulty: "intermediate",
      reference_mastery_enabled: true,
      default_question_type_counts: null,
      feedback_notice_enabled: false,
      review_due_notice_enabled: true,
      daily_reminder_enabled: true,
      daily_reminder_time: "07:30",
    });
    expect(wrapper.find("#settings-preferences [role='status']").text()).toBe(
      "学习偏好已保存",
    );
    wrapper.unmount();
  });

  it("saves reference mastery, type ratios and review due notice preferences", async () => {
    const { wrapper } = await mountSettings();
    const form = wrapper.find("#settings-preferences form");
    expect(wrapper.find("#settings-type-count-single_choice").exists()).toBe(false);
    await wrapper.find("#settings-type-counts-enabled").setValue(true);
    const singleInput = wrapper.find("#settings-type-count-single_choice");
    expect(singleInput.exists()).toBe(true);
    expect((singleInput.element as HTMLInputElement).disabled).toBe(false);
    expect((singleInput.element as HTMLInputElement).value).toBe("15");

    await singleInput.setValue("0");
    await form.trigger("submit");
    await flushPromises();
    expect(wrapper.find("#settings-preferences [role='alert']").text()).toBe(
      "默认题型配比合计必须在 5 到 20 题之间",
    );
    expect(api.updatePreferences).not.toHaveBeenCalled();

    await singleInput.setValue("8");
    await wrapper.find("#settings-type-count-short_answer").setValue("4");
    await wrapper.find("#settings-type-count-coding").setValue("3");
    await wrapper.find("#settings-reference-mastery").setValue(false);
    const counts = {
      single_choice: 8,
      multiple_choice: 0,
      judge: 0,
      fill_blank: 0,
      code_fill: 0,
      short_answer: 4,
      coding: 3,
    };
    const learningSaved = makeView({
      preferences: {
        ...makeView().preferences,
        reference_mastery_enabled: false,
        default_question_type_counts: counts,
      },
    });
    vi.mocked(api.updatePreferences).mockResolvedValueOnce(learningSaved);
    await form.trigger("submit");
    await flushPromises();
    expect(api.updatePreferences).toHaveBeenLastCalledWith({
      daily_goal: 15,
      default_question_count: 15,
      default_difficulty: "auto",
      reference_mastery_enabled: false,
      default_question_type_counts: counts,
      feedback_notice_enabled: true,
      review_due_notice_enabled: true,
      daily_reminder_enabled: false,
      daily_reminder_time: null,
    });
    expect(wrapper.find("#settings-preferences [role='status']").text()).toBe(
      "学习偏好已保存",
    );

    const noticeForm = wrapper.find("#settings-notifications form");
    await wrapper.find("#settings-review-due-notice").setValue(false);
    const noticeSaved = makeView({
      preferences: {
        ...learningSaved.preferences,
        review_due_notice_enabled: false,
      },
    });
    vi.mocked(api.updatePreferences).mockResolvedValueOnce(noticeSaved);
    await noticeForm.trigger("submit");
    await flushPromises();
    expect(api.updatePreferences).toHaveBeenLastCalledWith({
      daily_goal: 15,
      default_question_count: 15,
      default_difficulty: "auto",
      reference_mastery_enabled: false,
      default_question_type_counts: counts,
      feedback_notice_enabled: true,
      review_due_notice_enabled: false,
      daily_reminder_enabled: false,
      daily_reminder_time: null,
    });
    expect(wrapper.find("#settings-notifications [role='status']").text()).toBe(
      "通知设置已保存",
    );
    wrapper.unmount();
  });

  it("loads saved type ratios and clears them when the switch is turned off", async () => {
    const counts = {
      single_choice: 6,
      multiple_choice: 2,
      judge: 1,
      fill_blank: 1,
      code_fill: 0,
      short_answer: 0,
      coding: 0,
    };
    const { wrapper } = await mountSettings({
      initialView: makeView({
        preferences: {
          ...makeView().preferences,
          reference_mastery_enabled: false,
          default_question_type_counts: counts,
          review_due_notice_enabled: false,
        },
      }),
    });
    expect(
      (wrapper.find("#settings-reference-mastery").element as HTMLInputElement).checked,
    ).toBe(false);
    expect(
      (wrapper.find("#settings-review-due-notice").element as HTMLInputElement).checked,
    ).toBe(false);
    expect(
      (wrapper.find("#settings-type-counts-enabled").element as HTMLInputElement).checked,
    ).toBe(true);
    expect(
      (wrapper.find("#settings-type-count-single_choice").element as HTMLInputElement).value,
    ).toBe("6");
    expect(wrapper.find('[data-testid="settings-type-counts-total"]').text()).toContain(
      "合计 10 题",
    );

    await wrapper.find("#settings-type-counts-enabled").setValue(false);
    const saved = makeView({
      preferences: {
        ...makeView().preferences,
        reference_mastery_enabled: false,
        default_question_type_counts: null,
        review_due_notice_enabled: false,
      },
    });
    vi.mocked(api.updatePreferences).mockResolvedValueOnce(saved);
    await wrapper.find("#settings-preferences form").trigger("submit");
    await flushPromises();
    expect(api.updatePreferences).toHaveBeenLastCalledWith({
      daily_goal: 15,
      default_question_count: 15,
      default_difficulty: "auto",
      reference_mastery_enabled: false,
      default_question_type_counts: null,
      feedback_notice_enabled: true,
      review_due_notice_enabled: false,
      daily_reminder_enabled: false,
      daily_reminder_time: null,
    });
    expect(wrapper.find("#settings-preferences [role='status']").text()).toBe(
      "学习偏好已保存",
    );
    wrapper.unmount();
  });


  it("keeps an unsaved email draft when saving the profile section", async () => {
    const { wrapper } = await mountSettings();
    vi.mocked(api.updateProfile).mockResolvedValueOnce(
      makeView({
        profile: { ...makeView().profile, nickname: "新昵称", display_name: "新昵称" },
      }),
    );
    await wrapper.find("#settings-email").setValue("draft@example.com");
    await wrapper.find("#settings-nickname").setValue("新昵称");
    await wrapper.find("#settings-profile form").trigger("submit");
    await flushPromises();
    expect(api.updateProfile).toHaveBeenLastCalledWith(
      expect.objectContaining({ email: "student@example.com", nickname: "新昵称" }),
    );
    expect((wrapper.find("#settings-email").element as HTMLInputElement).value).toBe(
      "draft@example.com",
    );
    wrapper.unmount();
  });

  it("prevents preference and notification saves from racing each other", async () => {
    const { wrapper } = await mountSettings();
    let resolveSave: (value: UserSettingsData) => void = () => undefined;
    vi.mocked(api.updatePreferences).mockReturnValueOnce(
      new Promise<UserSettingsData>((resolve) => {
        resolveSave = resolve;
      }),
    );
    await wrapper.find("#settings-daily-goal").setValue("30");
    const prefsForm = wrapper.find("#settings-preferences form");
    const noticeForm = wrapper.find("#settings-notifications form");
    await prefsForm.trigger("submit");
    const savePrefsButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "正在保存…");
    expect(savePrefsButton?.attributes("disabled")).toBeDefined();
    const noticeButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "保存通知设置");
    expect(noticeButton?.attributes("disabled")).toBeDefined();
    await noticeForm.trigger("submit");
    expect(api.updatePreferences).toHaveBeenCalledTimes(1);
    resolveSave(makeView({ preferences: { ...makeView().preferences, daily_goal: 30 } }));
    await flushPromises();
    expect(wrapper.find("#settings-preferences [role='status']").text()).toBe(
      "学习偏好已保存",
    );
    wrapper.unmount();
  });

  it("renders model settings entries and passive reminder wording", async () => {
    const { wrapper } = await mountSettings();
    const navLink = wrapper.find(".settings-nav__link");
    expect(navLink.exists()).toBe(true);
    expect(navLink.text()).toContain("模型设置");
    expect(navLink.attributes("href")).toBe("/settings/model");

    const preferences = wrapper.find("#settings-preferences");
    expect(preferences.text()).not.toContain("模型设置");

    const notifications = wrapper.find("#settings-notifications");
    expect(notifications.text()).toContain("打开首页时在页面顶部显示站内提醒");
    expect(notifications.text()).toContain("不发送浏览器推送、短信或邮件");
    expect(notifications.text()).toContain("打开首页会在顶部横幅提示");
    wrapper.unmount();
  });

  it("validates and saves notification settings while preserving saved preference fields", async () => {
    const { wrapper } = await mountSettings();
    const form = wrapper.find("#settings-notifications form");
    expect(
      (wrapper.find("#settings-reminder-time").element as HTMLInputElement).disabled,
    ).toBe(true);
    await wrapper.find("#settings-reminder-enabled").setValue(true);
    expect(
      (wrapper.find("#settings-reminder-time").element as HTMLInputElement).disabled,
    ).toBe(false);
    await form.trigger("submit");
    await flushPromises();
    expect(wrapper.find("#settings-notifications [role='alert']").text()).toBe(
      "开启每日提醒时必须设置提醒时间",
    );
    expect(api.updatePreferences).not.toHaveBeenCalled();

    await wrapper.find("#settings-feedback-notice").setValue(false);
    await wrapper.find("#settings-reminder-time").setValue("07:30");
    const updated = makeView({
      preferences: {
        ...makeView().preferences,
        feedback_notice_enabled: false,
        daily_reminder_enabled: true,
        daily_reminder_time: "07:30",
      },
    });
    vi.mocked(api.updatePreferences).mockResolvedValueOnce(updated);
    await form.trigger("submit");
    await flushPromises();
    expect(api.updatePreferences).toHaveBeenCalledWith({
      daily_goal: 15,
      default_question_count: 15,
      default_difficulty: "auto",
      reference_mastery_enabled: true,
      default_question_type_counts: null,
      feedback_notice_enabled: false,
      review_due_notice_enabled: true,
      daily_reminder_enabled: true,
      daily_reminder_time: "07:30",
    });
    expect(wrapper.find("#settings-notifications [role='status']").text()).toBe(
      "通知设置已保存",
    );
    wrapper.unmount();
  });

  it("exports data and reports download errors", async () => {
    const { wrapper } = await mountSettings();
    const blob = new Blob(["{}"], { type: "application/json" });
    vi.mocked(api.downloadUserData).mockResolvedValueOnce({
      blob,
      filename: "workbook-data-20261226.json",
      contentType: "application/json",
    });
    const exportButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "导出我的数据（JSON）");
    await exportButton!.trigger("click");
    await flushPromises();
    expect(triggerBlobDownload).toHaveBeenCalledWith(
      blob,
      "workbook-data-20261226.json",
    );
    expect(wrapper.find("#settings-privacy [role='status']").text()).toBe(
      "已开始下载学习数据",
    );

    vi.mocked(api.downloadUserData).mockRejectedValueOnce(
      new ApiError(500, "INTERNAL_ERROR", "导出服务暂时不可用"),
    );
    await exportButton!.trigger("click");
    await flushPromises();
    expect(wrapper.find("#settings-privacy [role='alert']").text()).toBe(
      "导出服务暂时不可用",
    );
    wrapper.unmount();
  });

  it("requires confirmation and password for deletion, then redirects", async () => {
    const { wrapper, router, auth } = await mountSettings();
    const requestButton = () =>
      wrapper
        .findAll("button")
        .find((button) => button.text() === "申请注销账号");
    await requestButton()!.trigger("click");
    expect(wrapper.find(".settings-confirm-box").text()).toContain(
      "30 天内重新登录可撤销",
    );
    const cancel = wrapper
      .findAll("button")
      .find((button) => button.text() === "暂不注销");
    await cancel!.trigger("click");
    expect(wrapper.find(".settings-confirm-box").exists()).toBe(false);

    await requestButton()!.trigger("click");
    const confirm = () =>
      wrapper.findAll("button").find((button) => button.text() === "确认注销");
    await confirm()!.trigger("click");
    expect(wrapper.find("#settings-privacy [role='alert']").text()).toBe(
      "请输入当前密码",
    );
    expect(api.requestAccountDeletion).not.toHaveBeenCalled();

    await wrapper.find("#settings-deletion-password").setValue("wrong password");
    vi.mocked(api.requestAccountDeletion).mockRejectedValueOnce(
      new ApiError(400, "CURRENT_PASSWORD_INVALID", "当前密码不正确"),
    );
    await confirm()!.trigger("click");
    await flushPromises();
    expect(wrapper.find("#settings-privacy [role='alert']").text()).toBe(
      "当前密码不正确",
    );
    expect(router.currentRoute.value.path).toBe("/settings");

    const pendingView = makeView({
      deletion: {
        requested_at: "2026-12-26T04:00:00+00:00",
        scheduled_at: "2027-01-25T04:00:00+00:00",
      },
    });
    vi.mocked(api.requestAccountDeletion).mockResolvedValueOnce(pendingView);
    await confirm()!.trigger("click");
    await flushPromises();
    expect(api.requestAccountDeletion).toHaveBeenCalledWith("wrong password");
    expect(router.currentRoute.value.path).toBe("/login");
    expect(auth.notice).toBe("注销申请已提交，30 天内重新登录可撤销");
    expect(auth.user).toBeNull();
    wrapper.unmount();
  });

  it("shows pending deletion date and allows cancelling it", async () => {
    const pendingView = makeView({
      deletion: {
        requested_at: "2026-12-26T04:00:00+00:00",
        scheduled_at: "2027-01-25T04:00:00+00:00",
      },
    });
    const { wrapper, store } = await mountSettings({ initialView: pendingView });
    expect(wrapper.find("#settings-privacy").text()).toContain("2027-01-25");
    expect(
      wrapper.findAll("button").some((button) => button.text() === "申请注销账号"),
    ).toBe(false);

    vi.mocked(api.cancelAccountDeletion).mockRejectedValueOnce(
      new ApiError(500, "INTERNAL_ERROR", "撤销失败，请重试"),
    );
    const undoButton = () =>
      wrapper
        .findAll("button")
        .find((button) => button.text().includes("撤销注销申请"));
    await undoButton()!.trigger("click");
    await flushPromises();
    expect(wrapper.find("#settings-privacy [role='alert']").text()).toBe(
      "撤销失败，请重试",
    );

    vi.mocked(api.cancelAccountDeletion).mockResolvedValueOnce(makeView());
    await undoButton()!.trigger("click");
    await flushPromises();
    expect(store.deletion).toBeNull();
    expect(wrapper.find("#settings-privacy [role='status']").text()).toBe(
      "已撤销注销申请",
    );
    expect(
      wrapper.findAll("button").some((button) => button.text() === "申请注销账号"),
    ).toBe(true);
    wrapper.unmount();
  });

  it("shows the admin deletion restriction without deletion controls", async () => {
    const adminView = makeView({
      account: { login: "admin@example.com", role: "admin" },
    });
    const { wrapper } = await mountSettings({ role: "admin", initialView: adminView });
    expect(wrapper.find("#settings-privacy").text()).toContain(
      "管理员账号不支持自助注销",
    );
    expect(
      wrapper.findAll("button").some((button) => button.text() === "申请注销账号"),
    ).toBe(false);
    expect(wrapper.find("#settings-deletion-password").exists()).toBe(false);
    wrapper.unmount();
  });
});
