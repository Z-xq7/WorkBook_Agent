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
    expect(text).toContain("学情摘要");
    expect(text).not.toContain("（loops.for）· 掌握度 0.42");
    expect(text).toContain("for 循环");
    expect(text).toContain("42%");
    expect(wrapper.find(".assistant-mastery-list__bar i").attributes("style")).toContain(
      "width: 42%",
    );
    expect(text).toContain("关于循环的第一题");
    expect(text).toContain("概念理解");
    // 统计数字改为 KPI 数字块，不再堆叠整句描述。
    const tiles = wrapper.findAll(".assistant-stat");
    expect(tiles).toHaveLength(5);
    const tileText = (index: number) => tiles[index]!.text().replace(/\s+/g, " ");
    expect(tileText(0)).toContain("今日待复习");
    expect(tileText(0)).toContain("1 项");
    expect(tileText(1)).toContain("已提交练习");
    expect(tileText(1)).toContain("2 次");
    expect(tileText(2)).toContain("累计作答");
    expect(tileText(2)).toContain("5 题");
    expect(tileText(3)).toContain("正确率");
    expect(tileText(3)).toContain("60%");
    expect(tileText(4)).toContain("活跃错题");
    expect(tileText(4)).toContain("1 道");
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

describe("AssistantToolCard 学习计划与新增只读卡片", () => {
  it("考点讲解卡片展示掌握度与知识点梳理说明", () => {
    const wrapper = mountCard(
      record({
        type: "explanation",
        mode: "explain",
        mode_label: "考点讲解",
        stem_preview: "Python 程序设计 · for 循环",
        notice: "知识点梳理，仅供学习参考",
        ai_notice: "内容由 AI 生成，仅用于学习参考。",
        mastery: 0.42,
        evidence: [],
      }),
    );
    const text = wrapper.text();
    expect(text).toContain("考点讲解");
    expect(text).toContain("Python 程序设计 · for 循环");
    expect(text).toContain("当前掌握度 42%");
    expect(text).toContain("知识点梳理，仅供学习参考");
  });

  it("学习计划卡片按天展示任务与依据", () => {
    const wrapper = mountCard(
      record({
        type: "learning_plan",
        scope: "Python 程序设计",
        days: [
          {
            day: 1,
            date: "2026-12-30",
            label: "今天",
            focus: "今日到期复习",
            tasks: ["完成今日到期错题复习 3 题", "复习后攻克「for 循环」专项 10 题"],
            kp_code: "loops.for",
            mastery: 0.3,
            path_label: "攻当前",
          },
          {
            day: 2,
            date: "2026-12-31",
            label: "第 2 天",
            focus: "本周复盘",
            tasks: ["查看学情报告，对比本周掌握度变化"],
            kp_code: null,
            mastery: null,
            path_label: null,
          },
        ],
        basis: { due_review_count: 3, weak_point_count: 2, daily_goal: 15 },
      }),
    );
    const text = wrapper.text();
    expect(text).toContain("学习计划");
    expect(text).toContain("Python 程序设计 · 2 天");
    expect(text).toContain("今天");
    expect(text).toContain("2026-12-30");
    expect(text).toContain("攻当前");
    expect(text).toContain("掌握度 30%");
    expect(text).toContain("完成今日到期错题复习 3 题");
    expect(text).toContain("第 2 天");
    expect(text).toContain("本周复盘");
    expect(wrapper.find('a[data-to="/recommendations"]').exists()).toBe(true);
  });

  it("预置练习册卡片展示进度并可前往练习", () => {
    const wrapper = mountCard(
      record({
        type: "preset_paper_list",
        total: 1,
        preset_papers: [
          {
            preset_paper_id: "paper-1",
            title: "循环结构专项卷",
            subject_name: "Python 程序设计",
            target_count: 12,
            difficulty_label: "基础",
            attempt_count: 2,
            completed: true,
            latest_correct_rate: 0.833,
          },
        ],
      }),
    );
    const text = wrapper.text();
    expect(text).toContain("预置练习册");
    expect(text).toContain("循环结构专项卷");
    expect(text).toContain("12 题");
    expect(text).toContain("已完成 · 正确率 83.3%");
    const link = wrapper.find('a[data-to="/preset-papers/paper-1"]');
    expect(link.exists()).toBe(true);
    expect(link.text()).toContain("去练习");
  });

  it("预置练习册为空时展示空态文案", () => {
    const wrapper = mountCard(
      record({
        type: "preset_paper_list",
        total: 0,
        preset_papers: [],
        empty_message: "当前没有可用的预置练习册。",
      }),
    );
    expect(wrapper.text()).toContain("当前没有可用的预置练习册。");
  });

  it("错题筛选卡片展示摘要而不含答案字段", () => {
    const wrapper = mountCard(
      record({
        type: "wrong_list",
        total: 1,
        wrong_items: [
          {
            wrong_id: "wrong-1",
            question_id: "q-1",
            stem_preview: "关于循环的错题",
            type_label: "单选题",
            error_cause_label: "概念理解",
            wrong_count: 2,
            last_wrong_at: "2026-12-30T08:00:00+00:00",
          },
        ],
      }),
    );
    const text = wrapper.text();
    expect(text).toContain("错题筛选");
    expect(text).toContain("关于循环的错题");
    expect(text).toContain("单选题");
    expect(text).toContain("概念理解");
    expect(text).toContain("错 2 次");
    expect(text).toContain("仅展示错题摘要与错因，不展示标准答案。");
    expect(wrapper.find('a[data-to="/wrong"]').exists()).toBe(true);
  });

  it("学情卡片展示近 7 天报告区块", () => {
    const wrapper = mountCard(
      record({
        type: "learning_state",
        sections: ["report"],
        report: {
          days: 7,
          today_answered: 4,
          streak_days: 3,
          practice_days: 8,
          total_answered: 20,
          overall_correct_rate: 0.76,
          window_answered: 12,
          window_correct_rate: 0.75,
          wrong_digestion: { active: 2, mastered: 1, removed: 0, total: 3, rate: 0.333 },
        },
      }),
    );
    const tiles = wrapper.findAll(".assistant-stat");
    expect(tiles).toHaveLength(4);
    const tileText = (index: number) => tiles[index]!.text().replace(/\s+/g, " ");
    expect(tileText(0)).toContain("今日已练");
    expect(tileText(0)).toContain("4 题");
    expect(tileText(1)).toContain("连续打卡");
    expect(tileText(1)).toContain("3 天");
    expect(tileText(2)).toContain("近 7 天正确率");
    expect(tileText(2)).toContain("75%");
    expect(tiles[2]!.find(".assistant-stat__bar i").attributes("style")).toContain(
      "width: 75%",
    );
    expect(tileText(3)).toContain("累计正确率");
    expect(tileText(3)).toContain("76%");
    expect(wrapper.find('a[data-to="/mastery"]').exists()).toBe(true);
    expect(wrapper.find('a[data-to="/wrong"]').exists()).toBe(false);
  });
});
