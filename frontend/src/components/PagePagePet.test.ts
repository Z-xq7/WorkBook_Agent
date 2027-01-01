import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getTodayPlan, type TodayPlan } from "@/api/todayPlan";
import { usePetStore } from "@/stores/pagePet";
import { useTodayPlanStore } from "@/stores/todayPlan";
import { beijingDateKey } from "@/utils/beijingTime";
import {
  DEFAULT_PET_SETTINGS,
  PET_BALL_VISIBLE_MS,
  PET_CADENCE,
  PET_DIZZY_SPEECHES,
  PET_EVENT_VISIBLE_MS,
  PET_INITIAL_SPEECH_DELAY_MS,
  PET_POMODORO_BREAK_MS,
  PET_REACTION_VISIBLE_MS,
  PET_SHY_SPEECHES,
  PET_SPEECH_VISIBLE_MS,
  PET_STICKER_BUBBLE_MS,
  petStorageKey,
  readPetStorage,
  writePetSettings,
  writePetStorage,
} from "@/utils/pagePagePet";
import PagePagePet from "./PagePagePet.vue";

vi.mock("@/api/todayPlan", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/todayPlan")>();
  return { ...original, getTodayPlan: vi.fn() };
});

function makePlan(overrides: Partial<TodayPlan> = {}): TodayPlan {
  return {
    date: "2027-01-01",
    primary: {
      action: "generate",
      label: "开始自主练习",
      reason: "按学情生成一组新练习",
      path: "/generate",
      exercise_id: null,
      kp_code: null,
      kp_name: null,
    },
    today_answered: 0,
    daily_goal: 15,
    goal_reached: false,
    streak_days: 0,
    due_review_count: 0,
    ongoing: null,
    weak_point: null,
    status: "not_started",
    onboarding: { completed: true, steps: [] },
    ...overrides,
  };
}

const wrappers: VueWrapper[] = [];
const mountedRoots: HTMLElement[] = [];

function setViewport(width = 1366, height = 900): void {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: width });
  Object.defineProperty(window, "innerHeight", { configurable: true, writable: true, value: height });
}

function stubMatchMedia(matches: boolean): void {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

function mountPet(
  random: () => number = () => 0,
  path?: string,
  options: { navigate?: (to: string) => void; attachTo?: HTMLElement; userId?: string } = {},
): VueWrapper {
  const pinia = createPinia();
  setActivePinia(pinia);
  usePetStore().bindUser(options.userId ?? "local");
  const wrapper = mount(PagePagePet, {
    props: { random, path, navigate: options.navigate },
    global: { plugins: [pinia] },
    ...(options.attachTo ? { attachTo: options.attachTo } : {}),
  });
  wrappers.push(wrapper);
  return wrapper;
}

function stubRect(
  element: HTMLElement,
  rect: { left: number; top: number; right: number; bottom: number },
): void {
  const { left, top, right, bottom } = rect;
  element.getBoundingClientRect = () =>
    ({
      x: left,
      y: top,
      left,
      top,
      right,
      bottom,
      width: right - left,
      height: bottom - top,
      toJSON: () => ({}),
    }) as DOMRect;
}

function appendAnchor(
  className: string,
  rect: { left: number; top: number; right: number; bottom: number },
): HTMLElement {
  const element = document.createElement("div");
  element.className = className.replace(/^\./, "");
  stubRect(element, rect);
  document.body.appendChild(element);
  mountedRoots.push(element);
  return element;
}

/** 构造侧栏吸附所需的 .app-sidebar / .sidebar-nav a / .account.sidebar-user 几何。 */
function stubSidebar(accountTop = 834): void {
  const sidebar = document.createElement("aside");
  sidebar.className = "app-sidebar";
  stubRect(sidebar, { left: 0, top: 0, right: 232, bottom: 900 });
  const nav = document.createElement("nav");
  nav.className = "sidebar-nav";
  const link = document.createElement("a");
  stubRect(link, { left: 15, top: 530, right: 217, bottom: 567 });
  nav.appendChild(link);
  const account = document.createElement("div");
  account.className = "account sidebar-user";
  stubRect(account, { left: 15, top: accountTop, right: 217, bottom: accountTop + 59 });
  sidebar.appendChild(nav);
  sidebar.appendChild(account);
  document.body.appendChild(sidebar);
  mountedRoots.push(sidebar);
}

function dispatchPointer(
  target: EventTarget,
  type: string,
  init: { clientX?: number; clientY?: number; button?: number; pointerId?: number },
): void {
  const event = new Event(type, { bubbles: true, cancelable: true });
  Object.assign(event, { button: 0, pointerId: 1, ...init });
  target.dispatchEvent(event);
}

function setDocumentHidden(hidden: boolean): void {
  Object.defineProperty(document, "hidden", { configurable: true, value: hidden });
  document.dispatchEvent(new Event("visibilitychange"));
}

async function openMenu(wrapper: VueWrapper): Promise<void> {
  await wrapper.get(".page-page-pet__more").trigger("click");
  await wrapper.vm.$nextTick();
}

function findButton(wrapper: VueWrapper, text: string, selector = "button") {
  const button = wrapper.findAll(selector).find((item) => item.text().includes(text));
  expect(button, `按钮：${text}`).toBeTruthy();
  return button!;
}

async function openMoreAndClick(wrapper: VueWrapper, text: string): Promise<void> {
  await openMenu(wrapper);
  await findButton(wrapper, "更多").trigger("click");
  await wrapper.vm.$nextTick();
  await findButton(wrapper, text, ".page-page-pet__menu button").trigger("click");
}

function cleanupPetDom(): void {
  while (wrappers.length > 0) wrappers.pop()?.unmount();
  while (mountedRoots.length > 0) mountedRoots.pop()?.remove();
  document
    .querySelectorAll(".assistant-sidebar, .exercise-side, .exercise-controls--sticky, .result-action-bar, .app-sidebar, .app-main")
    .forEach((node) => node.remove());
}

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.clear();
  setViewport();
  Reflect.deleteProperty(window, "matchMedia");
  Object.defineProperty(document, "hidden", { configurable: true, value: false });
  vi.mocked(getTodayPlan).mockResolvedValue(makePlan());
});

