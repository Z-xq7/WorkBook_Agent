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
});
