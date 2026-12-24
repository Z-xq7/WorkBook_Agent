import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { AssistantCardData, AssistantToolCallRecord } from "@/api/assistant";
import AssistantToolCard from "./AssistantToolCard.vue";

const RouterLinkStub = {
  props: ["to"],
  template: "<a :data-to='typeof to === \"string\" ? to : \"\"'><slot /></a>",
};

function record(
  card: AssistantCardData,
  overrides: Partial<AssistantToolCallRecord> = {},
): AssistantToolCallRecord {
  return {
    id: "call-1",
    tool_call_id: "call-1",
    seq: 1,
    tool: "search_questions",
    tool_name: "search_questions",
    args: {},
    status: "succeeded",
    refusal_reason: null,
    card,
    result_summary: null,
    error_message: null,
    latency_ms: 10,
    cost_yuan: 0,
    created_at: "2026-12-24T00:00:00Z",
    confirmed_at: null,
    ...overrides,
  };
}

function mountCard(
  item: AssistantToolCallRecord,
  props: Record<string, unknown> = {},
) {
  return mount(AssistantToolCard, {
    props: { record: item, ...props },
    global: { stubs: { RouterLink: RouterLinkStub } },
  });
}

describe("AssistantToolCard", () => {
  it("展示题目检索卡片且不包含答案与解析，可请求讲解", async () => {
    const wrapper = mountCard(
      record({
        type: "question_list",
        total: 1,
        items: [
          {
            question_id: "q-1",
            stem_preview: "关于循环的第一题",
            type: "single_choice",
            type_label: "单选题",
            difficulty: "basic",
            difficulty_label: "基础",
            bloom_level: "understand",
            bloom_level_label: "理解",
            primary_knowledge_point_code: "loops.for",
            primary_knowledge_point_name: "for 循环",
            knowledge_point_codes: ["loops.for"],
            subject_name: "Python 程序设计",
          },
        ],
      }),
    );
    const text = wrapper.text();
    expect(text).toContain("题目检索");
    expect(text).toContain("共 1 条");
    expect(text).toContain("关于循环的第一题");
    expect(text).toContain("单选题");
    expect(text).toContain("基础");
    expect(text).toContain("for 循环（loops.for）");
    expect(text).toContain("Python 程序设计");
    expect(text).toContain("不展示答案与解析");
    expect(text).not.toContain("correct_keys");

    await wrapper.find(".assistant-explain-btn").trigger("click");
    expect(wrapper.emitted("explain")).toEqual([["q-1"]]);
  });

  it("展示空检索结果与禁用讲解按钮", async () => {
    const wrapper = mountCard(
      record(
        {
          type: "question_list",
          total: 0,
          items: [],
          empty_message: "没有检索到匹配的题目",
        },
        { status: "succeeded" },
      ),
      { disabled: true },
    );
    expect(wrapper.text()).toContain("没有检索到匹配的题目");
    expect(wrapper.find(".assistant-explain-btn").exists()).toBe(false);
  });

  it("展示方向提示卡片的模式、提示与参考资料，缓存命中带缓存标签", () => {
    const explanation: AssistantCardData = {
      type: "explanation",
      question_id: "q-1",
      mode: "hint",
      cached: true,
      mode_label: "方向提示",
      type_label: "单选题",
      difficulty_label: "基础",
      stem_preview: "关于循环的第一题",
      options: [],
      evidence: [
        {
          document_title: "课程讲义",
          page: 12,
          snippet: "range(n) 生成 0 到 n-1",
        },
      ],
      notice: "该题尚未作答，仅提供方向提示，不展示答案。",
      ai_notice: "内容由 AI 生成，仅用于学习参考。",
    };
    const wrapper = mountCard(record(explanation));
    const text = wrapper.text();
    expect(text).toContain("方向提示");
    expect(text).toContain("缓存");
    expect(text).toContain("该题尚未作答，仅提供方向提示，不展示答案。");
    expect(text).toContain("参考资料（1）");
    expect(text).toContain("《课程讲义》");
    expect(text).toContain("第 12 页");
    expect(text).toContain("内容由 AI 生成，仅用于学习参考。");
    expect(wrapper.find("a[data-to='/mastery']").exists()).toBe(false);
  });

  it("展示学情摘要各分区、数值与跳转链接", () => {
    const wrapper = mountCard(
      record({
        type: "learning_state",
        sections: ["mastery", "wrong", "today", "statistics"],
        generated_at: "2026-12-24T00:00:00Z",
        mastery: [
          {
            subject_code: "python",
            subject_name: "Python 程序设计",
            code: "loops.for",
            name: "for 循环",
            overall: 0.42,
            answered_count: 2,
            levels: [{ bloom_level: "understand", bloom_level_label: "理解", value: 0.42 }],
          },
        ],
        wrong: [
          {
            wrong_id: "w-1",
            question_id: "q-1",
            stem_preview: "关于循环的第一题",
            type: "single_choice",
            difficulty: "basic",
            error_cause: "concept",
            error_cause_label: "概念理解",
            wrong_count: 1,
            last_wrong_at: "2026-12-24T00:00:00Z",
          },
        ],
        today: { due_count: 1, items: [] },
        statistics: {
          submitted_exercise_count: 2,
          answered_count: 5,
          correct_rate: 0.6,
          active_wrong_count: 1,
          recent_30d_answer_count: 3,
        },
      }),
    );
    const text = wrapper.text();
    expect(text).toContain("for 循环（loops.for）· 掌握度 0.42");
    expect(text).toContain("关于循环的第一题（概念理解）");
    expect(text).toContain("今日待复习 1 项");
    expect(text).toContain("已提交练习 2 次");
    expect(text).toContain("累计作答 5 题");
    expect(text).toContain("正确率 0.6");
    expect(text).toContain("活跃错题 1 道");
    expect(wrapper.find("a[data-to='/mastery']").exists()).toBe(true);
    expect(wrapper.find("a[data-to='/wrong']").exists()).toBe(true);
    expect(wrapper.find("a[data-to='/recommendations']").exists()).toBe(true);
  });

  it("确认卡片展示详情与预估模型，并发出确认/取消事件", async () => {
    const confirmRecord = record(
      {
        type: "confirm",
        status: "awaiting_confirm",
        title: "生成 8 道练习题",
        detail: ["课程：Python 程序设计", "题量：8 题"],
        estimate: {
          duration: "约 10—30 秒",
          model_source: "official",
          model: "deepseek-flash",
          model_label: "平台默认模型 deepseek-flash",
        },
      },
      { tool: "generate_exercise", status: "awaiting_confirm" },
    );
    const wrapper = mountCard(confirmRecord);
    const text = wrapper.text();
    expect(text).toContain("等待确认");
    expect(text).toContain("生成 8 道练习题");
    expect(text).toContain("课程：Python 程序设计");
    expect(text).toContain("约 10—30 秒");
    expect(text).toContain("平台默认模型 deepseek-flash");
    expect(text).not.toMatch(/价格|费用|付费|免费|余额/);

    const buttons = wrapper.findAll(".assistant-confirm-actions button");
    expect(buttons.map((button) => button.text())).toEqual(["确认执行", "取消"]);
    await buttons[0]!.trigger("click");
    await buttons[1]!.trigger("click");
    expect(wrapper.emitted("confirm")).toEqual([["call-1"]]);
    expect(wrapper.emitted("cancel")).toEqual([["call-1"]]);

    await wrapper.setProps({ busy: true, activeAction: "confirm" });
    expect(wrapper.find(".assistant-confirm-btn").text()).toBe("正在执行…");
    expect(wrapper.find(".assistant-confirm-btn").attributes("disabled")).toBeDefined();
    expect(wrapper.find(".assistant-cancel-btn").attributes("disabled")).toBeDefined();

    await wrapper.setProps({ busy: true, activeAction: "cancel" });
    expect(wrapper.find(".assistant-cancel-btn").text()).toBe("正在取消…");
  });

  it("拒绝、失败与取消结果展示原因和替代入口", async () => {
    const rejected = mountCard(
      record(
        {
          type: "result",
          status: "rejected",
          message: "已取消本次操作",
          alternatives: [],
        },
        { status: "rejected" },
      ),
    );
    expect(rejected.text()).toContain("已取消");
    expect(rejected.text()).toContain("已取消本次操作");

    const refused = mountCard(
      record(
        {
          type: "result",
          status: "refused",
          message: "平台默认模型本月调用已达保护上限，请配置自定义模型继续使用或下月再试。",
          alternatives: [
            { label: "前往模型设置", path: "/settings/model" },
            { label: "智能出题", path: "/generate" },
            { label: "薄弱点推荐", path: "/recommendations" },
            { label: "错题复习", path: "/wrong" },
            { label: "预置练习册", path: "/preset-papers" },
          ],
        },
        { status: "refused" },
      ),
    );
    expect(refused.text()).toContain("已拒绝");
    expect(refused.text()).toContain("保护上限");
    const links = refused
      .findAll(".assistant-alternatives a")
      .map((link) => link.attributes("data-to"));
    expect(links).toEqual([
      "/settings/model",
      "/generate",
      "/recommendations",
      "/wrong",
      "/preset-papers",
    ]);
  });

  it("展示生成任务、组卷导出与变式任务结果卡片", () => {
    const generation = mountCard(
      record({
        type: "generation_task",
        status: "succeeded",
        task_id: "t-1",
        exercise_id: "e-1",
        task_status: "pending",
        item_count: 8,
        model_source: "custom",
        model: "my-model",
        progress_url: "/generate?task=t-1",
        exercise_url: "/exercises/e-1",
      }),
    );
    expect(generation.text()).toContain("已创建生成任务");
    expect(generation.text()).toContain("共 8 题，任务状态：排队中");
    expect(generation.text()).toContain("当前生效模型：自定义模型 my-model");
    expect(generation.find("a[data-to='/generate?task=t-1']").exists()).toBe(true);
    expect(generation.find("a[data-to='/exercises/e-1']").exists()).toBe(true);

    const workbook = mountCard(
      record({
        type: "workbook_export",
        status: "succeeded",
        exercise_id: "e-2",
        workbook_id: "w-2",
        task_id: "t-2",
        item_count: 4,
        target_count: 6,
        shortfall: 2,
        formats: ["docx", "pdf"],
        exercise_url: "/exercises/e-2",
        export_url: "/workbooks",
      }),
    );
    expect(workbook.text()).toContain("已组卷并创建导出任务");
    expect(workbook.text()).toContain("实际组卷 4 题，目标 6 题");
    expect(workbook.text()).toContain("缺口 2 题");
    expect(workbook.text()).toContain("导出格式：docx + pdf");
    expect(workbook.find("a[data-to='/exercises/e-2']").exists()).toBe(true);
    expect(workbook.find("a[data-to='/workbooks']").exists()).toBe(true);

    const variant = mountCard(
      record({
        type: "variant_task",
        status: "succeeded",
        task_id: "t-3",
        exercise_id: "e-3",
        task_status: "running",
        error_cause: "concept",
        error_cause_label: "概念理解",
        count: 2,
        progress_url: "/generate?task=t-3",
        exercise_url: "/exercises/e-3",
      }),
    );
    expect(variant.text()).toContain("已创建错因变式任务");
    expect(variant.text()).toContain("共 2 题，错因：概念理解，任务状态：生成中");
    expect(variant.find("a[data-to='/generate?task=t-3']").exists()).toBe(true);
  });

  it("组卷导出部分失败时在结果卡保留练习链接", () => {
    const wrapper = mountCard(
      record(
        {
          type: "result",
          status: "failed",
          message: "练习已组好，但导出任务创建失败：已有进行中的导出任务，请稍后重试。",
          exercise_id: "e-9",
          exercise_url: "/exercises/e-9",
        },
        { status: "failed" },
      ),
    );
    expect(wrapper.text()).toContain("操作失败");
    expect(wrapper.text()).toContain("练习已组好，但导出任务创建失败");
    expect(wrapper.find("a[data-to='/exercises/e-9']").text()).toBe("进入练习");
  });

  it("未知卡片退回通用提示，不展示原始载荷", () => {
    const wrapper = mountCard(record({ type: "something_else", secret: "payload" } as AssistantCardData));
    expect(wrapper.text()).toContain("已完成");
    expect(wrapper.text()).toContain("操作已完成。");
    expect(wrapper.text()).not.toContain("payload");
  });
});