afterEach(() => {
  cleanupPetDom();
  vi.useRealTimers();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
  Reflect.deleteProperty(window, "matchMedia");
  Object.defineProperty(document, "hidden", { configurable: true, value: false });
});

describe("PagePagePet 基础展示与位置", () => {
  it("首次延迟后在气泡里按时段问候，展示高帧率精灵表并推进帧", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z")); // 北京时间 00:30
    const wrapper = mountPet(() => 0.3);
    await wrapper.vm.$nextTick();

    expect(wrapper.find(".page-page-pet").exists()).toBe(true);
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();

    expect(wrapper.get(".page-page-pet__text").text()).toBe("夜猫子，这么晚还不睡是有什么心事吗？");
    expect(wrapper.get(".page-page-pet__kind").text()).toBe("时段关怀");
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("encourage");
    expect(wrapper.get(".page-page-pet").attributes("data-bubble-source")).toBe("auto");
    expect(wrapper.text()).not.toContain("换一句");

    const sprite = wrapper.get(".page-page-pet__sprite");
    expect(sprite.attributes("style")).toContain("/assistant/pet/encourage.webp");
    expect(sprite.attributes("style")).toContain("3000% 100%");
    expect(sprite.attributes("data-frame")).toBe("0");

    vi.advanceTimersByTime(200);
    await wrapper.vm.$nextTick();
    const advanced = Number(sprite.attributes("data-frame"));
    expect(advanced).toBeGreaterThan(0);
    expect(advanced).toBeLessThan(30);
  });

  it("普通页面在侧栏有空白时吸附到导航与账号卡之间，不遮挡正文", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    stubSidebar(834);
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    const root = wrapper.get(".page-page-pet");
    expect(root.classes()).toContain("page-page-pet--docked");
    expect(root.attributes("style")).toContain("left: 40px");
    expect(root.attributes("style")).toContain("top: 636px");
    expect(root.attributes("style")).toContain("--pet-bubble-width: 212px");
  });

  it("侧栏空间不足或没有侧栏时回退右下角，且侧栏过矮不会遮挡账号卡", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").classes()).not.toContain("page-page-pet--docked");
    expect(wrapper.get(".page-page-pet").attributes("style")).toContain("left: 1184px");
    expect(wrapper.get(".page-page-pet").attributes("style")).toContain("top: 684px");
    wrapper.unmount();
    wrappers.pop();

    stubSidebar(702);
    const narrow = mountPet(() => 0);
    await narrow.vm.$nextTick();
    expect(narrow.get(".page-page-pet").classes()).not.toContain("page-page-pet--docked");
    expect(narrow.get(".page-page-pet").attributes("style")).toContain("left: 1184px");
    expect(narrow.get(".page-page-pet").attributes("style")).toContain("top: 684px");
  });

  it("错题复习页侧栏放不下时回退正文左下角，不压住卡片右下角的提交按钮", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    setViewport(1280, 720);
    const main = document.createElement("div");
    main.className = "app-main";
    stubRect(main, { left: 224, top: 0, right: 1280, bottom: 720 });
    document.body.appendChild(main);
    const wrapper = mountPet(() => 0, "/wrong");
    await wrapper.vm.$nextTick();
    const root = wrapper.get(".page-page-pet");
    expect(root.classes()).not.toContain("page-page-pet--docked");
    expect(root.attributes("style")).toContain("left: 248px");
    expect(root.attributes("style")).toContain("top: 504px");
    wrapper.unmount();
    wrappers.pop();
  });

  it("显示范围设为仅首页时只在首页渲染", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    usePetStore();
    const pinia = createPinia();
    setActivePinia(pinia);
    usePetStore().bindUser("local");
    usePetStore().updateSettings({ scope: "home" });
    const wrapper = mountPet(() => 0, "/mastery");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(false);
    expect(wrapper.find(".page-page-pet__restore").exists()).toBe(false);

    await wrapper.setProps({ path: "/" });
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(true);
  });
});

describe("PagePagePet 入口、气泡与菜单", () => {
  it("“⋯”按钮打开三项高频操作与“更多”，右键打开同一面板", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0, "/", { attachTo: document.body });
    await wrapper.vm.$nextTick();
    // 未打开时“更多”里的低频项不在 DOM 中
    expect(wrapper.find(".page-page-pet__menu").exists()).toBe(false);

    await openMenu(wrapper);
    const buttons = wrapper.findAll(".page-page-pet__menu button").map((b) => b.text());
    expect(buttons).toEqual(["今日任务", "开始专注", "问页页", "更多 ▾"]);
    expect(wrapper.get(".page-page-pet__menu").attributes("role")).toBe("group");

    await findButton(wrapper, "更多").trigger("click");
    await wrapper.vm.$nextTick();
    const moreButtons = wrapper.findAll(".page-page-pet__menu-more button").map((b) => b.text());
    expect(moreButtons).toEqual([
      "书签收集册（0/9）",
      "暂停搭话",
      "季节挂件：开",
      "回到默认位置",
      "关闭桌宠",
    ]);

    // Esc 关闭并把焦点还给“⋯”按钮
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__menu").exists()).toBe(false);
    expect(document.activeElement).toBe(wrapper.get(".page-page-pet__more").element);

    // 右键打开同一面板
    await wrapper.get(".page-page-pet__mover").trigger("contextmenu");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__menu").exists()).toBe(true);
  });

  it("气泡上的 × 只关闭当前提示，不再关闭整个桌宠", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    const close = wrapper.get(".page-page-pet__close");
    expect(close.attributes("aria-label")).toBe("关闭这条提示");
    await close.trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
    expect(wrapper.find(".page-page-pet").exists()).toBe(true);
    expect(wrapper.find(".page-page-pet__restore").exists()).toBe(false);
  });

  it("从“更多”关闭桌宠后显示唤回胶囊，唤回后焦点回到桌宠", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0, "/", { attachTo: document.body });
    await wrapper.vm.$nextTick();
    await openMoreAndClick(wrapper, "关闭桌宠");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(false);
    const restore = wrapper.get(".page-page-pet__restore");
    expect(restore.attributes("aria-label")).toBe("唤回页页桌宠");
    expect(document.activeElement).toBe(restore.element);
    expect(readPetStorage("local", "settings")).toContain('"enabled":false');

    await restore.trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(true);
    expect(document.activeElement).toBe(wrapper.get(".page-page-pet__mover").element);
  });

  it("学习伙伴总开关关闭时不渲染桌宠但保留唤回胶囊，且不预加载素材", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    writePetSettings("local", { ...DEFAULT_PET_SETTINGS, enabled: false });
    const created: string[] = [];
    class TrackedImage {
      onerror: (() => void) | null = null;
      onload: (() => void) | null = null;
      set src(value: string) {
        created.push(value);
      }
    }
    vi.stubGlobal("Image", TrackedImage);
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(false);
    expect(wrapper.find(".page-page-pet__restore").exists()).toBe(true);
    vi.advanceTimersByTime(5_000);
    await wrapper.vm.$nextTick();
    expect(created).toHaveLength(0);

    await wrapper.get(".page-page-pet__restore").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(true);
    expect(created.length).toBeGreaterThan(0);
  });
});

