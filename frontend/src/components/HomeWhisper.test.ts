import { mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import HomeWhisper from "./HomeWhisper.vue";

function mountWhisper(now: Date) {
  return mount(HomeWhisper, { props: { now } });
}

describe("HomeWhisper", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("凌晨展示夜猫子文案并支持换一句与定时轮换", async () => {
    vi.useFakeTimers();
    const wrapper = mountWhisper(new Date("2026-12-31T16:30:00Z"));
    expect(wrapper.get(".home-whisper__text").text()).toContain("夜猫子");
    expect(wrapper.get(".home-whisper__text").text()).toBe(
      "夜猫子，这么晚还不睡是有什么心事吗？",
    );
    const first = wrapper.get(".home-whisper__text").text();

    await wrapper.get(".home-whisper__next").trigger("click");
    const second = wrapper.get(".home-whisper__text").text();
    expect(second).not.toBe(first);

    vi.advanceTimersByTime(14_000);
    await wrapper.vm.$nextTick();
    expect(wrapper.get(".home-whisper__text").text()).not.toBe(second);
    wrapper.unmount();
  });

  it("可以收起为小按钮并重新展开", async () => {
    vi.useFakeTimers();
    const wrapper = mountWhisper(new Date("2026-12-30T23:00:00Z"));
    await wrapper.get(".home-whisper__close").trigger("click");
    expect(wrapper.find(".home-whisper__text").exists()).toBe(false);
    const reopen = wrapper.get(".home-whisper__reopen");
    expect(reopen.attributes("aria-label")).toBe("展开学习小纸条");
    await reopen.trigger("click");
    expect(wrapper.get(".home-whisper__text").text()).toContain("早上好");
    wrapper.unmount();
  });
});
