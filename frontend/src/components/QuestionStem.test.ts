import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import QuestionStem from "./QuestionStem.vue";

describe("QuestionStem 题干代码块渲染", () => {
  it("普通题干渲染为文本段落，不生成代码块", () => {
    const wrapper = mount(QuestionStem, {
      props: { stem: "break 的作用是什么？" },
    });

    expect(wrapper.find(".question-stem__text").text()).toBe(
      "break 的作用是什么？",
    );
    expect(wrapper.find(".question-stem__code").exists()).toBe(false);
  });

  it("围栏代码块渲染为可聚焦的等宽代码区", () => {
    const wrapper = mount(QuestionStem, {
      props: {
        stem: "阅读下面的代码，写出输出结果：\n```python\nfor i in range(3):\n    print(i)\n```",
      },
    });

    expect(wrapper.find(".question-stem__text").text()).toContain(
      "写出输出结果",
    );
    const code = wrapper.find("pre.question-stem__code");
    expect(code.exists()).toBe(true);
    expect(code.attributes("tabindex")).toBe("0");
    expect(code.find("code").text()).toBe(
      "for i in range(3):\n    print(i)",
    );
    expect(wrapper.find(".question-stem__language").text()).toBe("python");
  });

  it("未加围栏的多行代码与中文说明分为两段", () => {
    const wrapper = mount(QuestionStem, {
      props: {
        stem: "下面代码的输出是什么？\nint total = 0;\nfor (int i = 0; i < 3; i++) {\n    total += i;\n}\nprint(total);",
      },
    });

    expect(wrapper.find(".question-stem__text").text()).toBe(
      "下面代码的输出是什么？",
    );
    expect(wrapper.find(".question-stem__code code").text()).toContain(
      "total += i;",
    );
    expect(wrapper.find(".question-stem__language").text()).toBe("代码");
  });
});