describe("PagePagePet 主动程度与安静策略", () => {
  it("标准档：问候 5 秒后收起，自动搭话约 30–40 秒一次", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
    vi.advanceTimersByTime(PET_SPEECH_VISIBLE_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    // 25 秒时还没有下一条自动搭话
    vi.advanceTimersByTime(25_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
    // 到 30 秒（最小间隔）后出现下一条
    vi.advanceTimersByTime(5_100);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
  });

  it("安静档不主动搭话也不随机弹文字，环境动作间隔更长", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    writePetSettings("local", { ...DEFAULT_PET_SETTINGS, temperament: "quiet" });
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(60_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
    expect(PET_CADENCE.quiet.speechGapMinMs).toBeNull();
    expect(PET_CADENCE.quiet.ambientMinMs).toBeGreaterThanOrEqual(20_000);
  });

  it("连续两次自动气泡被忽略后进入安静休息，不生气催促", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
    vi.advanceTimersByTime(PET_SPEECH_VISIBLE_MS);
    await wrapper.vm.$nextTick();
    // 第一条被忽略（连续 1 次，还未休息）
    vi.advanceTimersByTime(30_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
    vi.advanceTimersByTime(PET_SPEECH_VISIBLE_MS);
    await wrapper.vm.$nextTick();
    // 第二条也被忽略 → 进入休息并播放睡觉动作，而不是生气
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("sleep");
    vi.advanceTimersByTime(20_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
    expect(wrapper.get(".page-page-pet").attributes("data-action")).not.toBe("angry");
  });

  it("练习作答页不随机弹文字，只保留低频率动作", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    appendAnchor(".exercise-side", { left: 1034, top: 222, right: 1334, bottom: 453 });
    appendAnchor(".exercise-controls--sticky", { left: 264, top: 652, right: 1334, bottom: 714 });
    const wrapper = mountPet(() => 0, "/exercises/demo");
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(60_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
    expect(wrapper.get(".page-page-pet").attributes("style")).toContain("left: 1176px");
  });

  it("页面滚动时自动收起当前气泡", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await wrapper.get(".page-page-pet__mover").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
    window.dispatchEvent(new Event("scroll"));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
  });

  it("开启减少动态效果时停留在静态首帧，且不自动再弹气泡", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    stubMatchMedia(true);
    const wrapper = mountPet(() => 0);
    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    const sprite = wrapper.get(".page-page-pet__sprite");
    expect(sprite.attributes("data-frame")).toBe("0");
    vi.advanceTimersByTime(3_000);
    await wrapper.vm.$nextTick();
    expect(sprite.attributes("data-frame")).toBe("0");
  });
});

