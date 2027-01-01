import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import * as tutorApi from "@/api/tutor";
import type {
  TutorAskResult,
  TutorHintResult,
  TutorState,
} from "@/api/tutor";
import QuestionTutor from "./QuestionTutor.vue";

vi.mock("@/api/tutor", () => ({
  getQuestionTutor: vi.fn(),
  requestQuestionHint: vi.fn(),
  askQuestionTutor: vi.fn(),
}));

function baseState(overrides: Partial<TutorState> = {}): TutorState {
  return {
    exercise_id: "exercise-1",
    question_id: "question-1",
    mode: "hint",
    mode_label: "渐进提示",
    unlocked_level: 0,
    max_level: 3,
    next_hint_level: 1,
    can_request_hint: true,
    can_request_explain: false,
    hints: [],
    explain: null,
    followups: [],
    followup_used: 0,
    followup_limit: 5,
    usage: { used: 0, limit: 10, remaining: 10 },
    can_ask: false,
    ai_notice: "内容由 AI 生成，仅用于学习参考。",
    ...overrides,
  };
}

function hintResult(
  level: number,
  levelName: string,
  content: string,
  usage: { used: number; limit: number; remaining: number },
): TutorHintResult {
  return {
    exercise_id: "exercise-1",
    question_id: "question-1",
    mode: "hint",
    kind: "hint",
    level,
    level_name: levelName,
    content,
    cached: false,
    evidence: [],
    usage,
    followup: { used: 0, limit: 5, remaining: 5 },
    ai_notice: "内容由 AI 生成，仅用于学习参考。",
  };
}

function askResult(
  turn: number,
  content: string,
  used: number,
): TutorAskResult {
  return {
    exercise_id: "exercise-1",
    question_id: "question-1",
    mode: "hint",
    turn,
    content,
    cached: false,
    evidence: [],
    usage: { used: turn, limit: 10, remaining: 10 - turn },
    followup: { used, limit: 5, remaining: 5 - used },
    ai_notice: "内容由 AI 生成，仅用于学习参考。",
  };
}

function mountTutor() {
  return mount(QuestionTutor, {
    props: { exerciseId: "exercise-1", questionId: "question-1" },
    global: {
      stubs: {
        RouterLink: {
          props: ["to"],
          template: "<a :data-to='to'><slot /></a>",
        },
      },
    },
  });
}

async function expandAndLoad(state: TutorState) {
  vi.mocked(tutorApi.getQuestionTutor).mockResolvedValue(state);
  const wrapper = mountTutor();
  await wrapper.find(".question-tutor__toggle").trigger("click");
  await flushPromises();
  return wrapper;
}

function findButton(wrapper: ReturnType<typeof mountTutor>, label: string) {
  const button = wrapper
    .findAll("button")
    .find((item) => item.text().trim() === label);
  if (!button) throw new Error(`未找到按钮：${label}`);
  return button;
}

