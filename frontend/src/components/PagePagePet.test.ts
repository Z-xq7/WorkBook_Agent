import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { getLearningReport } from "@/api/mastery";
import { todayReviews } from "@/api/wrongReview";
import { usePetStore } from "@/stores/pagePet";
import { beijingDateKey } from "@/utils/beijingTime";
import PagePagePet from "./PagePagePet.vue";
import {
  PET_AMBIENT_MIN_MS,
  PET_ANGRY_DELAY_MS,
  PET_ANGRY_SPEECHES,
  PET_BALL_VISIBLE_MS,
  PET_DIZZY_SPEECHES,
  PET_DRAG_SPEECHES,
  PET_INITIAL_SPEECH_DELAY_MS,
  PET_POMODORO_BREAK_MS,
  PET_POMODORO_FOCUS_MS,
  PET_REACTION_VISIBLE_MS,
  PET_SHY_SPEECHES,
  PET_SPEECH_GAP_MIN_MS,
  PET_SPEECH_VISIBLE_MS,
  PET_STORAGE_CHAT_PAUSED,
  PET_STORAGE_ENABLED,
  PET_STORAGE_POMODORO,
  PET_STORAGE_POSITION,
  PET_STORAGE_REVIEW_REMINDER,
  PET_STORAGE_SEASONAL,
  PET_STORAGE_STICKERS,
} from "@/utils/pagePagePet";

vi.mock("@/api/mastery", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/mastery")>();
  return { ...original, getLearningReport: vi.fn() };
});

vi.mock("@/api/wrongReview", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/wrongReview")>();
  return { ...original, todayReviews: vi.fn() };
});

function stubTodayStats(answered: number | null = 0, due = 0): void {
  if (answered === null) {
    vi.mocked(getLearningReport).mockRejectedValue(new Error("offline"));
  } else {
    vi.mocked(getLearningReport).mockResolvedValue({
      summary: { today_answered: answered },
    } as never);
  }
  vi.mocked(todayReviews).mockResolvedValue({
    items: Array.from({ length: due }, (_, index) => ({ plan_id: `plan-${index}` })) as never,
  });
}

