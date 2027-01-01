import { mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import HomeWhisper from "./HomeWhisper.vue";

function mountWhisper(now: Date) {
  return mount(HomeWhisper, { props: { now } });
}

describe("HomeWhisper", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("凌晨展示夜猫子文案并支持换一句与定时轮换", async () => {
    vi.useFakeTimers();
    const wrapper = mountWhisper(new Date("2026-12-31T16:30:00Z"));
    expect(wrapper.get(".home-whisper__text").text()).toContain("夜猫子");
    expect(wrapper.get(".home-whisper__text").text()).toBe(
      "夜猫子，这么晚还不睡是有什么心事吗？",
    );
    expect(wrapper.get(".home-whisper__kind").text()).toBe("时段关怀");
    expect(wrapper.get(".home-whisper").attributes("data-kind")).toBe("care");
    expect(wrapper.get(".home-whisper").attributes("data-mood")).toBe("encourage");
    expect(wrapper.get(".home-whisper__sprite").attributes("src")).toContain(
      "/assistant/encourage_01.webp",
    );
    expect(wrapper.find(".home-whisper__fx--sparkles").exists()).toBe(true);
    expect(wrapper.find(".home-whisper__fx--confetti").exists()).toBe(false);
    const first = wrapper.get(".home-whisper__text").text();

    vi.advanceTimersByTime(760);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".home-whisper__sprite").attributes("src")).toContain(
      "/assistant/encourage_02.webp",
    );
    vi.advanceTimersByTime(820);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".home-whisper__sprite").attributes("src")).toContain(
      "/assistant/encourage_01.webp",
    );

    await wrapper.get(".home-whisper__next").trigger("click");
    const second = wrapper.get(".home-whisper__text").text();
    expect(second).not.toBe(first);

    vi.advanceTimersByTime(14_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".home-whisper__text").text()).not.toBe(second);
    wrapper.unmount();
  });

  it("按纸条类型切换页页动作、特效与标签", async () => {
    vi.useFakeTimers();
    // 北京时间 08:00：前两条为早上关怀，再往后依次是学习小技巧与冷知识。
    const wrapper = mountWhisper(new Date("2026-12-31T00:00:00Z"));
    expect(wrapper.get(".home-whisper__kind").text()).toBe("时段关怀");
    expect(wrapper.get(".home-whisper__sprite").attributes("src")).toContain(
      "/assistant/idle.webp",
    );
    expect(wrapper.find(".home-whisper__fx--sparkles").exists()).toBe(false);

    await wrapper.get(".home-whisper__next").trigger("click");
    expect(wrapper.get(".home-whisper__kind").text()).toBe("时段关怀");

    await wrapper.get(".home-whisper__next").trigger("click");
    expect(wrapper.get(".home-whisper__text").text()).toMatch(/^小技巧：/);
    expect(wrapper.get(".home-whisper__kind").text()).toBe("学习小技巧");
    expect(wrapper.get(".home-whisper").attributes("data-kind")).toBe("tip");
    expect(wrapper.get(".home-whisper").attributes("data-mood")).toBe("think");
    expect(wrapper.get(".home-whisper__sprite").attributes("src")).toContain(
      "/assistant/think_01.webp",
    );
    expect(wrapper.find(".home-whisper__fx--sparkles").exists()).toBe(true);

    await wrapper.get(".home-whisper__next").trigger("click");
    await wrapper.get(".home-whisper__next").trigger("click");
    await wrapper.get(".home-whisper__next").trigger("click");
    expect(wrapper.get(".home-whisper__text").text()).toMatch(/^冷知识：/);
    expect(wrapper.get(".home-whisper__kind").text()).toBe("冷知识");
    expect(wrapper.get(".home-whisper").attributes("data-kind")).toBe("fact");
    expect(wrapper.get(".home-whisper").attributes("data-mood")).toBe("celebrate");
    expect(wrapper.get(".home-whisper__sprite").attributes("src")).toContain(
      "/assistant/celebrate_01.webp",
    );
    expect(wrapper.find(".home-whisper__fx--confetti").exists()).toBe(true);
    expect(wrapper.find(".home-whisper__fx--sparkles").exists()).toBe(false);
    wrapper.unmount();
  });

  it("可以收起为带页页头像的小按钮并重新展开", async () => {
    vi.useFakeTimers();
    const wrapper = mountWhisper(new Date("2026-12-30T23:00:00Z"));
    await wrapper.get(".home-whisper__close").trigger("click");
    expect(wrapper.find(".home-whisper__text").exists()).toBe(false);
    const reopen = wrapper.get(".home-whisper__reopen");
    expect(reopen.attributes("aria-label")).toBe("展开学习小纸条");
    expect(reopen.get(".home-whisper__reopen-avatar").attributes("src")).toContain(
      "/assistant/avatar.webp",
    );

    vi.advanceTimersByTime(20_000);
    await wrapper.vm.$nextTick();
    await reopen.trigger("click");
    expect(wrapper.get(".home-whisper__text").text()).toContain("早上好");
    expect(wrapper.find(".home-whisper__sprite").exists()).toBe(true);
    wrapper.unmount();
  });

  it("开启减少动态效果时停在静态首帧", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "matchMedia",
      vi.fn().mockReturnValue({
        matches: true,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      }),
    );
    const wrapper = mountWhisper(new Date("2026-12-31T16:30:00Z"));
    expect(wrapper.get(".home-whisper__sprite").attributes("src")).toContain(
      "/assistant/encourage_01.webp",
    );
    vi.advanceTimersByTime(3_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".home-whisper__sprite").attributes("src")).toContain(
      "/assistant/encourage_01.webp",
    );
    wrapper.unmount();
  });
});
