import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { ExerciseDetail } from "@/api/generation";
import ReadyQuestionList from "./ReadyQuestionList.vue";

const exercise: ExerciseDetail = {
  id: "exercise-1",
  subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
  source: "generation",
  status: "ongoing",
  total_count: 1,
  started_at: "2026-12-15T00:00:00Z",
  submitted_at: null,
  items: [
    {
      id: "item-1",
      seq: 1,
      question_id: "question-1",
      type: "single_choice",
      stem: "break 语句的作用是什么？",
      options: [
        { key: "A", text: "结束当前循环" },
        { key: "B", text: "跳过本次循环" },
        { key: "C", text: "定义函数" },
        { key: "D", text: "创建列表" },
      ],
      difficulty: "basic",
      bloom_level: "understand",
      knowledge_point_codes: ["loops.break"],
      primary_knowledge_point_code: "loops.break",
      disclaimer: "AI 生成，仅供练习参考",
    },
  ],
};

describe("ready question list", () => {
  it("displays only stem options metadata and ai disclaimer", () => {
    const wrapper = mount(ReadyQuestionList, {
      props: { exercise },
      global: {
        stubs: {
          RouterLink: { template: "<a><slot /></a>" },
        },
      },
    });

    expect(wrapper.text()).toContain("break 语句的作用是什么？");
    expect(wrapper.text()).toContain("结束当前循环");
    expect(wrapper.text()).toContain("AI 生成，仅供练习参考");
    expect(wrapper.text()).not.toContain("正确选项");
    expect(wrapper.text()).not.toContain("答案解析");
    expect(wrapper.findAll(".ready-question__option")).toHaveLength(4);
  });

  it("shows a calm empty state before the first question is ready", () => {
    const wrapper = mount(ReadyQuestionList, { props: { exercise: null } });

    expect(wrapper.text()).toContain("题目通过校验后会出现在这里");
    expect(wrapper.find("article").exists()).toBe(false);
  });

  it("renders non-choice questions by type without showing answers", () => {
    const mixed: ExerciseDetail = {
      ...exercise,
      source: "variant",
      total_count: 4,
      items: [
        {
          ...exercise.items[0]!,
          id: "judge-item",
          seq: 1,
          type: "judge",
          stem: "判断题：break 可以结束循环。",
          options: [
            { key: "正确", text: "正确" },
            { key: "错误", text: "错误" },
          ],
        },
        {
          ...exercise.items[0]!,
          id: "fill-item",
          seq: 2,
          type: "fill_blank",
          stem: "填空题：第 1 空是____，第 2 空是____。",
          options: [],
          blank_count: 2,
        },
        {
          ...exercise.items[0]!,
          id: "code-item",
          seq: 3,
          type: "code_fill",
          stem: "代码填空题：使用____结束循环。",
          options: [],
          blank_count: 1,
        },
        {
          ...exercise.items[0]!,
          id: "short-item",
          seq: 4,
          type: "short_answer",
          stem: "简答题：说明 break 与 continue 的区别。",
          options: [],
        },
      ],
    };
    const wrapper = mount(ReadyQuestionList, {
      props: { exercise: mixed },
      global: {
        stubs: {
          RouterLink: { template: "<a><slot /></a>" },
        },
      },
    });

    const judge = wrapper.findAll("article").find((item) => item.text().includes("判断题"));
    const fill = wrapper.findAll("article").find((item) => item.text().includes("填空题"));
    const code = wrapper.findAll("article").find((item) => item.text().includes("代码填空题"));
    const short = wrapper.findAll("article").find((item) => item.text().includes("简答题"));
    expect(judge?.findAll(".ready-question__option")).toHaveLength(2);
    expect(fill?.text()).toContain("共 2 空");
    expect(fill?.text()).not.toContain("进入作答后填写");
    expect(fill?.findAll(".ready-question__option")).toHaveLength(0);
    expect(code?.text()).toContain("共 1 空");
    expect(short?.find(".tag.amber").text()).toBe("AI 参考评分");
    expect(wrapper.text()).not.toContain("结束循环。答案解析");
    expect(wrapper.text()).not.toContain("correct_keys");
  });
});

describe("ReadyQuestionList 摘要折叠与吸底操作条", () => {
  it("展示题型摘要，可收起与展开题目，并保留吸底开始作答", async () => {
    const { mount } = await import("@vue/test-utils");
    const { RouterLinkStub } = await import("@vue/test-utils");
    const exercise = {
      id: "exercise-1",
      subject: { id: "s1", code: "python", name: "Python 程序设计" },
      source: "generation",
      status: "ongoing",
      total_count: 2,
      started_at: "2026-12-30T00:00:00Z",
      submitted_at: null,
      correct_count: null,
      mode: "practice",
      items: [
        {
          id: "item-1",
          seq: 1,
          type: "single_choice",
          stem: "第一题",
          options: [],
          blank_count: null,
          difficulty: "basic",
          bloom_level: "remember",
          disclaimer: "AI 生成",
        },
        {
          id: "item-2",
          seq: 2,
          type: "judge",
          stem: "第二题",
          options: [],
          blank_count: null,
          difficulty: "basic",
          bloom_level: "understand",
          disclaimer: "AI 生成",
        },
      ],
    } as never;
    const wrapper = mount(ReadyQuestionList, {
      props: { exercise },
      global: { stubs: { RouterLink: RouterLinkStub } },
    });

    const summary = wrapper.get(".ready-question-summary");
    expect(summary.text()).toContain("单选题 1 · 判断题 1");
    const toggle = wrapper.get(".ready-question-toggle");
    expect(toggle.text()).toBe("收起题目");
    expect(toggle.attributes("aria-expanded")).toBe("true");
    expect(wrapper.findAll(".ready-question")).toHaveLength(2);

    await toggle.trigger("click");
    expect(wrapper.get(".ready-question-toggle").text()).toBe("展开全部 2 题");
    expect(wrapper.get(".ready-question-toggle").attributes("aria-expanded")).toBe("false");
    expect(wrapper.get(".ready-question-list").attributes("style")).toContain(
      "display: none",
    );
    expect(wrapper.findAll(".ready-question")).toHaveLength(2);

    await wrapper.get(".ready-question-toggle").trigger("click");
    expect(wrapper.get(".ready-question-list").attributes("style") ?? "").not.toContain(
      "display: none",
    );

    const actionBar = wrapper.get(".result-action-bar");
    expect(actionBar.text()).toContain("共 2 题");
    const link = actionBar.findComponent(RouterLinkStub);
    expect(link.props("to")).toBe("/exercises/exercise-1");
    expect(link.text()).toBe("开始作答");
    // 页面只保留一个“开始作答”入口
    expect(wrapper.findAllComponents(RouterLinkStub).filter((item) => item.text() === "开始作答")).toHaveLength(1);
    wrapper.unmount();
  });
});
