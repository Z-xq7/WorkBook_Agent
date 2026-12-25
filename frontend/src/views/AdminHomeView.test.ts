import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import AdminHomeView from "./AdminHomeView.vue";

describe("管理首页", () => {
  it("展示题库统计入口并保留其他管理入口", () => {
    const wrapper = mount(AdminHomeView, {
      global: {
        stubs: {
          RouterLink: {
            props: ["to"],
            template: "<a :data-to='to'><slot /></a>",
          },
        },
      },
    });
    expect(wrapper.get("h1").text()).toBe("管理后台已就绪");
    expect(wrapper.find('a[data-to="/admin/question-stats"]').text()).toBe(
      "查看题库统计",
    );
    expect(wrapper.find('a[data-to="/admin/review"]').text()).toBe(
      "进入审核队列",
    );
    expect(wrapper.find('a[data-to="/admin/knowledge"]').exists()).toBe(true);
    expect(wrapper.find('a[data-to="/admin/preset-papers"]').exists()).toBe(
      true,
    );
    expect(wrapper.text()).toContain("题库治理");
    expect(wrapper.text()).not.toMatch(/余额|免费|付费/);
    wrapper.unmount();
  });
});