describe("PagePagePet 学习事件与书签", () => {
  it("单题答对只播放短动作，连对三题才弹完整气泡；答错安慰并带问页页按钮", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();
    pet.setAskContext({ label: "让页页提示这道题", prompt: "请提示我当前这道题" });

    pet.notifyAnswer(true);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("nod");
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    pet.notifyAnswer(true);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    pet.notifyAnswer(true);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("combo");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("连对 3 题");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("连对三题");
    expect(wrapper.get(".page-page-pet__kind").text()).toBe("学习反馈");

    pet.notifyAnswer(false);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("comfort");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("错一题没关系");
    expect(wrapper.get(".page-page-pet__cta").text()).toContain("让页页提示这道题");

    const stored = JSON.parse(readPetStorage("local", "stickers") ?? "{}");
    expect(Object.keys(stored)).toEqual(["combo-3"]);
  });

  it("先用提示再独立答对会解锁“先思后解”书签", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();

    pet.notifyAnswer(true, { hinted: true });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("nod");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("先思后解");
    const stored = JSON.parse(readPetStorage("local", "stickers") ?? "{}");
    expect(stored["hint-solve"]).toBeTruthy();

    await wrapper.get(".page-page-pet__close").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
    pet.notifyAnswer(true, { hinted: true });
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
  });

  it("交卷联动：全对庆祝、掌握度升级送礼、低分安慰，并刷新今日计划", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();
    const callsBefore = vi.mocked(getTodayPlan).mock.calls.length;

    pet.notifyExerciseSubmitted({ correct_count: 5, total: 5, mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("celebrate");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("全对！5 题");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("全对通关");
    await flushPromises();
    expect(vi.mocked(getTodayPlan).mock.calls.length).toBeGreaterThan(callsBefore);

    pet.notifyExerciseSubmitted({
      correct_count: 2,
      total: 4,
      mastery_changes: [
        { knowledge_point_id: "kp-1", knowledge_point_name: "循环语句", before_value: 0.52, after_value: 0.64 },
      ],
    });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("gift");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("「循环语句」掌握度从 52% 升到 64%");

    pet.notifyExerciseSubmitted({ correct_count: 1, total: 5, mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("comfort");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("1 / 5");

    const stored = JSON.parse(readPetStorage("local", "stickers") ?? "{}");
    expect(stored["all-correct"]).toBeTruthy();
    expect(stored["mastery-up"]).toBeTruthy();
  });

  it("交卷时若本周用过提示并答对，会同时解锁“先思后解”书签", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();
    pet.notifyExerciseSubmitted(
      { correct_count: 3, total: 4, mastery_changes: [] },
      { hintedSolved: true },
    );
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("先思后解");
    expect(JSON.parse(readPetStorage("local", "stickers") ?? "{}")["hint-solve"]).toBeTruthy();
  });

  it("错题复习反馈：出师庆祝、领取复习打卡书签，并记录真实学习日", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();

    pet.notifyReviewResult({ is_correct: true, wrong_status: "mastered", mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("celebrate");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("出师啦");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("复习打卡");
    expect(JSON.parse(readPetStorage("local", "stickers") ?? "{}")["review-done"]).toBeTruthy();
    expect(JSON.parse(readPetStorage("local", "studyDays") ?? "null")).toMatchObject({
      dateKey: "2027-01-01",
      streak: 1,
    });
  });

  it("连续三天完成真实学习任务会解锁“三日坚持”书签", async () => {
    vi.setSystemTime(new Date("2027-01-03T02:00:00Z"));
    writePetStorage("local", "studyDays", JSON.stringify({ dateKey: "2027-01-02", streak: 2 }));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();
    pet.notifyReviewResult({ is_correct: false, wrong_status: "active", mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(JSON.parse(readPetStorage("local", "stickers") ?? "{}")["study-streak-3"]).toBeTruthy();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("三日坚持");
  });

  it("完成今日练习目标会解锁“今日达标”书签并追加到当前反馈气泡", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    vi.mocked(getTodayPlan).mockResolvedValue(
      makePlan({ today_answered: 15, daily_goal: 15, goal_reached: true, status: "completed" }),
    );
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();
    await useTodayPlanStore().load(true);
    await wrapper.vm.$nextTick();
    // 初次加载已达标：静默发放书签并提示
    expect(JSON.parse(readPetStorage("local", "stickers") ?? "{}")["daily-goal"]).toBeTruthy();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("今日达标");
    expect(readPetStorage("local", "studyDays")).not.toBeNull();
    void pet;
  });

  it("考试进行中保持安静并显示专注动作，交卷反馈仍可播报", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();
    pet.setExamQuiet(true);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("focus");
    vi.advanceTimersByTime(40_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    pet.setExamQuiet(false);
    pet.notifyExerciseSubmitted({ correct_count: 4, total: 5, mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("答对 4 / 5 题");
  });

  it("末帧不是 idle 的动作用淡出回到待机", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();
    pet.notifyAnswer(true);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("nod");
    vi.advanceTimersByTime(840);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").classes()).toContain("page-page-pet--fading");
    vi.advanceTimersByTime(130);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("idle");
    expect(wrapper.get(".page-page-pet").classes()).not.toContain("page-page-pet--fading");
  });
});

describe("PagePagePet 今日挂牌与到期提醒", () => {
  it("挂牌只保留一条核心信息：有待复习显示待复习，否则显示今日进度", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    vi.mocked(getTodayPlan).mockResolvedValue(
      makePlan({ today_answered: 5, daily_goal: 15, due_review_count: 13 }),
    );
    const navigate = vi.fn();
    const wrapper = mountPet(() => 0, "/", { navigate });
    await wrapper.vm.$nextTick();
    await useTodayPlanStore().load(true);
    await wrapper.vm.$nextTick();

    const sign = wrapper.get(".page-page-pet__sign");
    expect(sign.text()).toBe("待复习 13");
    expect(sign.attributes("aria-label")).toContain("今日已答 5 题，目标 15 题");
    expect(sign.attributes("aria-label")).toContain("待复习 13 道");
    await sign.trigger("click");
    expect(navigate).toHaveBeenCalledWith("/");

    // 有待复习时点挂牌进入首页任务卡，不再只跳错题页
    vi.mocked(getTodayPlan).mockResolvedValue(
      makePlan({ today_answered: 5, daily_goal: 15, due_review_count: 0 }),
    );
    await useTodayPlanStore().load(true);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__sign").text()).toBe("今日 5/15");
  });

  it("今日数据不可用时隐藏挂牌，不显示虚构数字", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__sign").exists()).toBe(false);
  });

  it("气泡显示期间隐藏挂牌，气泡关闭后恢复", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    vi.mocked(getTodayPlan).mockResolvedValue(makePlan({ today_answered: 2 }));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await useTodayPlanStore().load(true);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__sign").exists()).toBe(true);
    await wrapper.get(".page-page-pet__mover").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
    expect(wrapper.find(".page-page-pet__sign").exists()).toBe(false);
    await wrapper.get(".page-page-pet__close").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__sign").exists()).toBe(true);
  });

  it("到期复习提醒等气泡空闲后出现，带真实数量与去复习按钮，同日只提醒一次", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    vi.mocked(getTodayPlan).mockResolvedValue(makePlan({ today_answered: 3, due_review_count: 2 }));
    const navigate = vi.fn();
    const wrapper = mountPet(() => 0, "/", { navigate });
    await wrapper.vm.$nextTick();
    await useTodayPlanStore().load(true);
    // 初始问候占着气泡，提醒会等待
    vi.advanceTimersByTime(10_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("point");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("2 道错题");
    expect(readPetStorage("local", "reviewReminderDate")).toBe(beijingDateKey(new Date()));
    await wrapper.get(".page-page-pet__cta").trigger("click");
    expect(navigate).toHaveBeenCalledWith("/wrong?tab=today");
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
  });
});