describe("题内提示与追问组件", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("默认折叠，首次展开才加载状态并展示模式、次数与 AI 说明", async () => {
    let resolveLoad: ((value: TutorState) => void) | undefined;
    vi.mocked(tutorApi.getQuestionTutor).mockReturnValue(
      new Promise<TutorState>((resolve) => {
        resolveLoad = resolve;
      }),
    );
    const wrapper = mountTutor();

    expect(tutorApi.getQuestionTutor).not.toHaveBeenCalled();
    const toggle = wrapper.find(".question-tutor__toggle");
    expect(toggle.attributes("aria-expanded")).toBe("false");
    expect(toggle.text()).toContain("题内提示与追问");

    await toggle.trigger("click");
    expect(toggle.attributes("aria-expanded")).toBe("true");
    expect(wrapper.text()).toContain("正在加载题内提示…");
    expect(tutorApi.getQuestionTutor).toHaveBeenCalledWith(
      "exercise-1",
      "question-1",
    );

    resolveLoad?.(baseState());
    await flushPromises();
    const text = wrapper.text();
    expect(text).toContain("渐进提示（未提交）");
    expect(text).toContain("本次练习提示与追问剩余 10/10 次");
    expect(text).toContain("内容由 AI 生成，仅用于学习参考。");
    expect(text).toContain("未提交练习仅提供渐进提示，不展示答案与解析。");
    for (const forbidden of ["余额", "免费", "付费", "元", "cost"]) {
      expect(text).not.toContain(forbidden);
    }
    wrapper.unmount();
  });

  it("加载失败展示错误并可重试", async () => {
    vi.mocked(tutorApi.getQuestionTutor)
      .mockRejectedValueOnce(
        new ApiError(404, "TUTOR_QUESTION_NOT_FOUND", "题目不存在"),
      )
      .mockResolvedValueOnce(baseState());
    const wrapper = mountTutor();
    await wrapper.find(".question-tutor__toggle").trigger("click");
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain("题目不存在");
    await findButton(wrapper, "重试").trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.text()).toContain("渐进提示（未提交）");
    wrapper.unmount();
  });

  it("逐级解锁 L1/L2/L3 提示并展示证据与全部解锁状态", async () => {
    vi.mocked(tutorApi.requestQuestionHint)
      .mockResolvedValueOnce(
        hintResult(1, "方向引导", "先想想考查哪个知识点", {
          used: 1,
          limit: 10,
          remaining: 9,
        }),
      )
      .mockResolvedValueOnce(
        hintResult(2, "关键步骤", "先圈画条件再逐项判断", {
          used: 2,
          limit: 10,
          remaining: 8,
        }),
      )
      .mockResolvedValueOnce(
        hintResult(3, "具体线索", "注意边界条件", {
          used: 3,
          limit: 10,
          remaining: 7,
        }),
      );
    const wrapper = await expandAndLoad(baseState());

    await findButton(wrapper, "获取 L1 提示").trigger("click");
    await flushPromises();
    expect(tutorApi.requestQuestionHint).toHaveBeenCalledWith(
      "question-1",
      "exercise-1",
      1,
    );
    expect(wrapper.text()).toContain("L1 方向引导");
    expect(wrapper.text()).toContain("先想想考查哪个知识点");
    expect(wrapper.text()).toContain("本次练习提示与追问剩余 9/10 次");

    await findButton(wrapper, "继续获取 L2 提示").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("L2 关键步骤");
    expect(wrapper.text()).toContain("先圈画条件再逐项判断");

    await findButton(wrapper, "继续获取 L3 提示").trigger("click");
    await flushPromises();
    expect(wrapper.text()).toContain("L3 具体线索");
    expect(wrapper.text()).toContain("该题三级提示已全部解锁。");
    expect(wrapper.text()).not.toContain("继续获取");
    wrapper.unmount();
  });

  it("状态中的已解锁提示展示缓存标签与参考依据", async () => {
    const wrapper = await expandAndLoad(
      baseState({
        unlocked_level: 1,
        next_hint_level: 2,
        hints: [
          {
            level: 1,
            level_name: "方向引导",
            content: "已解锁的方向提示",
            evidence: [
              {
                document_title: "循环结构讲义",
                page: 3,
                snippet: "for 循环按顺序遍历可迭代对象",
              },
            ],
            cached: true,
            created_at: "2026-12-25T05:00:00Z",
          },
        ],
      }),
    );

    expect(wrapper.text()).toContain("缓存");
    expect(wrapper.find(".question-tutor__evidence summary").text()).toContain(
      "查看参考依据（1）",
    );
    expect(wrapper.text()).toContain("循环结构讲义");
    expect(wrapper.text()).toContain("for 循环按顺序遍历可迭代对象");
    wrapper.unmount();
  });

  it("已提交模式展示完整讲解按钮并在生成后显示正文", async () => {
    vi.mocked(tutorApi.requestQuestionHint).mockResolvedValue({
      exercise_id: "exercise-1",
      question_id: "question-1",
      mode: "explain",
      kind: "explain",
      level: 1,
      level_name: "完整讲解",
      content: "【参考答案】A。break 结束循环。",
      cached: false,
      evidence: [
        {
          document_title: "循环结构讲义",
          page: 2,
          snippet: "break 立即终止循环",
        },
      ],
      usage: { used: 1, limit: 10, remaining: 9 },
      followup: { used: 0, limit: 5, remaining: 5 },
      ai_notice: "内容由 AI 生成，仅用于学习参考。",
    });
    const wrapper = await expandAndLoad(
      baseState({
        mode: "explain",
        mode_label: "完整讲解",
        next_hint_level: null,
        can_request_hint: false,
        can_request_explain: true,
      }),
    );

    expect(wrapper.text()).toContain("完整讲解（已提交）");
    expect(wrapper.text()).not.toContain(
      "未提交练习仅提供渐进提示，不展示答案与解析。",
    );
    await findButton(wrapper, "查看完整讲解").trigger("click");
    await flushPromises();

    expect(tutorApi.requestQuestionHint).toHaveBeenCalledWith(
      "question-1",
      "exercise-1",
      undefined,
    );
    expect(wrapper.text()).toContain("【参考答案】A。break 结束循环。");
    expect(wrapper.text()).toContain("本次练习提示与追问剩余 9/10 次");
    expect(wrapper.text()).not.toContain("查看完整讲解");
    wrapper.unmount();
  });

  it("追问未解锁时提示先查看，可追问后支持回车发送并排除输入法组合态", async () => {
    const locked = await expandAndLoad(baseState());
    expect(locked.text()).toContain("先查看提示或完整讲解后再追问");
    expect(
      (locked.find('input[aria-label="追问内容"]').element as HTMLInputElement)
        .disabled,
    ).toBe(true);
    locked.unmount();

    vi.mocked(tutorApi.askQuestionTutor).mockResolvedValue(
      askResult(1, "先看循环变量的取值范围", 1),
    );
    const wrapper = await expandAndLoad(
      baseState({
        unlocked_level: 1,
        next_hint_level: 2,
        hints: [
          {
            level: 1,
            level_name: "方向引导",
            content: "先想想考查哪个知识点",
            evidence: [],
            cached: true,
            created_at: "2026-12-25T05:00:00Z",
          },
        ],
        can_ask: true,
      }),
    );
    const input = wrapper.find('input[aria-label="追问内容"]');

    await input.trigger("keydown", { key: "Enter" });
    expect(wrapper.text()).toContain("请输入追问内容");
    expect(tutorApi.askQuestionTutor).not.toHaveBeenCalled();

    await input.setValue("这一步为什么");
    await input.trigger("compositionstart");
    await input.trigger("keydown", { key: "Enter" });
    expect(tutorApi.askQuestionTutor).not.toHaveBeenCalled();

    await input.trigger("compositionend");
    await input.trigger("keydown", { key: "Enter" });
    await flushPromises();

    expect(tutorApi.askQuestionTutor).toHaveBeenCalledWith(
      "question-1",
      "exercise-1",
      "这一步为什么",
    );
    expect(wrapper.text()).toContain("问：这一步为什么");
    expect(wrapper.text()).toContain("答：先看循环变量的取值范围");
    expect(wrapper.text()).toContain("本题追问 1/5 轮");
    expect(wrapper.text()).toContain("本次练习提示与追问剩余 9/10 次");
    expect((input.element as HTMLInputElement).value).toBe("");
    wrapper.unmount();
  });

  it("追问达到轮数上限后禁用输入并提示", async () => {
    const wrapper = await expandAndLoad(
      baseState({
        unlocked_level: 1,
        hints: [
          {
            level: 1,
            level_name: "方向引导",
            content: "提示",
            evidence: [],
            cached: true,
            created_at: "2026-12-25T05:00:00Z",
          },
        ],
        followups: [
          {
            turn: 1,
            mode: "hint",
            question: "举个例子",
            answer: "比如遍历列表",
            evidence: [],
            created_at: "2026-12-25T05:01:00Z",
          },
        ],
        followup_used: 5,
        followup_limit: 5,
        usage: { used: 9, limit: 10, remaining: 1 },
        can_ask: false,
      }),
    );

    expect(wrapper.text()).toContain("本题追问次数已用完（上限 5 轮）");
    expect(wrapper.text()).toContain("问：举个例子");
    expect(wrapper.text()).toContain("答：比如遍历列表");
    expect(
      (wrapper.find('input[aria-label="追问内容"]').element as HTMLInputElement)
        .disabled,
    ).toBe(true);
    expect(findButton(wrapper, "发送追问").attributes("disabled")).toBeDefined();
    wrapper.unmount();
  });

  it("次数用尽时禁用获取提示并显示提示", async () => {
    const wrapper = await expandAndLoad(
      baseState({
        can_request_hint: false,
        usage: { used: 10, limit: 10, remaining: 0 },
      }),
    );

    expect(wrapper.text()).toContain(
      "本次练习提示与追问次数已用完，无法继续获取提示或追问。",
    );
    expect(wrapper.text()).not.toContain("获取 L1 提示");
    wrapper.unmount();
  });

  it("保护阈值与模型不可用错误展示前往模型设置链接并保留已有内容", async () => {
    for (const [code, message] of [
      ["TUTOR_PROTECTION_LIMIT", "平台模型已达到本月保护阈值"],
      ["TUTOR_MODEL_UNAVAILABLE", "自定义模型不可用，请检查模型设置"],
    ] as const) {
      vi.mocked(tutorApi.requestQuestionHint).mockRejectedValueOnce(
        new ApiError(429, code, message),
      );
      const wrapper = await expandAndLoad(
        baseState({
          unlocked_level: 1,
          next_hint_level: 2,
          hints: [
            {
              level: 1,
              level_name: "方向引导",
              content: "保留的提示",
              evidence: [],
              cached: true,
              created_at: "2026-12-25T05:00:00Z",
            },
          ],
        }),
      );
      await wrapper.find('input[aria-label="追问内容"]').setValue("先别清空");
      await findButton(wrapper, "继续获取 L2 提示").trigger("click");
      await flushPromises();

      expect(wrapper.find('[role="alert"]').text()).toContain(message);
      expect(wrapper.text()).toContain("保留的提示");
      const link = wrapper.find('.question-tutor__settings-link');
      expect(link.exists()).toBe(true);
      expect(link.attributes("data-to")).toBe("/settings/model");
      expect(link.text()).toBe("前往模型设置");
      expect(
        (wrapper.find('input[aria-label="追问内容"]').element as HTMLInputElement)
          .value,
      ).toBe("先别清空");
      wrapper.unmount();
    }
  });

  it("普通业务错误不展示设置链接且保留追问输入", async () => {
    vi.mocked(tutorApi.askQuestionTutor).mockRejectedValueOnce(
      new ApiError(409, "TUTOR_BUSY", "正在生成上一条提示或追问，请稍候重试"),
    );
    const wrapper = await expandAndLoad(
      baseState({
        unlocked_level: 1,
        hints: [
          {
            level: 1,
            level_name: "方向引导",
            content: "提示",
            evidence: [],
            cached: true,
            created_at: "2026-12-25T05:00:00Z",
          },
        ],
        can_ask: true,
      }),
    );
    const input = wrapper.find('input[aria-label="追问内容"]');
    await input.setValue("再讲一遍");
    await findButton(wrapper, "发送追问").trigger("click");
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain(
      "正在生成上一条提示或追问",
    );
    expect(wrapper.find(".question-tutor__settings-link").exists()).toBe(false);
    expect((input.element as HTMLInputElement).value).toBe("再讲一遍");
    wrapper.unmount();
  });

  it("生成提示期间禁用按钮并显示生成中文案", async () => {
    let resolveHint: ((value: TutorHintResult) => void) | undefined;
    vi.mocked(tutorApi.requestQuestionHint).mockReturnValue(
      new Promise<TutorHintResult>((resolve) => {
        resolveHint = resolve;
      }),
    );
    const wrapper = await expandAndLoad(baseState());
    await findButton(wrapper, "获取 L1 提示").trigger("click");

    const pending = findButton(wrapper, "正在生成提示…");
    expect(pending.attributes("disabled")).toBeDefined();
    resolveHint?.(
      hintResult(1, "方向引导", "方向内容", {
        used: 1,
        limit: 10,
        remaining: 9,
      }),
    );
    await flushPromises();
    expect(wrapper.text()).toContain("L1 方向引导");
    wrapper.unmount();
  });
});

