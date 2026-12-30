import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import AssistantMarkdown from "./AssistantMarkdown.vue";

describe("AssistantMarkdown", () => {
  it("renders markdown structure into the bubble body", () => {
    const wrapper = mount(AssistantMarkdown, {
      props: {
        content: "## 我可以帮你\n\n- **查询学习情况**：看薄弱考点\n- 导出 `pdf` 练习册",
      },
    });
    expect(wrapper.find(".assistant-md").exists()).toBe(true);
    expect(wrapper.find("h2").text()).toBe("我可以帮你");
    expect(wrapper.find("ul li strong").text()).toBe("查询学习情况");
    expect(wrapper.find("code").text()).toBe("pdf");
  });

  it("renders fenced code blocks and never executes raw html", () => {
    const wrapper = mount(AssistantMarkdown, {
      props: {
        content: "```python\nprint(1)\n```\n\n<img src=x onerror=alert(1)>",
      },
    });
    expect(wrapper.find("pre.md-code code").text()).toBe("print(1)");
    expect(wrapper.find("img").exists()).toBe(false);
    expect(wrapper.text()).toContain("<img src=x onerror=alert(1)>");
  });

  it("updates when content changes", async () => {
    const wrapper = mount(AssistantMarkdown, {
      props: { content: "**旧**" },
    });
    expect(wrapper.find("strong").text()).toBe("旧");
    await wrapper.setProps({ content: "*新*" });
    expect(wrapper.find("em").text()).toBe("新");
    expect(wrapper.find("strong").exists()).toBe(false);
  });
});