describe("PagePagePet 问页页联动", () => {
  it("操作面板按页面上下文显示标签，点击后把提示词交给助手并跳转", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const navigate = vi.fn();
    const wrapper = mountPet(() => 0, "/", { navigate });
    const pet = usePetStore();
    await wrapper.vm.$nextTick();

    await openMenu(wrapper);
    expect(wrapper.findAll(".page-page-pet__menu button")[2]!.text()).toBe("问页页");
    await wrapper.get(".page-page-pet__more").trigger("click");
    await wrapper.vm.$nextTick();

    pet.setAskContext({ label: "让页页提示这道题", prompt: "请提示我当前这道题" });
    await openMenu(wrapper);
    expect(wrapper.findAll(".page-page-pet__menu button")[2]!.text()).toBe("让页页提示这道题");
    await wrapper.findAll(".page-page-pet__menu button")[2]!.trigger("click");
    expect(pet.pendingAssistantAsk).toBe("请提示我当前这道题");
    expect(navigate).toHaveBeenCalledWith("/assistant");
  });

  it("答错气泡的按钮可直接带上上下文去问页页", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const navigate = vi.fn();
    const wrapper = mountPet(() => 0, "/", { navigate });
    const pet = usePetStore();
    await wrapper.vm.$nextTick();
    pet.setAskContext({ label: "分析这道题为什么错", prompt: "请分析这道错题" });
    pet.notifyAnswer(false);
    await wrapper.vm.$nextTick();
    await wrapper.get(".page-page-pet__cta").trigger("click");
    expect(pet.consumeAssistantAsk()).toBe("请分析这道错题");
    expect(navigate).toHaveBeenCalledWith("/assistant");
  });
});

describe("PagePagePet 番茄钟", () => {
  it("开始专注提供 15/25/45 预设，专注时阅读待机并显示 11px 胶囊计时", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    vi.mocked(getTodayPlan).mockResolvedValue(makePlan({ today_answered: 2 }));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await useTodayPlanStore().load(true);

    await openMenu(wrapper);
    await findButton(wrapper, "开始专注", ".page-page-pet__menu button").trigger("click");
    await wrapper.vm.$nextTick();
    const presets = wrapper.findAll(".page-page-pet__timer-preset").map((b) => b.text());
    expect(presets).toEqual(["15 分钟", "25 分钟", "45 分钟"]);

    await wrapper.findAll(".page-page-pet__timer-preset")[1]!.trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("read");
    expect(wrapper.get(".page-page-pet__timer").text()).toBe("专注 25:00");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("开始 25 分钟专注");
    expect(JSON.parse(readPetStorage("local", "pomodoro") ?? "null")).toMatchObject({
      phase: "focus",
      focusMinutes: 25,
      paused: false,
    });
  });

  it("点击计时胶囊可暂停、继续与结束；暂停时不发书签", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await openMenu(wrapper);
    await findButton(wrapper, "开始专注", ".page-page-pet__menu button").trigger("click");
    await wrapper.vm.$nextTick();
    await wrapper.findAll(".page-page-pet__timer-preset")[0]!.trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__timer").text()).toBe("专注 15:00");

    vi.advanceTimersByTime(60_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__timer").text()).toBe("专注 14:00");

    await wrapper.get(".page-page-pet__timer").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__timer-panel").exists()).toBe(true);
    await findButton(wrapper, "暂停", ".page-page-pet__timer-panel button").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__timer").text()).toBe("专注 14:00");
    expect(wrapper.get(".page-page-pet__timer").classes()).toContain("page-page-pet__timer--paused");
    expect(wrapper.get(".page-page-pet").attributes("data-action")).not.toBe("read");

    // 暂停后时间不再流逝
    vi.advanceTimersByTime(30_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__timer").text()).toBe("专注 14:00");

    await findButton(wrapper, "继续", ".page-page-pet__timer-panel button").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__timer").text()).toBe("专注 14:00");
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("read");
    // 暂停/继续期间面板保持打开，可直接结束专注
    await findButton(wrapper, "结束专注", ".page-page-pet__timer-panel button").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__timer").exists()).toBe(false);
    expect(readPetStorage("local", "pomodoro")).toBeNull();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("专注先到这儿");
    expect(JSON.parse(readPetStorage("local", "stickers") ?? "{}")["focus-25"]).toBeUndefined();
  });

  it("专注完成展示真实完成的题量，25 分钟后自动进入休息并解锁书签", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    vi.mocked(getTodayPlan).mockResolvedValueOnce(makePlan({ today_answered: 2 }));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await useTodayPlanStore().load(true);

    await openMenu(wrapper);
    await findButton(wrapper, "开始专注", ".page-page-pet__menu button").trigger("click");
    await wrapper.vm.$nextTick();
    await wrapper.findAll(".page-page-pet__timer-preset")[1]!.trigger("click");
    await wrapper.vm.$nextTick();

    // 专注期间完成后端今日已答从 2 变成 6 → 这 25 分钟完成 4 题
    vi.mocked(getTodayPlan).mockResolvedValue(
      makePlan({ today_answered: 6, daily_goal: 15 }),
    );
    vi.advanceTimersByTime(25 * 60_000);
    await flushPromises();
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__timer").text()).toMatch(/^休息 0[45]:\d{2}$/);
    expect(wrapper.get(".page-page-pet__text").text()).toContain("25 分钟专注完成");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("这 25 分钟完成了 4 道题");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("专注时光");
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("stretch");
    expect(JSON.parse(readPetStorage("local", "stickers") ?? "{}")["focus-25"]).toBeTruthy();

    vi.advanceTimersByTime(PET_POMODORO_BREAK_MS);
    await flushPromises();
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("休息结束");
    expect(wrapper.find(".page-page-pet__timer").exists()).toBe(false);
    expect(readPetStorage("local", "pomodoro")).toBeNull();
  });

  it("关闭角色形象时计时继续，唤回胶囊显示剩余时间，完成后唤回可看到结果", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await openMenu(wrapper);
    await findButton(wrapper, "开始专注", ".page-page-pet__menu button").trigger("click");
    await wrapper.vm.$nextTick();
    await wrapper.findAll(".page-page-pet__timer-preset")[0]!.trigger("click");
    await wrapper.vm.$nextTick();

    await openMoreAndClick(wrapper, "关闭桌宠");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(false);
    const restore = wrapper.get(".page-page-pet__restore");
    expect(restore.text()).toContain("专注 15:00");

    vi.advanceTimersByTime(60_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__restore").text()).toContain("专注 14:00");

    // 关闭形象期间计时完成：胶囊变为休息倒计时，不丢失
    vi.advanceTimersByTime(14 * 60_000);
    await flushPromises();
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__restore-timer").text()).toMatch(/^休息 0[45]:\d{2}$/);
    expect(JSON.parse(readPetStorage("local", "stickers") ?? "{}")["focus-25"]).toBeTruthy();

    await wrapper.get(".page-page-pet__restore").trigger("click");
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(400);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__text").text()).toContain("15 分钟专注完成");
    expect(wrapper.get(".page-page-pet__timer").text()).toMatch(/^休息 0[45]:\d{2}$/);
  });

  it("重新打开页面时恢复未到期的专注计时，过期数据直接清理", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    writePetStorage(
      "local",
      "pomodoro",
      JSON.stringify({
        phase: "focus",
        focusMinutes: 25,
        paused: false,
        endsAt: Date.now() + 10 * 60_000,
        remainingMs: 0,
        startAnswered: null,
      }),
    );
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__timer").text()).toBe("专注 10:00");
    wrapper.unmount();
    wrappers.pop();

    writePetStorage(
      "local",
      "pomodoro",
      JSON.stringify({
        phase: "focus",
        focusMinutes: 25,
        paused: false,
        endsAt: Date.now() - 1_000,
        remainingMs: 0,
        startAnswered: null,
      }),
    );
    const expired = mountPet(() => 0);
    await expired.vm.$nextTick();
    expect(expired.find(".page-page-pet__timer").exists()).toBe(false);
    expect(readPetStorage("local", "pomodoro")).toBeNull();
  });

  it("支持申请完成通知并在页面后台且已授权时发送通知", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const notifications: Array<{ title: string; body?: string }> = [];
    class NotificationStub {
      static permission: NotificationPermission = "default";
      static requestPermission = vi.fn(async () => {
        NotificationStub.permission = "granted";
        return "granted" as NotificationPermission;
      });
      constructor(title: string, options?: { body?: string }) {
        notifications.push({ title, body: options?.body });
      }
    }
    vi.stubGlobal("Notification", NotificationStub);

    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await openMenu(wrapper);
    await findButton(wrapper, "开始专注", ".page-page-pet__menu button").trigger("click");
    await wrapper.vm.$nextTick();
    await findButton(wrapper, "完成后通知我", ".page-page-pet__timer-panel button").trigger("click");
    await flushPromises();
    await wrapper.vm.$nextTick();
    expect(NotificationStub.requestPermission).toHaveBeenCalledTimes(1);
    expect(wrapper.find(".page-page-pet__timer-notify-state").text()).toContain("后台");

    await wrapper.findAll(".page-page-pet__timer-preset")[0]!.trigger("click");
    await wrapper.vm.$nextTick();
    setDocumentHidden(true);
    vi.advanceTimersByTime(15 * 60_000);
    await flushPromises();
    expect(notifications.some((item) => item.title.includes("专注完成"))).toBe(true);
  });
});