const wrappers: VueWrapper[] = [];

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
  options: { navigate?: (to: string) => void; attachTo?: HTMLElement } = {},
): VueWrapper {
  const pinia = createPinia();
  setActivePinia(pinia);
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

function appendAnchor(className: string, rect: { left: number; top: number; right: number; bottom: number }): HTMLElement {
  const element = document.createElement("div");
  element.className = className.replace(/^\./, "");
  stubRect(element, rect);
  document.body.appendChild(element);
  return element;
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

async function tick(): Promise<void> {
  await Promise.resolve();
  await Promise.resolve();
}

describe("PagePagePet", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    localStorage.clear();
    setViewport();
    Reflect.deleteProperty(window, "matchMedia");
    stubTodayStats(0, 0);
  });

  afterEach(() => {
    while (wrappers.length > 0) {
      wrappers.pop()?.unmount();
    }
    document.querySelectorAll(".assistant-sidebar, .exercise-side, .exercise-controls--sticky, .result-action-bar").forEach((node) => node.remove());
    vi.useRealTimers();
    vi.clearAllMocks();
    vi.unstubAllGlobals();
    localStorage.clear();
    Reflect.deleteProperty(window, "matchMedia");
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: false,
    });
  });

  it("首次延迟后在气泡里按时段问候，展示高帧率精灵表且没有换一句", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z")); // 北京时间 00:30
    const wrapper = mountPet(() => 0.3);
    await wrapper.vm.$nextTick();

    expect(wrapper.find(".page-page-pet").exists()).toBe(true);
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();

    expect(wrapper.get(".page-page-pet__text").text()).toBe(
      "夜猫子，这么晚还不睡是有什么心事吗？",
    );
    expect(wrapper.get(".page-page-pet__kind").text()).toBe("时段关怀");
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("encourage");
    expect(wrapper.get(".page-page-pet").attributes("data-bubble-source")).toBe("auto");
    expect(wrapper.find(".page-page-pet__next").exists()).toBe(false);
    expect(wrapper.findAll("button").some((button) => button.text().includes("换一句"))).toBe(false);
    expect(wrapper.text()).not.toContain("换一句");
    // 新素材的举星动作已内置星星，不再叠加旧版 sparkles 贴图。
    expect(wrapper.find(".page-page-pet__fx--sparkles").exists()).toBe(false);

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

  it("点击页页会触发回应与动作，关掉后显示唤回胶囊并恢复问候", async () => {
    vi.setSystemTime(new Date("2026-12-31T00:30:00Z")); // 北京时间 08:30
    const wrapper = mountPet(() => 0);

    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("早上好");

    await wrapper.get(".page-page-pet__mover").trigger("click");
    expect(wrapper.get(".page-page-pet").attributes("data-bubble-source")).toBe("click");
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("celebrate");
    expect(wrapper.get(".page-page-pet__text").text()).toBe("被你摸摸头，电量满格！");

    vi.advanceTimersByTime(PET_REACTION_VISIBLE_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    await wrapper.get(".page-page-pet__mover").trigger("click");
    await wrapper.get(".page-page-pet__close").trigger("click");
    expect(wrapper.find(".page-page-pet").exists()).toBe(false);
    expect(wrapper.find(".page-page-pet__restore").exists()).toBe(true);
    expect(wrapper.get(".page-page-pet__restore").attributes("aria-label")).toBe("唤回页页桌宠");
    expect(localStorage.getItem(PET_STORAGE_ENABLED)).toBe("0");

    vi.advanceTimersByTime(60_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
    expect(wrapper.find(".page-page-pet__restore").exists()).toBe(true);

    await wrapper.get(".page-page-pet__restore").trigger("click");
    expect(wrapper.find(".page-page-pet").exists()).toBe(true);
    expect(localStorage.getItem(PET_STORAGE_ENABLED)).toBe("1");

    vi.advanceTimersByTime(380);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-bubble-source")).toBe("restore");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("早上好");
  });

  it("连续两次弹出都被忽略后，会生气地回应", async () => {
    vi.setSystemTime(new Date("2026-12-31T00:30:00Z"));
    const wrapper = mountPet(() => 0.1);

    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("早上好");

    vi.advanceTimersByTime(PET_SPEECH_VISIBLE_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("idle");

    const gap = PET_SPEECH_GAP_MIN_MS + Math.round(0.1 * (28_000 - 16_000));
    vi.advanceTimersByTime(gap);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__text").text()).not.toContain("早上好");
    expect(wrapper.get(".page-page-pet").attributes("data-action")).not.toBe("angry");

    vi.advanceTimersByTime(PET_SPEECH_VISIBLE_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    vi.advanceTimersByTime(PET_ANGRY_DELAY_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-bubble-source")).toBe("angry");
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("angry");
    expect(PET_ANGRY_SPEECHES.some((entry) => entry.text === wrapper.get(".page-page-pet__text").text())).toBe(true);
    expect(wrapper.find(".page-page-pet__fx--anger").exists()).toBe(true);
  });

  it("按住拖动会切换拖拽动作、限制在视口内并记住位置", async () => {
    vi.setSystemTime(new Date("2026-12-31T00:30:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();

    const root = wrapper.get(".page-page-pet");
    expect(root.attributes("style")).toContain("left: 1184px");
    expect(root.attributes("style")).toContain("top: 684px");

    dispatchPointer(wrapper.get(".page-page-pet__mover").element, "pointerdown", {
      clientX: 1260,
      clientY: 779,
      button: 0,
      pointerId: 7,
    });
    dispatchPointer(window, "pointermove", { clientX: 1060, clientY: 719, pointerId: 7 });
    await wrapper.vm.$nextTick();

    expect(root.attributes("data-action")).toBe("drag");
    expect(root.attributes("style")).toContain("left: 984px");
    expect(root.attributes("style")).toContain("top: 624px");

    dispatchPointer(window, "pointerup", { clientX: 1060, clientY: 719, pointerId: 7 });
    await wrapper.vm.$nextTick();

    expect(root.attributes("data-bubble-source")).toBe("drag");
    expect(PET_DRAG_SPEECHES.some((entry) => entry.text === wrapper.get(".page-page-pet__text").text())).toBe(true);
    expect(localStorage.getItem(PET_STORAGE_POSITION)).toBe(JSON.stringify({ x: 984, y: 624 }));

    wrapper.unmount();
    wrappers.pop();

    const remounted = mountPet(() => 0);
    await remounted.vm.$nextTick();
    expect(remounted.get(".page-page-pet").attributes("style")).toContain("left: 984px");
    expect(remounted.get(".page-page-pet").attributes("style")).toContain("top: 624px");
  });

  it("学习助手与作答页自动避开输入区和底部操作栏，拖动后保留用户位置", async () => {
    vi.setSystemTime(new Date("2026-12-31T00:30:00Z"));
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

    dispatchPointer(wrapper.get(".page-page-pet__mover").element, "pointerdown", {
      clientX: 1260,
      clientY: 779,
      button: 0,
      pointerId: 3,
    });
    dispatchPointer(window, "pointermove", { clientX: 1060, clientY: 719, pointerId: 3 });
    dispatchPointer(window, "pointerup", { clientX: 1060, clientY: 719, pointerId: 3 });
    await wrapper.vm.$nextTick();
    expect(localStorage.getItem(PET_STORAGE_POSITION)).toBe(JSON.stringify({ x: 984, y: 624 }));

    await wrapper.setProps({ path: "/assistant" });
    await wrapper.vm.$nextTick();
    root = wrapper.get(".page-page-pet");
    expect(root.attributes("style")).toContain("left: 984px");
    expect(root.attributes("style")).toContain("top: 624px");
  });

  it("智能出题结果区的吸底操作条出现后，桌宠自动移到操作条上方", async () => {
    vi.setSystemTime(new Date("2026-12-31T00:30:00Z"));
    const wrapper = mountPet(() => 0, "/generate");
    await wrapper.vm.$nextTick();
    let root = wrapper.get(".page-page-pet");
    expect(root.attributes("style")).toContain("left: 1184px");
    expect(root.attributes("style")).toContain("top: 684px");

    appendAnchor(".result-action-bar", { left: 264, top: 846, right: 1334, bottom: 900 });
    await flushPromises();
    await wrapper.vm.$nextTick();
    root = wrapper.get(".page-page-pet");
    expect(root.attributes("style")).toContain("left: 1184px");
    expect(root.attributes("style")).toContain("top: 648px");
  });

  it("开启减少动态效果时停留在静态首帧", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z"));
    stubMatchMedia(true);
    const wrapper = mountPet(() => 0);

    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("encourage");
    const sprite = wrapper.get(".page-page-pet__sprite");
    expect(sprite.attributes("data-frame")).toBe("0");

    vi.advanceTimersByTime(3_000);
    await tick();
    expect(sprite.attributes("data-frame")).toBe("0");
  });
});


function setDocumentHidden(hidden: boolean): void {
  Object.defineProperty(document, "hidden", {
    configurable: true,
    value: hidden,
  });
  document.dispatchEvent(new Event("visibilitychange"));
}

describe("PagePagePet hardening", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    localStorage.clear();
    setViewport();
    Reflect.deleteProperty(window, "matchMedia");
    stubTodayStats(0, 0);
  });

  afterEach(() => {
    while (wrappers.length > 0) {
      wrappers.pop()?.unmount();
    }
    document.querySelectorAll(".assistant-sidebar, .exercise-side, .exercise-controls--sticky, .result-action-bar").forEach((node) => node.remove());
    vi.useRealTimers();
    vi.clearAllMocks();
    vi.unstubAllGlobals();
    localStorage.clear();
    Reflect.deleteProperty(window, "matchMedia");
    Object.defineProperty(document, "hidden", {
      configurable: true,
      value: false,
    });
  });

  function stubTrackedImages(options: { fail?: boolean } = {}) {
    const created: string[] = [];
    class TrackedImage {
      onerror: (() => void) | null = null;
      onload: (() => void) | null = null;
      private source = "";
      get src(): string {
        return this.source;
      }
      set src(value: string) {
        this.source = value;
        created.push(value);
        if (options.fail) this.onerror?.();
      }
    }
    vi.stubGlobal("Image", TrackedImage);
    return created;
  }

  it("窄屏与学习助手单栏布局不渲染、不加载素材，回到宽屏后再恢复", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z"));
    const created = stubTrackedImages();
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
    expect(wrapper.get(".page-page-pet__text").text()).toBe(
      "夜猫子，这么晚还不睡是有什么心事吗？",
    );

    await wrapper.setProps({ path: "/assistant" });
    setViewport(900, 800);
    window.dispatchEvent(new Event("resize"));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(false);
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
  });

  it("关闭状态不预加载精灵表，唤回后恢复", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z"));
    localStorage.setItem(PET_STORAGE_ENABLED, "0");
    const created = stubTrackedImages();
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet").exists()).toBe(false);
    expect(wrapper.find(".page-page-pet__restore").exists()).toBe(true);
    vi.advanceTimersByTime(5_000);
    await wrapper.vm.$nextTick();
    expect(created).toHaveLength(0);

    await wrapper.get(".page-page-pet__restore").trigger("click");
    await wrapper.vm.$nextTick();
    expect(created.length).toBeGreaterThan(0);
    vi.advanceTimersByTime(500);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("夜猫子");
  });

  it("pointercancel 中断拖动后会恢复自动搭话", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z"));
    const wrapper = mountPet(() => 0);
    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
    vi.advanceTimersByTime(PET_SPEECH_VISIBLE_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    dispatchPointer(wrapper.get(".page-page-pet__mover").element, "pointerdown", {
      clientX: 1300,
      clientY: 850,
      button: 0,
      pointerId: 4,
    });
    dispatchPointer(window, "pointermove", { clientX: 1100, clientY: 760, pointerId: 4 });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("drag");
    dispatchPointer(window, "pointercancel", { clientX: 1100, clientY: 760, pointerId: 4 });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).not.toBe("drag");
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    vi.advanceTimersByTime(PET_SPEECH_GAP_MIN_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
  });

  it("页面隐藏时暂停计时，恢复可见后继续气泡计时", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z"));
    const wrapper = mountPet(() => 0);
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
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z"));
    const wrapper = mountPet(() => 0);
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

  it("右键菜单支持暂停搭话、继续搭话与回到默认位置", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await wrapper.get(".page-page-pet__mover").trigger("contextmenu");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__menu").exists()).toBe(true);
    const menuButtons = () => wrapper.findAll(".page-page-pet__menu button");
    expect(menuButtons()[0]!.text()).toBe("回到默认位置");
    expect((menuButtons()[0]!.element as HTMLButtonElement).disabled).toBe(true);

    await menuButtons()[1]!.trigger("click");
    expect(localStorage.getItem(PET_STORAGE_CHAT_PAUSED)).toBe("1");
    expect(wrapper.find(".page-page-pet__menu").exists()).toBe(false);
    vi.advanceTimersByTime(30_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);

    await wrapper.get(".page-page-pet__mover").trigger("contextmenu");
    await wrapper.vm.$nextTick();
    expect(wrapper.findAll(".page-page-pet__menu button")[1]!.text()).toBe("继续搭话");
    await wrapper.findAll(".page-page-pet__menu button")[1]!.trigger("click");
    vi.advanceTimersByTime(500);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);

    dispatchPointer(wrapper.get(".page-page-pet__mover").element, "pointerdown", {
      clientX: 1300,
      clientY: 850,
      button: 0,
      pointerId: 2,
    });
    dispatchPointer(window, "pointermove", { clientX: 1100, clientY: 760, pointerId: 2 });
    dispatchPointer(window, "pointerup", { clientX: 1100, clientY: 760, pointerId: 2 });
    await wrapper.vm.$nextTick();
    expect(localStorage.getItem(PET_STORAGE_POSITION)).not.toBeNull();

    await wrapper.get(".page-page-pet__mover").trigger("contextmenu");
    await wrapper.vm.$nextTick();
    const reset = wrapper.findAll(".page-page-pet__menu button")[0]!;
    expect((reset.element as HTMLButtonElement).disabled).toBe(false);
    await reset.trigger("click");
    expect(localStorage.getItem(PET_STORAGE_POSITION)).toBeNull();
    expect(wrapper.get(".page-page-pet").attributes("style")).toContain("left: 1184px");
  });

  it("精灵表加载失败时退回头像而不是空白", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z"));
    stubTrackedImages({ fail: true });
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__fallback").exists()).toBe(true);
    expect(wrapper.find(".page-page-pet__sprite").exists()).toBe(false);
  });

  it("关闭后焦点移到唤回按钮，唤回后焦点回到桌宠", async () => {
    vi.setSystemTime(new Date("2026-12-31T16:30:00Z"));
    const wrapper = mountPet(() => 0, "/", { attachTo: document.body });
    vi.advanceTimersByTime(PET_INITIAL_SPEECH_DELAY_MS);
    await wrapper.vm.$nextTick();
    await wrapper.get(".page-page-pet__close").trigger("click");
    await wrapper.vm.$nextTick();
    expect(document.activeElement).toBe(wrapper.get(".page-page-pet__restore").element);
    await wrapper.get(".page-page-pet__restore").trigger("click");
    await wrapper.vm.$nextTick();
    expect(document.activeElement).toBe(wrapper.get(".page-page-pet__mover").element);
  });
});


