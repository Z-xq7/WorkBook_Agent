import { mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import PagePagePet from "./PagePagePet.vue";
import {
  PET_ANGRY_DELAY_MS,
  PET_ANGRY_SPEECHES,
  PET_DRAG_SPEECHES,
  PET_INITIAL_SPEECH_DELAY_MS,
  PET_REACTION_VISIBLE_MS,
  PET_SPEECH_GAP_MIN_MS,
  PET_SPEECH_VISIBLE_MS,
  PET_STORAGE_CHAT_PAUSED,
  PET_STORAGE_ENABLED,
  PET_STORAGE_POSITION,
} from "@/utils/pagePagePet";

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

function mountPet(random: () => number = () => 0, path?: string): VueWrapper {
  const wrapper = mount(PagePagePet, { props: { random, path } });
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
  });

  afterEach(() => {
    while (wrappers.length > 0) {
      wrappers.pop()?.unmount();
    }
    document.querySelectorAll(".assistant-sidebar, .exercise-side, .exercise-controls--sticky").forEach((node) => node.remove());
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
    expect(wrapper.find(".page-page-pet__fx--sparkles").exists()).toBe(true);

    const sprite = wrapper.get(".page-page-pet__sprite");
    expect(sprite.attributes("style")).toContain("/assistant/pet/encourage.webp");
    expect(sprite.attributes("style")).toContain("1000% 100%");
    expect(sprite.attributes("data-frame")).toBe("0");

    vi.advanceTimersByTime(120);
    await wrapper.vm.$nextTick();
    expect(sprite.attributes("data-frame")).toBe("1");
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
  });

  afterEach(() => {
    while (wrappers.length > 0) {
      wrappers.pop()?.unmount();
    }
    document.querySelectorAll(".assistant-sidebar, .exercise-side, .exercise-controls--sticky").forEach((node) => node.remove());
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
    const wrapper = mount(PagePagePet, {
      props: { random: () => 0, path: "/" },
      attachTo: document.body,
    });
    wrappers.push(wrapper);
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