describe("PagePagePet 书签收集册与佩戴", () => {
  it("书签册展示九枚不同造型书签、本机说明与佩戴按钮", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    writePetStorage("local", "stickers", JSON.stringify({ "combo-3": "2027-01-01T01:00:00.000Z" }));
    const wrapper = mountPet(() => 0, "/", { attachTo: document.body });
    await wrapper.vm.$nextTick();
    await openMoreAndClick(wrapper, "书签收集册（1/9）");
    await wrapper.vm.$nextTick();

    const dialog = wrapper.get(".page-page-pet__book");
    expect(dialog.attributes("role")).toBe("dialog");
    expect(dialog.attributes("aria-modal")).toBe("true");
    expect(dialog.text()).toContain("收藏保存在本机，只对当前账号生效");
    expect(dialog.text()).not.toContain("不设积分和抽奖");
    expect(wrapper.findAll(".pet-sticker")).toHaveLength(9);
    expect(wrapper.findAll(".pet-bookmark")).toHaveLength(9);
    expect(wrapper.findAll(".pet-sticker--locked")).toHaveLength(8);
    expect(wrapper.findAll(".pet-sticker__wear-btn")).toHaveLength(1);
    expect(document.activeElement).toBe(wrapper.get(".page-page-pet__book-close").element);
  });

  it("佩戴书签后显示在页页尾巴上，并写入本机记录；再次点击取消", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    writePetStorage("local", "stickers", JSON.stringify({ "combo-3": "2027-01-01T01:00:00.000Z" }));
    const wrapper = mountPet(() => 0, "/", { attachTo: document.body });
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__wear").exists()).toBe(false);
    await openMoreAndClick(wrapper, "书签收集册（1/9）");
    await wrapper.vm.$nextTick();

    const wear = wrapper.get(".pet-sticker__wear-btn");
    expect(wear.text()).toBe("佩戴");
    expect(wear.attributes("aria-pressed")).toBe("false");
    await wear.trigger("click");
    await wrapper.vm.$nextTick();
    expect(readPetStorage("local", "bookmarkWear")).toBe("combo-3");
    expect(wrapper.get(".pet-sticker__wear-btn").text()).toBe("取消佩戴");
    expect(wrapper.get(".pet-sticker__wear-btn").attributes("aria-pressed")).toBe("true");

    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await wrapper.vm.$nextTick();
    const wearCharm = wrapper.get(".page-page-pet__wear");
    expect(wearCharm.attributes("data-worn-id")).toBe("combo-3");
    expect(wearCharm.classes()).toContain("pet-bookmark");

    await openMoreAndClick(wrapper, "书签收集册（1/9）");
    await wrapper.vm.$nextTick();
    await wrapper.get(".pet-sticker__wear-btn").trigger("click");
    await wrapper.vm.$nextTick();
    expect(readPetStorage("local", "bookmarkWear")).toBeNull();
    expect(wrapper.find(".page-page-pet__wear").exists()).toBe(false);
  });

  it("弹层内焦点循环不落到背景，并可阻止背景聚焦；打开期间暂停帧动画", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    writePetStorage("local", "stickers", JSON.stringify({ "combo-3": "2027-01-01T01:00:00.000Z" }));
    const wrapper = mountPet(() => 0, "/", { attachTo: document.body });
    await wrapper.vm.$nextTick();
    await openMoreAndClick(wrapper, "书签收集册（1/9）");
    await wrapper.vm.$nextTick();

    // 背景元素尝试聚焦会被拉回弹层
    const mover = wrapper.get(".page-page-pet__mover").element as HTMLElement;
    mover.focus();
    expect(document.activeElement).not.toBe(mover);
    expect(wrapper.get(".page-page-pet__book").element.contains(document.activeElement)).toBe(true);

    // Tab 在最后一个按钮处回绕到关闭按钮
    const wear = wrapper.get(".pet-sticker__wear-btn").element as HTMLElement;
    wear.focus();
    const tabEvent = new KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true });
    document.dispatchEvent(tabEvent);
    expect(tabEvent.defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(wrapper.get(".page-page-pet__book-close").element);

    // Shift+Tab 在关闭按钮处回绕到最后一个按钮
    const backTab = new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true, cancelable: true });
    document.dispatchEvent(backTab);
    expect(document.activeElement).toBe(wear);

    // 打开期间帧号不前进
    const sprite = wrapper.get(".page-page-pet__sprite");
    const frameBefore = sprite.attributes("data-frame");
    vi.advanceTimersByTime(800);
    await wrapper.vm.$nextTick();
    expect(sprite.attributes("data-frame")).toBe(frameBefore);

    // 关闭后焦点回到“⋯”按钮，动画恢复
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__book").exists()).toBe(false);
    expect(document.activeElement).toBe(wrapper.get(".page-page-pet__more").element);
    // 400ms 内帧动画恢复推进（800ms 时会有自动气泡再次重置动作）
    vi.advanceTimersByTime(400);
    await wrapper.vm.$nextTick();
    expect(sprite.attributes("data-frame")).not.toBe(frameBefore);
  });

  it("季节挂件随北京日期显示并可关闭，关闭后记忆选择", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__prop--seasonal").attributes("src")).toContain(
      "/assistant/props/lantern.webp",
    );
    await openMoreAndClick(wrapper, "季节挂件：开");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__prop--seasonal").exists()).toBe(false);
    expect(readPetStorage("local", "settings")).toContain('"seasonal":false');
  });
});