async function openPetMenu(wrapper: VueWrapper): Promise<void> {
  await wrapper.get(".page-page-pet__mover").trigger("contextmenu");
  await wrapper.vm.$nextTick();
}

function menuButton(wrapper: VueWrapper, text: string) {
  const button = wrapper
    .findAll(".page-page-pet__menu button")
    .find((item) => item.text().includes(text));
  expect(button, `菜单项：${text}`).toBeTruthy();
  return button!;
}

describe("PagePagePet learning features", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    localStorage.clear();
    setViewport();
    Reflect.deleteProperty(window, "matchMedia");
    stubTodayStats(0, 0);
  });

  afterEach(() => {
    while (wrappers.length > 0) {
      wrappers.pop()?.unmount();
    }
    vi.useRealTimers();
    vi.clearAllMocks();
    vi.unstubAllGlobals();
    localStorage.clear();
    Reflect.deleteProperty(window, "matchMedia");
    Object.defineProperty(document, "hidden", { configurable: true, value: false });
  });

  it("单题判定联动：答对点头、连对三题 combo、答错安慰，并解锁书签", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();

    pet.notifyAnswer(true);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("nod");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("答对了");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("初次答对");
    expect(wrapper.get(".page-page-pet__kind").text()).toBe("学习反馈");
    expect(wrapper.get(".page-page-pet").attributes("data-bubble-source")).toBe("event");

    pet.notifyAnswer(true);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("nod");

    pet.notifyAnswer(true);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("combo");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("连对 3 题");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("连对三题");

    pet.notifyAnswer(false);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("comfort");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("错一题没关系");

    const stored = JSON.parse(localStorage.getItem(PET_STORAGE_STICKERS) ?? "{}");
    expect(Object.keys(stored).sort()).toEqual(["combo-3", "first-correct"]);
  });

  it("交卷联动：全对庆祝、掌握度升级送礼、低分安慰并刷新今日数据", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await flushPromises();
    const callsAfterMount = vi.mocked(getLearningReport).mock.calls.length;

    pet.notifyExerciseSubmitted({ correct_count: 5, total: 5, mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("celebrate");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("全对！5 题");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("全对通关");

    pet.notifyExerciseSubmitted({
      correct_count: 2,
      total: 4,
      mastery_changes: [
        {
          knowledge_point_id: "kp-1",
          knowledge_point_name: "循环语句",
          before_value: 0.52,
          after_value: 0.64,
        },
      ],
    });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("gift");
    expect(wrapper.get(".page-page-pet__text").text()).toContain(
      "「循环语句」掌握度从 52% 升到 64%",
    );
    await flushPromises();
    expect(vi.mocked(getLearningReport).mock.calls.length).toBeGreaterThan(callsAfterMount);

    pet.notifyExerciseSubmitted({ correct_count: 1, total: 5, mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("comfort");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("1 / 5");

    const stored = JSON.parse(localStorage.getItem(PET_STORAGE_STICKERS) ?? "{}");
    expect(stored["all-correct"]).toBeTruthy();
    expect(stored["mastery-up"]).toBeTruthy();
  });

  it("错题复习联动：出师庆祝并解锁错题书签，答错则安慰", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await wrapper.vm.$nextTick();

    pet.notifyReviewResult({ is_correct: true, wrong_status: "mastered", mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("celebrate");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("出师啦");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("错题出师");
    let stored = JSON.parse(localStorage.getItem(PET_STORAGE_STICKERS) ?? "{}");
    expect(stored["wrong-mastered"]).toBeTruthy();

    pet.notifyReviewResult({ is_correct: false, wrong_status: "active", mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("comfort");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("没关系");

    pet.notifyReviewResult({ is_correct: true, wrong_status: "active", mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("nod");
    stored = JSON.parse(localStorage.getItem(PET_STORAGE_STICKERS) ?? "{}");
    expect(stored["first-correct"]).toBeTruthy();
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
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("focus");

    pet.setExamQuiet(false);
    pet.notifyExerciseSubmitted({ correct_count: 4, total: 5, mastery_changes: [] });
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(true);
    expect(wrapper.get(".page-page-pet__text").text()).toContain("答对 4 / 5 题");
  });

  it("番茄钟：开始后阅读待机并显示计时，25 分钟后伸懒腰进入休息", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await openPetMenu(wrapper);
    await menuButton(wrapper, "开始 25 分钟专注").trigger("click");
    await wrapper.vm.$nextTick();

    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("read");
    expect(wrapper.get(".page-page-pet__timer").text()).toBe("专注 25:00");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("开始 25 分钟专注");
    expect(JSON.parse(localStorage.getItem(PET_STORAGE_POMODORO) ?? "null")).toMatchObject({
      phase: "focus",
    });

    vi.advanceTimersByTime(PET_POMODORO_FOCUS_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__timer").text()).toMatch(/^休息 0[45]:\d{2}$/);
    expect(wrapper.get(".page-page-pet__text").text()).toContain("25 分钟专注完成");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("专注二十五分钟");
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("stretch");
    const stored = JSON.parse(localStorage.getItem(PET_STORAGE_STICKERS) ?? "{}");
    expect(stored["focus-25"]).toBeTruthy();

    vi.advanceTimersByTime(PET_POMODORO_BREAK_MS);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("休息结束");
    expect(wrapper.find(".page-page-pet__timer").exists()).toBe(false);
    expect(localStorage.getItem(PET_STORAGE_POMODORO)).toBeNull();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("greet");
  });

  it("番茄钟可以中途结束，不发放专注书签", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    await openPetMenu(wrapper);
    await menuButton(wrapper, "开始 25 分钟专注").trigger("click");
    await wrapper.vm.$nextTick();
    await openPetMenu(wrapper);
    const stop = menuButton(wrapper, "结束专注");
    expect(stop.text()).toContain("剩 25:00");
    await stop.trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__timer").exists()).toBe(false);
    expect(localStorage.getItem(PET_STORAGE_POMODORO)).toBeNull();
    expect(wrapper.get(".page-page-pet__text").text()).toContain("专注先到这儿");
    const stored = JSON.parse(localStorage.getItem(PET_STORAGE_STICKERS) ?? "{}");
    expect(stored["focus-25"]).toBeUndefined();
  });

  it("今日挂牌展示真实今日已答与待复习，点击跳转；到期复习时指向提醒并带按钮", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const navigate = vi.fn();
    const wrapper = mountPet(() => 0, undefined, { navigate });
    const pet = usePetStore();
    pet.setTodayStats({ answered: 3, reviewDue: 2 });
    await wrapper.vm.$nextTick();

    const sign = wrapper.get(".page-page-pet__sign");
    expect(sign.text()).toContain("今日 3 题");
    expect(sign.text()).toContain("待复习 2");
    expect(sign.attributes("aria-label")).toContain("今日已答 3 题");
    await sign.trigger("click");
    expect(navigate).toHaveBeenCalledWith("/wrong?tab=today");

    // 初始问候占用气泡时提醒会等待；问候结束后显示指向动作与去复习按钮。
    vi.advanceTimersByTime(
      PET_INITIAL_SPEECH_DELAY_MS + PET_SPEECH_VISIBLE_MS + 4_000,
    );
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("point");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("2 道错题");
    expect(localStorage.getItem(PET_STORAGE_REVIEW_REMINDER)).toBe(
      beijingDateKey(new Date()),
    );
    await wrapper.get(".page-page-pet__cta").trigger("click");
    expect(navigate).toHaveBeenLastCalledWith("/wrong?tab=today");
    expect(wrapper.find(".page-page-pet__bubble").exists()).toBe(false);
  });

  it("今日数据不可用时隐藏挂牌，不显示虚构数字", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    const pet = usePetStore();
    await flushPromises();
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__sign").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("今日 0");

    pet.setTodayStats({ answered: null, reviewDue: null });
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__sign").exists()).toBe(false);
  });

  it("右键菜单提供查看今日任务入口", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const navigate = vi.fn();
    const wrapper = mountPet(() => 0, undefined, { navigate });
    await wrapper.vm.$nextTick();
    await openPetMenu(wrapper);
    await menuButton(wrapper, "查看今日任务").trigger("click");
    expect(navigate).toHaveBeenCalledWith("/");
    expect(wrapper.find(".page-page-pet__menu").exists()).toBe(false);
  });

  it("书签收集册展示 9 枚书签的解锁状态，可用 Esc 关闭并归还焦点", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    localStorage.setItem(
      PET_STORAGE_STICKERS,
      JSON.stringify({ "combo-3": "2027-01-01T01:00:00.000Z" }),
    );
    const wrapper = mountPet(() => 0, undefined, { attachTo: document.body });
    await wrapper.vm.$nextTick();
    await openPetMenu(wrapper);
    await menuButton(wrapper, "书签收集册（1/9）").trigger("click");
    await wrapper.vm.$nextTick();

    expect(wrapper.find(".page-page-pet__menu").exists()).toBe(false);
    const dialog = wrapper.get(".page-page-pet__book");
    expect(dialog.attributes("role")).toBe("dialog");
    expect(dialog.attributes("aria-modal")).toBe("true");
    expect(wrapper.findAll(".pet-sticker")).toHaveLength(9);
    expect(wrapper.findAll(".pet-sticker--locked")).toHaveLength(8);
    expect(dialog.text()).toContain("连对三题");
    expect(dialog.text()).toContain("未解锁");
    expect(dialog.text()).toContain("2027-01-01");
    expect(document.activeElement).toBe(
      wrapper.get(".page-page-pet__book-close").element,
    );

    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__book").exists()).toBe(false);
    expect(document.activeElement).toBe(
      wrapper.get(".page-page-pet__mover").element,
    );
  });

  it("季节挂件：元旦挂灯笼，可关闭并记住选择；夏季不显示", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    const prop = wrapper.get(".page-page-pet__prop--seasonal");
    expect(prop.attributes("src")).toContain("/assistant/props/lantern.webp");

    await openPetMenu(wrapper);
    await menuButton(wrapper, "季节挂件：开").trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__prop--seasonal").exists()).toBe(false);
    expect(localStorage.getItem(PET_STORAGE_SEASONAL)).toBe("0");
    wrapper.unmount();
    wrappers.pop();

    const remounted = mountPet(() => 0);
    await remounted.vm.$nextTick();
    expect(remounted.find(".page-page-pet__prop--seasonal").exists()).toBe(false);
    remounted.unmount();
    wrappers.pop();

    vi.setSystemTime(new Date("2027-07-15T02:00:00Z"));
    const summer = mountPet(() => 0);
    await summer.vm.$nextTick();
    expect(summer.find(".page-page-pet__prop--seasonal").exists()).toBe(false);
  });

  it("自娱自乐抛纸团时可以接住并解锁接球书签", async () => {
    vi.setSystemTime(new Date("2027-01-01T04:00:00Z"));
    const wrapper = mountPet(() => 0);
    await wrapper.vm.$nextTick();
    vi.advanceTimersByTime(PET_AMBIENT_MIN_MS * 2);
    await wrapper.vm.$nextTick();

    const ball = wrapper.find(".page-page-pet__ball");
    expect(ball.exists()).toBe(true);
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("play");
    await ball.trigger("click");
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".page-page-pet__ball").exists()).toBe(false);
    expect(wrapper.get(".page-page-pet__text").text()).toContain("接住啦");
    expect(wrapper.get(".page-page-pet__text").text()).toContain("接球高手");
    const stored = JSON.parse(localStorage.getItem(PET_STORAGE_STICKERS) ?? "{}");
    expect(stored["ball-catch"]).toBeTruthy();
    expect(PET_BALL_VISIBLE_MS).toBeGreaterThan(0);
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
      PET_SHY_SPEECHES.some(
        (entry) => entry.text === wrapper.get(".page-page-pet__text").text(),
      ),
    ).toBe(true);

    dispatchPointer(mover.element, "pointerdown", {
      clientX: 1300,
      clientY: 850,
      button: 0,
      pointerId: 9,
    });
    dispatchPointer(window, "pointermove", { clientX: 1000, clientY: 850, pointerId: 9 });
    dispatchPointer(window, "pointermove", { clientX: 700, clientY: 850, pointerId: 9 });
    dispatchPointer(window, "pointermove", { clientX: 1000, clientY: 850, pointerId: 9 });
    dispatchPointer(window, "pointerup", { clientX: 1000, clientY: 850, pointerId: 9 });
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("dizzy");
    expect(
      PET_DIZZY_SPEECHES.some(
        (entry) => entry.text === wrapper.get(".page-page-pet__text").text(),
      ),
    ).toBe(true);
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
    expect(wrapper.get(".page-page-pet").classes()).toContain(
      "page-page-pet--fading",
    );

    vi.advanceTimersByTime(130);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".page-page-pet").attributes("data-action")).toBe("idle");
    expect(wrapper.get(".page-page-pet").classes()).not.toContain(
      "page-page-pet--fading",
    );
  });

  it("挂载不额外请求今日数据，只有交卷或复习后才刷新一次", async () => {
    vi.setSystemTime(new Date("2027-01-01T02:00:00Z"));
    const wrapper = mountPet(() => 0);
    await flushPromises();
    expect(getLearningReport).not.toHaveBeenCalled();
    expect(todayReviews).not.toHaveBeenCalled();

    stubTodayStats(4, 1);
    const pet = usePetStore();
    pet.notifyExerciseSubmitted({ correct_count: 3, total: 4, mastery_changes: [] });
    await flushPromises();
    expect(getLearningReport).toHaveBeenCalledTimes(1);
    expect(todayReviews).toHaveBeenCalledTimes(1);
    expect(pet.todayAnswered).toBe(4);
    expect(pet.todayReviewCount).toBe(1);
    expect(wrapper.get(".page-page-pet__sign").text()).toContain("今日 4 题");
    expect(wrapper.get(".page-page-pet__sign").text()).toContain("待复习 1");
  });
});
