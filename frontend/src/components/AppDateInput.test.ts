import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import AppDateInput from "./AppDateInput.vue";

describe("AppDateInput", () => {
  it("统一外框下的日期输入支持写入与清除", async () => {
    const wrapper = mount(AppDateInput, {
      props: { modelValue: "", label: "开始日期" },
    });
    const input = wrapper.get('input[aria-label="开始日期"]');
    expect(input.attributes("type")).toBe("date");
    expect(wrapper.find(".app-date-field").classes()).toContain("is-empty");
    expect(wrapper.find(".app-date-clear").exists()).toBe(false);

    await input.setValue("2026-12-01");
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual(["2026-12-01"]);

    await wrapper.setProps({ modelValue: "2026-12-01" });
    expect(wrapper.find(".app-date-field").classes()).not.toContain("is-empty");
    const clear = wrapper.get('button[aria-label="清除开始日期"]');
    expect(clear.text()).toBe("清除");
    await clear.trigger("click");
    expect(wrapper.emitted("update:modelValue")?.at(-1)).toEqual([""]);
    wrapper.unmount();
  });
});
