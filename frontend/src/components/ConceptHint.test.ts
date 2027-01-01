import { mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it } from "vitest";

import ConceptHint from "./ConceptHint.vue";

describe("ConceptHint", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("首次显示说明，点击知道了后隐藏并记住", async () => {
    const wrapper = mount(ConceptHint, {
      props: { name: "practice-mode", text: "练习模式说明" },
    });
    expect(wrapper.find(".concept-hint").exists()).toBe(true);
    expect(wrapper.text()).toContain("练习模式说明");
    expect(wrapper.attributes("data-concept")).toBe("practice-mode");

    await wrapper.get(".concept-hint__close").trigger("click");
    expect(wrapper.find(".concept-hint").exists()).toBe(false);
    expect(window.localStorage.getItem("workbook.concept.practice-mode")).toBe("1");
  });

  it("已点击过的不再渲染，不同名称互不影响", () => {
    window.localStorage.setItem("workbook.concept.variant", "1");
    const dismissed = mount(ConceptHint, {
      props: { name: "variant", text: "变式训练说明" },
    });
    expect(dismissed.find(".concept-hint").exists()).toBe(false);

    const fresh = mount(ConceptHint, {
      props: { name: "tutor", text: "题内提示说明" },
    });
    expect(fresh.find(".concept-hint").exists()).toBe(true);
  });
});