describe("题内提示与追问组件边界同步", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("折叠按钮与面板使用题目 ID 生成唯一无障碍关联", async () => {
    const wrapper = await expandAndLoad(baseState());
    const toggle = wrapper.find(".question-tutor__toggle");
    expect(toggle.attributes("aria-controls")).toBe(
      "question-tutor-panel-question-1",
    );
    expect(wrapper.find(".question-tutor__panel").attributes("id")).toBe(
      "question-tutor-panel-question-1",
    );
    wrapper.unmount();
  });

  it("已存在完整讲解时直接展示且不显示生成按钮", async () => {
    const wrapper = await expandAndLoad(
      baseState({
        mode: "explain",
        mode_label: "完整讲解",
        next_hint_level: null,
        can_request_hint: false,
        can_request_explain: false,
        explain: {
          content: "已生成的完整讲解正文",
          evidence: [],
          created_at: "2026-12-25T05:00:00Z",
        },
      }),
    );
    expect(wrapper.text()).toContain("已生成的完整讲解正文");
    expect(wrapper.text()).not.toContain("查看完整讲解");
    wrapper.unmount();
  });

  it("次数上限错误后同步服务端状态并禁用后续请求", async () => {
    vi.mocked(tutorApi.requestQuestionHint).mockRejectedValueOnce(
      new ApiError(429, "TUTOR_LIMIT_REACHED", "本次练习提示与追问次数已用完（上限 10 次）"),
    );
    vi.mocked(tutorApi.getQuestionTutor)
      .mockResolvedValueOnce(baseState())
      .mockResolvedValueOnce(
        baseState({
          can_request_hint: false,
          usage: { used: 10, limit: 10, remaining: 0 },
        }),
      );
    const wrapper = mountTutor();
    await wrapper.find(".question-tutor__toggle").trigger("click");
    await flushPromises();
    await findButton(wrapper, "获取 L1 提示").trigger("click");
    await flushPromises();

    expect(tutorApi.getQuestionTutor).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "本次练习提示与追问次数已用完（上限 10 次）",
    );
    expect(wrapper.text()).not.toContain("获取 L1 提示");
    expect(wrapper.text()).toContain(
      "本次练习提示与追问次数已用完，无法继续获取提示或追问。",
    );
    wrapper.unmount();
  });

  it("第 5 轮追问成功后动态禁用输入与按钮", async () => {
    vi.mocked(tutorApi.askQuestionTutor).mockResolvedValue({
      ...askResult(5, "最后一轮回答", 5),
      followup: { used: 5, limit: 5, remaining: 0 },
      usage: { used: 6, limit: 10, remaining: 4 },
    });
    const wrapper = await expandAndLoad(
      baseState({
        unlocked_level: 1,
        hints: [
          {
            level: 1,
            level_name: "方向引导",
            content: "提示",
            evidence: [],
            cached: true,
            created_at: "2026-12-25T05:00:00Z",
          },
        ],
        followups: [1, 2, 3, 4].map((turn) => ({
          turn,
          mode: "hint" as const,
          question: `追问 ${turn}`,
          answer: `回答 ${turn}`,
          evidence: [],
          created_at: "2026-12-25T05:01:00Z",
        })),
        followup_used: 4,
        followup_limit: 5,
        usage: { used: 5, limit: 10, remaining: 5 },
        can_ask: true,
      }),
    );
    const input = wrapper.find('input[aria-label="追问内容"]');
    await input.setValue("最后一个问题");
    await findButton(wrapper, "发送追问").trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("本题追问 5/5 轮");
    expect(wrapper.text()).toContain("本题追问次数已用完（上限 5 轮）");
    expect((input.element as HTMLInputElement).disabled).toBe(true);
    expect(findButton(wrapper, "发送追问").attributes("disabled")).toBeDefined();
    wrapper.unmount();
  });

  it("渐进提示正文按 Markdown 渲染", async () => {
    const wrapper = await expandAndLoad(
      baseState({
        unlocked_level: 1,
        next_hint_level: 2,
        mode: "hint",
        mode_label: "渐进提示",
        hints: [
          {
            level: 1,
            level_name: "方向引导",
            content: "先看 **循环变量** 的初始值：`i = 0`",
            evidence: [],
            cached: false,
            created_at: "2026-12-31T05:00:00Z",
          },
        ],
        followup_used: 0,
        can_ask: true,
      }),
    );
    const hint = wrapper.find(".question-tutor__hint .assistant-md");
    expect(hint.find("strong").text()).toBe("循环变量");
    expect(hint.find("code").text()).toBe("i = 0");
    expect(wrapper.find(".question-tutor__hint").text()).not.toContain("**循环变量**");
    wrapper.unmount();
  });

  it("完整讲解与追问回答按 Markdown 渲染标题、加粗与代码块", async () => {
    const markdown =
      "## 正确结论\n\n**答案：B** 选项 `\"hello\"` 正确。\n\n```python\nx = 10\nprint(x)\n```";
    const wrapper = await expandAndLoad(
      baseState({
        mode: "explain",
        mode_label: "完整讲解",
        next_hint_level: null,
        can_request_hint: false,
        can_request_explain: false,
        explain: {
          content: markdown,
          evidence: [],
          created_at: "2026-12-31T05:00:00Z",
        },
        followups: [
          {
            turn: 1,
            mode: "explain",
            question: "为什么",
            answer: "**先看** `x` 的赋值",
            evidence: [],
            created_at: "2026-12-31T05:01:00Z",
          },
        ],
        followup_used: 1,
        can_ask: true,
      }),
    );
    const explain = wrapper.find(".question-tutor__explain .assistant-md");
    expect(explain.find("h2").text()).toBe("正确结论");
    expect(explain.find("strong").text()).toBe("答案：B");
    expect(explain.find("pre.md-code code").text()).toContain("print(x)");
    expect(explain.text()).not.toContain("## 正确结论");
    expect(explain.text()).not.toContain("**答案：B**");

    const answer = wrapper.find(".question-tutor__answer");
    expect(answer.find(".assistant-md strong").text()).toBe("先看");
    expect(answer.find(".assistant-md code").text()).toBe("x");
    expect(answer.text()).not.toContain("**先看**");
    expect(answer.find(".question-tutor__answer-label").text()).toBe("答：");
    wrapper.unmount();
  });
});


describe("题内提示使用通知", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("获取提示后通知外层已主动使用提示，且同一题只通知一次", async () => {
    vi.mocked(tutorApi.requestQuestionHint)
      .mockResolvedValueOnce(
        hintResult(1, "方向引导", "先想想考查哪个知识点", {
          used: 1,
          limit: 10,
          remaining: 9,
        }),
      )
      .mockResolvedValueOnce(
        hintResult(2, "关键步骤", "再判断循环条件", {
          used: 2,
          limit: 10,
          remaining: 8,
        }),
      );
    const wrapper = await expandAndLoad(baseState());
    expect(wrapper.emitted("hintUsed")).toBeUndefined();

    await findButton(wrapper, "获取 L1 提示").trigger("click");
    await flushPromises();
    expect(wrapper.emitted("hintUsed")).toHaveLength(1);

    await findButton(wrapper, "继续获取 L2 提示").trigger("click");
    await flushPromises();
    expect(wrapper.emitted("hintUsed")).toHaveLength(1);
    wrapper.unmount();
  });
});