describe("PagePagePet 纸团、摸头、拖动与无障碍", () => {
  it("自娱自乐抛纸团时可以接住并解锁彩蛋书签", async () => {
    vi.setSystemTime(new Date("2027-01-01T04:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(PET_CADENCE.standard.ambientMinMs);
    await wrapper.vm.$nextTick();
    const ball = wrapper.find(".page-page-pet__ball");
    expect(ball.exists()).toBe(true);
    expect(PET_BALL_VISIBLE_MS).toBeGreaterThan(0);
    await ball.trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__ball").exists()).toBe(false);
    expect(wrapper.get(".page-page-pet__text").text()).toContain("接住啦");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("接球高手");
    expect(JSON.parse(readPetStorage("local", "stickers") ?? "{}")["ball-catch"]).toBeTruthy();
    expect(PET_EVENT_VISIBLE_MS).toBeGreaterThan(0);
    expect(PET_STICKER_BUBBLE_MS).toBeGreaterThan(0);
  });

  it("连续摸头三次会害羞，大幅甩动后落地眩晕", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    const mover = wrapper.get(".page-page-pet__mover");
    await mover.trigger("click");
    await mover.trigger("click");
    await mover.trigger("click");
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("shy");
    expect(
      PET_SHY_SPEECHES.some((entry) => entry.text === wrapper.get(".page-page-pet__text").text()),
    ).toBe(true);

    dispatchPointer(mover.element, "pointerdown", { clientX: 1300, clientY: 850, button: 0, pointerId: 9 });
    dispatchPointer(window, "pointermove", { clientX: 1000, clientY: 850, pointerId: 9 });
    dispatchPointer(window, "pointermove", { clientX: 700, clientY: 850, pointerId: 9 });
    dispatchPointer(window, "pointermove", { clientX: 1000, clientY: 850, pointerId: 9 });
    dispatchPointer(window, "pointerup", { clientX: 1000, clientY: 850, pointerId: 9 });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("dizzy");
    expect(
      PET_DIZZY_SPEECHES.some((entry) => entry.text === wrapper.get(".page-page-pet__text").text()),
    ).toBe(true);
  });

  it("按住拖动限制在视口内并记住位置，后续挂载沿用自定义位置", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    const root = wrapper.get(".page-page-pet");
    expect(root.attributes("style")).toContain("left: 1184px");
    expect(root.attributes("style")).toContain("top: 684px");

    dispatchPointer(wrapper.get(".page-page-pet__mover").element, "pointerdown", {
      clientX: 1260, clientY: 779, button: 0, pointerId: 7,
    });
    dispatchPointer(window, "pointermove", { clientX: 1060, clientY: 719, pointerId: 7 });
    await wrapper.vm.$nextTick();
    expect(root.attributes("data-action")).toBe("drag");
    expect(root.attributes("style")).toContain("left: 984px");
    expect(root.attributes("style")).toContain("top: 624px");
    expect(root.classes()).not.toContain("page-page-pet--docked");

    dispatchPointer(window, "pointerup", { clientX: 1060, clientY: 719, pointerId: 7 });
    await wrapper.vm.$nextTick();
    expect(root.attributes("data-bubble-source")).toBe("drag");
    expect(readPetStorage("local", "position")).toBe(JSON.stringify({ x: 984, y: 624 }));
    wrapper.unmount();
    wrappers.pop();

    const remounted = mountPet(() => 0);
    await remounted.vm.$nextTick();
    expect(remounted.get(".page-page-pet").attributes("style")).toContain("left: 984px");
    expect(remounted.get(".page-page-pet").attributes("style")).toContain("top: 624px");
  });

  it("学习助手与作答页自动避开输入区和底部操作栏，拖动后保留用户位置", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    appendAnchor(".assistant-sidebar", { left: 232, top: 0, right: 480, bottom: 900 });
    appendAnchor(".exercise-side", { left: 1034, top: 222, right: 1334, bottom: 453 });
    appendAnchor(".exercise-controls--sticky", { left: 264, top: 652, right: 1334, bottom: 714 });

    const wrapper = mountPet(() => 0, "/assistant");
    await wrapper.vm.$nextTick();
    let root = wrapper.get(".page-page-pet");
    expect(root.attributes("style")).toContain("left: 318px");
    expect(root.attributes("style")).toContain("top: 684px");

    await wrapper.setProps({ path: "/exercises/demo" });
    await wrapper.vm.$nextTick();
    root = wrapper.get(".page-page-pet");
    expect(root.attributes("style")).toContain("left: 1176px");
    expect(root.attributes("style")).toContain("top: 454px");

    await wrapper.setProps({ path: "/" });
    await wrapper.vm.$nextTick();
    root = wrapper.get(".page-page-pet");
    expect(root.attributes("style")).toContain("left: 1184px");
    expect(root.attributes("style")).toContain("top: 684px");
  });

  it("页面隐藏时暂停计时，恢复可见后继续气泡计时", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);

    setDocumentHidden(true);
    vi.advanceTimersByTime(30_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);

    setDocumentHidden(false);
    vi.advanceTimersByTime(PET_SPEECH_VISIBLE_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
  });

  it("鼠标悬停气泡时暂停自动隐藏，移开后继续计时", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    const bubble = wrapper.get(".page-page-pet__bubble");
    await bubble.trigger("mouseenter");
    vi.advanceTimersByTime(20_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
    await bubble.trigger("mouseleave");
    vi.advanceTimersByTime(PET_SPEECH_VISIBLE_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
  });

  it("pointercancel 中断拖动后会恢复自动搭话", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(PET_SPEECH_VISIBLE_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    dispatchPointer(wrapper.get(".page-page-pet__mover").element, "pointerdown", {
      clientX: 1300, clientY: 850, button: 0, pointerId: 4,
    });
    dispatchPointer(window, "pointermove", { clientX: 1100, clientY: 760, pointerId: 4 });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("drag");
    dispatchPointer(window, "pointercancel", { clientX: 1100, clientY: 760, pointerId: 4 });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).not.toBe("drag");
    vi.advanceTimersByTime(30_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
  });

  it("精灵表加载失败时退回头像而不是空白", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    class FailingImage {
      onerror: (() => void) | null = null;
      onload: (() => void) | null = null;
      set src(_value: string) {
        this.onerror?.();
      }
    }
    vi.stubGlobal("Image", FailingImage);
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__fallback").exists()).toBe(true);
    expect(wrapper.find(".page-page-pet__sprite").exists()).toBe(false);
  });

  it("窄屏与学习助手单栏布局不渲染、不加载素材，回到宽屏后再恢复", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const created: string[] = [];
    class TrackedImage {
      onerror: (() => void) | null = null;
      onload: (() => void) | null = null;
      set src(value: string) {
        created.push(value);
      }
    }
    vi.stubGlobal("Image", TrackedImage);
    setViewport(375, 812);
    const wrapper = mountPet(() => 0, "/");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(false);
    expect(wrapper.find(".page-page-pet__restore").exists()).toBe(false);
    vi.advanceTimersByTime(5_000);
    await wrapper.vm.$nextTick();
    expect(created).toHaveLength(0);

    setViewport(1366, 900);
    window.dispatchEvent(new Event("resize"));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(true);
    vi.advanceTimersByTime(1_000);
    await wrapper.vm.$nextTick();
    expect(created.length).toBeGreaterThan(0);

    await wrapper.setProps({ path: "/assistant" });
    setViewport(900, 800);
    window.dispatchEvent(new Event("resize"));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(false);
  });

  it("自定义位置保存按用户隔离，不同账号互不共享位置与收藏", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    writePetStorage("student-a", "stickers", JSON.stringify({ "combo-3": "2027-01-01T00:00:00Z" }));
    writePetStorage("student-a", "position", JSON.stringify({ x: 300, y: 200 }));
    const wrapperA = mountPet(() => 0, "/", { userId: "student-a" });
    await wrapperA.vm.$nextTick();
    expect(wrapperA.get(".page-page-pet").attributes("style")).toContain("left: 300px");
    expect(petStorageKey("student-a", "stickers")).toContain("student-a");
    wrapperA.unmount();
    wrappers.pop();

    const wrapperB = mountPet(() => 0, "/", { userId: "student-b" });
    await wrapperB.vm.$nextTick();
    expect(wrapperB.get(".page-page-pet").attributes("style")).toContain("left: 1184px");
    expect(JSON.parse(readPetStorage("student-b", "stickers") ?? "{}")).toEqual({});
    expect(readPetStorage("student-a", "settings")).toBeNull();
  });

  it("操作面板与计时面板可用键盘关闭；打开时不排队重复气泡", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await openMenu(wrapper);
    expect(wrapper.find(".page-page-pet__menu").exists()).toBe(true);
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__menu").exists()).toBe(false);

    await openMenu(wrapper);
    await findButton(wrapper, "开始专注", ".page-page-pet__menu button").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__timer-panel").exists()).toBe(true);
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__timer-panel").exists()).toBe(false);
    expect(PET_REACTION_VISIBLE_MS).toBeGreaterThan(0);
  });
});
