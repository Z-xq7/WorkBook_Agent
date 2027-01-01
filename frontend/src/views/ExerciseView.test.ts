import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as exercisesApi from "@/api/exercises";
import * as generationApi from "@/api/generation";
import type { ExerciseDetail, WorkbookInfo } from "@/api/generation";
import { ApiError } from "@/api/http";
import * as tutorApi from "@/api/tutor";
import type { TutorState } from "@/api/tutor";
import * as workbooksApi from "@/api/workbooks";
import { useExerciseStore } from "@/stores/exercise";
import QuestionTutor from "@/components/QuestionTutor.vue";
import { usePetStore } from "@/stores/pagePet";
import { useWorkspaceLayoutStore } from "@/stores/workspaceLayout";
import ExerciseView from "./ExerciseView.vue";

vi.mock("@/api/generation", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/generation")>();
  return {
    ...original,
    getExercise: vi.fn(),
    getGenerationTask: vi.fn(),
    cancelGenerationTask: vi.fn(),
  };
});

vi.mock("@/api/exercises", () => ({
  abandonExercise: vi.fn(),
  checkExerciseItem: vi.fn(),
  getExerciseResult: vi.fn(),
  saveDraft: vi.fn(),
  setExerciseMode: vi.fn(),
  submitExercise: vi.fn(),
}));

vi.mock("@/api/workbooks", () => ({
  createWorkbookSupplement: vi.fn(),
}));

vi.mock("@/api/tutor", () => ({
  getQuestionTutor: vi.fn(),
  requestQuestionHint: vi.fn(),
  askQuestionTutor: vi.fn(),
}));

vi.mock("vue-router", () => ({
  useRoute: () => ({ params: { id: "exercise-1" } }),
  useRouter: () => ({ replace: vi.fn() }),
}));

const detail: ExerciseDetail = {
  id: "exercise-1",
  subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
  source: "generation",
  status: "ongoing",
  total_count: 2,
  started_at: "2026-12-23T00:00:00Z",
  submitted_at: null,
  items: [
    {
      id: "item-code",
      seq: 1,
      question_id: "question-code",
      type: "code_fill",
      stem: "补全代码使循环提前结束：____",
      options: [],
      difficulty: "basic",
      bloom_level: "apply",
      knowledge_point_codes: ["loops.break"],
      primary_knowledge_point_code: "loops.break",
      disclaimer: "AI 生成，仅供练习参考",
      blank_count: 2,
      draft_answer: null,
    },
    {
      id: "item-fill",
      seq: 2,
      question_id: "question-fill",
      type: "fill_blank",
      stem: "输出结果是____",
      options: [],
      difficulty: "basic",
      bloom_level: "understand",
      knowledge_point_codes: ["loops.break"],
      primary_knowledge_point_code: "loops.break",
      disclaimer: "AI 生成，仅供练习参考",
      blank_count: 1,
      draft_answer: null,
    },
  ],
};

async function mountView() {
  const wrapper = mount(ExerciseView, {
    global: {
      stubs: {
        RouterLink: { template: "<a><slot /></a>" },
      },
    },
  });
  await flushPromises();
  return wrapper;
}

describe("练习作答页多题型展示", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(generationApi.getExercise).mockResolvedValue(detail);
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
  });

  it("shows Chinese type labels and code_fill multi-line monospace inputs", async () => {
    const wrapper = await mountView();

    expect(wrapper.text()).toContain("1 / 2 · 代码填空题");
    expect(
      wrapper
        .find(".question-feedback__toggle")
        .attributes("aria-controls")
        ?.startsWith("question-feedback-panel-question-code-"),
    ).toBe(true);
    const textareas = wrapper.findAll("textarea.exercise-code-input");
    expect(textareas).toHaveLength(2);
    expect(wrapper.find('input[aria-label="第 1 空"]').exists()).toBe(false);

    await textareas[0]!.setValue("break");
    const store = useExerciseStore();
    expect(store.answers["item-code"]?.blanks).toEqual(["break", ""]);
    wrapper.unmount();
  });

  it("keeps fill_blank single-line inputs and Chinese labels", async () => {
    const wrapper = await mountView();
    await wrapper.findAll("button").find((button) => button.text() === "下一题")!.trigger("click");
    await flushPromises();

    expect(wrapper.text()).toContain("2 / 2 · 填空题");
    expect(
      wrapper
        .find(".question-feedback__toggle")
        .attributes("aria-controls")
        ?.startsWith("question-feedback-panel-question-fill-"),
    ).toBe(true);
    expect(wrapper.findAll("textarea")).toHaveLength(0);
    const input = wrapper.find('input[aria-label="第 1 空"]');
    expect(input.exists()).toBe(true);

    await input.setValue("4");
    const store = useExerciseStore();
    expect(store.answers["item-fill"]?.blanks).toEqual(["4"]);
    wrapper.unmount();
  });

  it("does not show a source tag when paper_source is absent", async () => {
    const wrapper = await mountView();

    expect(wrapper.find(".exercise-source-tag").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("预置题");
    expect(wrapper.text()).not.toContain("个人薄弱题");
  });

  it("shows preset and personal weak source tags only for matching items", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...detail,
      source: "preset_paper",
      total_count: 3,
      items: [
        { ...detail.items[0]!, paper_source: "preset" },
        { ...detail.items[1]!, paper_source: "personal_weak" },
        {
          ...detail.items[0]!,
          id: "item-other",
          seq: 3,
          question_id: "question-other",
          paper_source: "other",
        },
      ],
    });
    const wrapper = await mountView();

    expect(wrapper.find(".exercise-source-tag").text()).toBe("预置题");
    await wrapper.findAll("button").find((button) => button.text() === "下一题")!.trigger("click");
    await flushPromises();
    expect(wrapper.find(".exercise-source-tag").text()).toBe("个人薄弱题");
    await wrapper.findAll("button").find((button) => button.text() === "下一题")!.trigger("click");
    await flushPromises();
    expect(wrapper.find(".exercise-source-tag").exists()).toBe(false);
    wrapper.unmount();
  });

  it("进度条按真实练习来源显示中文类型而非一律预置练习", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...detail,
      source: "workbook",
    });
    const wrapper = await mountView();
    expect(wrapper.text()).toContain("自动组卷");
    expect(wrapper.text()).not.toContain("预置练习");
    wrapper.unmount();
  });

  it("考试模式下列计时器汇总草稿已记录用时，刷新后不会归零", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...detail,
      mode: "exam",
      items: [
        { ...detail.items[0]!, duration_ms: 65000 },
        { ...detail.items[1]!, duration_ms: 12000 },
      ],
    });
    const wrapper = await mountView();
    expect(wrapper.text()).toContain("用时 01:17");
    wrapper.unmount();
  });

  it("练习模式隐藏用时，考试模式保留", async () => {
    const practice = await mountView();
    expect(practice.text()).not.toContain("用时");
    practice.unmount();

    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...detail,
      mode: "exam",
    });
    const exam = await mountView();
    expect(exam.text()).toContain("用时");
    exam.unmount();
  });
});

function makeWorkbookDetail(
  overrides: Partial<ExerciseDetail> = {},
  workbook: Partial<WorkbookInfo> = {},
): ExerciseDetail {
  return {
    ...detail,
    source: "workbook",
    total_count: 4,
    item_count: 2,
    workbook: {
      target_count: 4,
      shortfall: 2,
      active_supplement: null,
      last_supplement: null,
      ...workbook,
    },
    ...overrides,
  };
}

const activeSupplement = {
  task_id: "task-1",
  status: "pending",
  requested: 2,
  succeeded: 0,
  failed: 0,
  error_code: null,
  error_message: null,
};

describe("作答页题量缺口与一键补题", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
  });

  it("非 workbook 练习不展示题量缺口区", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue(detail);
    const wrapper = await mountView();

    expect(wrapper.find(".workbook-gap-banner").exists()).toBe(false);
    wrapper.unmount();
  });

  it("展示目标与缺口，启动补题后显示进度并禁用提交与放弃", async () => {
    const base = makeWorkbookDetail();
    const active = makeWorkbookDetail({}, { active_supplement: activeSupplement });
    vi.mocked(generationApi.getExercise)
      .mockResolvedValueOnce(base)
      .mockResolvedValueOnce(active);
    vi.mocked(workbooksApi.createWorkbookSupplement).mockResolvedValue({
      task_id: "task-1",
      exercise_id: "exercise-1",
      requested_count: 2,
      status: "pending",
      queued: false,
      queue_position: null,
      knowledge_points: [
        {
          knowledge_point_id: "kp-1",
          kp_code: "loops.break",
          kp_name: "break 语句",
          count: 2,
        },
      ],
      difficulty: "basic",
      question_counts: { single_choice: 1, multiple_choice: 1 },
    });
    const wrapper = await mountView();
    const banner = wrapper.find(".workbook-gap-banner");
    expect(banner.text()).toContain("当前练习册目标 4 题，已有 2 题，还差 2 题");
    const start = wrapper
      .findAll("button")
      .find((button) => button.text() === "一键补题（补 2 题）");
    expect(start).toBeDefined();

    await start!.trigger("click");
    await flushPromises();

    expect(workbooksApi.createWorkbookSupplement).toHaveBeenCalledWith(
      "exercise-1",
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
    expect(generationApi.getExercise).toHaveBeenCalledTimes(2);
    expect(wrapper.find(".workbook-gap-banner").text()).toContain(
      "正在补题：已生成 0/2 题…",
    );
    expect(
      wrapper
        .findAll("button")
        .find((button) => button.text() === "取消补题"),
    ).toBeDefined();
    expect(
      wrapper
        .findAll("button")
        .find((button) => button.text() === "提交整卷")!
        .attributes("disabled"),
    ).toBeDefined();
    expect(
      wrapper
        .findAll("button")
        .find((button) => button.text() === "放弃练习")!
        .attributes("disabled"),
    ).toBeDefined();
    expect(wrapper.text()).toContain(
      "补题进行中，完成或取消补题后可提交 / 放弃。",
    );
    wrapper.unmount();
  });

  it("无缺口且无补题活动时完全不渲染缺口横幅", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue(
      makeWorkbookDetail(
        { total_count: 2, item_count: 2 },
        { target_count: 2, shortfall: 0 },
      ),
    );
    const wrapper = await mountView();

    expect(wrapper.find(".workbook-gap-banner").exists()).toBe(false);
    expect(
      wrapper
        .findAll("button")
        .some((button) => button.text().startsWith("一键补题")),
    ).toBe(false);
    wrapper.unmount();
  });

  it("补题启动失败提示错误并在重试时复用同一幂等键", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue(makeWorkbookDetail());
    vi.mocked(workbooksApi.createWorkbookSupplement).mockRejectedValue(
      new ApiError(500, "INTERNAL_ERROR", "启动补题失败，请稍后重试"),
    );
    const wrapper = await mountView();
    const findStart = () =>
      wrapper
        .findAll("button")
        .find((button) => button.text() === "一键补题（补 2 题）")!;

    await findStart().trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "启动补题失败，请稍后重试",
    );
    await findStart().trigger("click");
    await flushPromises();

    const calls = vi.mocked(workbooksApi.createWorkbookSupplement).mock.calls;
    expect(calls).toHaveLength(2);
    expect(calls[1]![1]).toBe(calls[0]![1]);
    wrapper.unmount();
  });

  it("取消补题显示保留提示并恢复提交与放弃按钮", async () => {
    const active = makeWorkbookDetail({}, { active_supplement: activeSupplement });
    const afterCancel = makeWorkbookDetail(
      { item_count: 3 },
      {
        shortfall: 1,
        last_supplement: {
          task_id: "task-1",
          status: "cancelled",
          requested: 2,
          succeeded: 1,
          failed: 1,
          error_code: null,
          error_message: "补题已取消",
        },
      },
    );
    vi.mocked(generationApi.getExercise)
      .mockResolvedValueOnce(active)
      .mockResolvedValueOnce(afterCancel);
    vi.mocked(generationApi.cancelGenerationTask).mockResolvedValue({} as never);
    const wrapper = await mountView();

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "取消补题")!
      .trigger("click");
    await flushPromises();

    expect(generationApi.cancelGenerationTask).toHaveBeenCalledWith("task-1");
    expect(wrapper.find(".workbook-gap-banner").text()).toContain(
      "已取消补题，已生成的题目保留。",
    );
    expect(
      wrapper
        .findAll("button")
        .find((button) => button.text() === "提交整卷")!
        .attributes("disabled"),
    ).toBeUndefined();
    expect(
      wrapper
        .findAll("button")
        .find((button) => button.text() === "放弃练习")!
        .attributes("disabled"),
    ).toBeUndefined();
    wrapper.unmount();
  });

  it("上次补题部分成功时展示错误文案", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue(
      makeWorkbookDetail(
        {},
        {
          last_supplement: {
            task_id: "task-old",
            status: "partially_succeeded",
            requested: 4,
            succeeded: 3,
            failed: 1,
            error_code: null,
            error_message: "成功 3/4 题，其余题目未通过质量校验",
          },
        },
      ),
    );
    const wrapper = await mountView();

    const text = wrapper.find(".workbook-gap-banner").text();
    expect(text).toContain("上次补题完成：成功 3 题，失败 1 题。");
    expect(text).toContain("成功 3/4 题，其余题目未通过质量校验");
    wrapper.unmount();
  });

  it("卸载作答页时停止补题轮询", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue(
      makeWorkbookDetail({}, { active_supplement: activeSupplement }),
    );
    const wrapper = await mountView();
    const store = useExerciseStore();
    const stop = vi.spyOn(store, "stopSupplementPolling");
    wrapper.unmount();
    expect(stop).toHaveBeenCalled();
  });

  it("上次补题取消时展示历史保留提示", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue(
      makeWorkbookDetail(
        {},
        {
          last_supplement: {
            task_id: "task-old",
            status: "cancelled",
            requested: 2,
            succeeded: 1,
            failed: 1,
            error_code: null,
            error_message: "补题已取消",
          },
        },
      ),
    );
    const wrapper = await mountView();

    expect(wrapper.find(".workbook-gap-banner").text()).toContain(
      "上次补题已取消，已生成的题目保留。",
    );
    wrapper.unmount();
  });
});

function tutorState(questionId: string): TutorState {
  return {
    exercise_id: "exercise-1",
    question_id: questionId,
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
  };
}

describe("练习作答页题内提示入口", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(generationApi.getExercise).mockResolvedValue(detail);
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
    vi.mocked(tutorApi.getQuestionTutor).mockImplementation(
      async (_exerciseId, questionId) => tutorState(questionId),
    );
  });

  it("当前题卡挂载题内提示，切换题目后组件重置并加载对应题目", async () => {
    const wrapper = await mountView();

    const toggle = () => wrapper.find(".question-tutor__toggle");
    expect(toggle().attributes("aria-expanded")).toBe("false");
    await toggle().trigger("click");
    await flushPromises();
    expect(tutorApi.getQuestionTutor).toHaveBeenLastCalledWith(
      "exercise-1",
      "question-code",
    );
    expect(wrapper.find(".question-tutor__panel").text()).toContain(
      "未提交练习仅提供渐进提示，不展示答案与解析。",
    );

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "下一题")!
      .trigger("click");
    await flushPromises();
    expect(toggle().attributes("aria-expanded")).toBe("false");

    await toggle().trigger("click");
    await flushPromises();
    expect(tutorApi.getQuestionTutor).toHaveBeenLastCalledWith(
      "exercise-1",
      "question-fill",
    );
    wrapper.unmount();
  });
});

const subjectiveDetail: ExerciseDetail = {
  ...detail,
  total_count: 2,
  items: [
    {
      ...detail.items[0]!,
      id: "item-short",
      seq: 1,
      question_id: "question-short",
      type: "short_answer",
      stem: "说明 break 与 continue 的区别。",
      options: [],
      blank_count: 1,
    },
    {
      ...detail.items[1]!,
      id: "item-coding",
      seq: 2,
      question_id: "question-coding",
      type: "coding",
      stem: "编写函数 sum_even，返回列表中所有偶数之和。",
      options: [],
      blank_count: 1,
    },
  ],
};

describe("练习作答页参考评分题输入", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(generationApi.getExercise).mockResolvedValue(subjectiveDetail);
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
  });

  it("简答题输入计入已作答并随草稿保存", async () => {
    vi.useFakeTimers();
    const wrapper = await mountView();
    try {
      const store = useExerciseStore();
      const fieldset = wrapper.find("fieldset.exercise-subjective");
      expect(fieldset.exists()).toBe(true);
      expect(fieldset.text()).toContain("提交后由 AI 参考评分（0—5 分，≥3 分达标），非教师评分；评分按折算权重计入掌握度，可在个人设置关闭。");
      const textarea = wrapper.find('textarea.exercise-text-answer[aria-label="简答题作答"]');
      expect(textarea.exists()).toBe(true);
      expect(store.answeredCount).toBe(0);

      await textarea.setValue("break 结束整个循环，continue 跳过本次循环剩余语句。");
      expect(store.answeredCount).toBe(1);
      expect(wrapper.text()).toContain("已答 1 题");

      await vi.advanceTimersByTimeAsync(500);
      await flushPromises();
      expect(exercisesApi.saveDraft).toHaveBeenCalledWith(
        "exercise-1",
        expect.objectContaining({
          item_id: "item-short",
          answer: expect.objectContaining({
            text: "break 结束整个循环，continue 跳过本次循环剩余语句。",
          }),
        }),
      );
    } finally {
      wrapper.unmount();
      vi.useRealTimers();
    }
  });

  it("纯空白简答内容不计入已作答", async () => {
    const wrapper = await mountView();
    try {
      const store = useExerciseStore();
      const textarea = wrapper.find('textarea.exercise-text-answer[aria-label="简答题作答"]');
      await textarea.setValue("   \n  ");
      expect(store.answeredCount).toBe(0);
      expect(wrapper.text()).toContain("已答 0 题");
    } finally {
      wrapper.unmount();
    }
  });

  it("代码编写题使用多行代码输入并明确不执行代码", async () => {
    const wrapper = await mountView();
    try {
      const store = useExerciseStore();
      const nextButton = wrapper
        .findAll("button")
        .find((button) => button.text() === "下一题")!;
      await nextButton.trigger("click");
      await flushPromises();

      expect(wrapper.text()).toContain("代码编写题不执行代码；提交后由 AI 参考评分（0—5 分，≥3 分达标）");
      const editor = wrapper.find('textarea.exercise-code-editor[aria-label="代码编写题作答"]');
      expect(editor.exists()).toBe(true);
      expect(editor.attributes("spellcheck")).toBe("false");
      expect(editor.classes()).toContain("exercise-code-editor");

      await editor.setValue("def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)");
      expect(store.answeredCount).toBe(1);
      expect(store.currentItem?.type).toBe("coding");
    } finally {
      wrapper.unmount();
    }
  });
});

describe("作答页提交与放弃确认弹窗", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(generationApi.getExercise).mockResolvedValue(detail);
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
  });

  it("提交整卷有未答题时弹窗列出题号，取消不提交，确认后才提交", async () => {
    vi.mocked(exercisesApi.submitExercise).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
      correct_count: 0,
      total: 2,
      started_at: "2026-12-23T00:00:00Z",
      submitted_at: "2026-12-23T00:10:00Z",
      items: [],
    });
    const wrapper = await mountView();
    const submitButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "提交整卷")!;
    await submitButton.trigger("click");
    await flushPromises();

    const dialog = document.body.querySelector(".confirm-dialog")!;
    expect(dialog.textContent).toContain("仍有题目未作答");
    expect(dialog.textContent).toContain(
      "第 1、2 题尚未作答，提交后未作答题目按答错计分。",
    );
    const buttons = Array.from(dialog.querySelectorAll("button"));
    expect(buttons.map((button) => button.textContent?.trim())).toEqual([
      "继续作答",
      "仍要提交",
    ]);
    buttons[0]!.click();
    await flushPromises();
    expect(exercisesApi.submitExercise).not.toHaveBeenCalled();
    expect(document.body.querySelector(".confirm-dialog")).toBeNull();

    await submitButton.trigger("click");
    await flushPromises();
    (
      document.body.querySelectorAll(
        ".confirm-dialog button",
      )[1] as HTMLButtonElement
    ).click();
    await flushPromises();
    expect(exercisesApi.submitExercise).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  it("全部作答后直接提交不弹确认", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...detail,
      items: detail.items.map((item) => ({
        ...item,
        draft_answer: { keys: ["A"], judge_value: null, blanks: ["x"], text: null },
      })),
    });
    vi.mocked(exercisesApi.submitExercise).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
      correct_count: 2,
      total: 2,
      started_at: "2026-12-23T00:00:00Z",
      submitted_at: "2026-12-23T00:10:00Z",
      items: [],
    });
    const wrapper = await mountView();
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "提交整卷")!
      .trigger("click");
    await flushPromises();
    expect(document.body.querySelector(".confirm-dialog")).toBeNull();
    expect(exercisesApi.submitExercise).toHaveBeenCalledTimes(1);
    expect(usePetStore().lastEvent).toEqual({
      type: "exercise-submitted",
      correct: 2,
      total: 2,
      masteryUps: [],
      hintedSolved: false,
    });
    expect(usePetStore().examQuiet).toBe(false);
    wrapper.unmount();
  });

  it("放弃练习弹出危险确认弹窗，取消不调用接口", async () => {
    vi.mocked(exercisesApi.abandonExercise).mockResolvedValue(detail);
    const wrapper = await mountView();
    const abandonButton = wrapper
      .findAll("button")
      .find((button) => button.text() === "放弃练习")!;
    await abandonButton.trigger("click");
    await flushPromises();

    const dialog = document.body.querySelector(".confirm-dialog")!;
    expect(dialog.textContent).toContain("放弃本次练习？");
    expect(dialog.textContent).toContain("放弃后本次练习不计分，且无法恢复。");
    const buttons = Array.from(dialog.querySelectorAll("button"));
    expect(buttons.map((button) => button.textContent?.trim())).toEqual([
      "继续练习",
      "放弃练习",
    ]);
    expect(buttons[1]!.className).toContain("confirm-dialog__confirm--danger");
    buttons[0]!.click();
    await flushPromises();
    expect(exercisesApi.abandonExercise).not.toHaveBeenCalled();

    await abandonButton.trigger("click");
    await flushPromises();
    (
      document.body.querySelectorAll(
        ".confirm-dialog button",
      )[1] as HTMLButtonElement
    ).click();
    await flushPromises();
    expect(exercisesApi.abandonExercise).toHaveBeenCalledWith("exercise-1");
    wrapper.unmount();
  });
});

const checkResultBase = {
  is_correct: true,
  score: 1,
  submitted_answer: {
    keys: [],
    judge_value: null,
    blanks: ["break", "continue"],
    text: null,
  },
  correct_answer: { blank_answers: [["break"], ["continue"]] },
  analysis: "break 会立即结束当前循环。",
  error_cause_hint: "概念理解",
  duration_ms: 1200,
  attribution: null,
};

describe("练习模式单题判定", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...detail,
      mode: "practice",
      items: detail.items.map((item) => ({ ...item })),
    });
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
  });

  it("默认练习模式，未作答禁用提交本题，判定后展示解析并锁定控件", async () => {
    vi.mocked(exercisesApi.checkExerciseItem).mockResolvedValue({
      item_id: "item-code",
      ...checkResultBase,
    });
    const wrapper = await mountView();

    const switches = wrapper.findAll(".exercise-mode-switch button");
    expect(switches).toHaveLength(2);
    expect(switches[0]!.text()).toBe("练习模式");
    expect(switches[0]!.attributes("aria-pressed")).toBe("true");
    expect(switches[1]!.attributes("aria-pressed")).toBe("false");

    const checkButton = wrapper.find('[data-testid="check-current"]');
    expect(checkButton.exists()).toBe(true);
    expect(checkButton.text()).toBe("提交本题");
    expect(checkButton.attributes("disabled")).toBeDefined();

    const inputs = wrapper.findAll("textarea.exercise-code-input");
    await inputs[0]!.setValue("break");
    await inputs[1]!.setValue("continue");
    expect(wrapper.find('[data-testid="check-current"]').attributes("disabled")).toBeUndefined();

    await wrapper.find('[data-testid="check-current"]').trigger("click");
    await flushPromises();

    expect(exercisesApi.checkExerciseItem).toHaveBeenCalledWith(
      "exercise-1",
      "item-code",
      expect.objectContaining({
        answer: expect.objectContaining({ blanks: ["break", "continue"] }),
      }),
    );
    const result = wrapper.find(".exercise-check-result");
    expect(result.exists()).toBe(true);
    expect(result.classes()).toContain("exercise-check-result--correct");
    expect(result.text()).toContain("回答正确");
    expect(result.text()).toContain("你的答案");
    expect(result.text()).toContain("break、continue");
    expect(result.text()).toContain("正确答案");
    expect(result.text()).toContain("break；continue");
    expect(result.text()).toContain("查看解析");
    expect(result.find("details").attributes("open")).toBeUndefined();

    expect(
      wrapper.findAll("textarea.exercise-code-input")[0]!.attributes("disabled"),
    ).toBeDefined();
    expect(wrapper.find('[data-testid="check-current"]').exists()).toBe(false);
    const abandon = wrapper
      .findAll("button")
      .find((button) => button.text() === "放弃练习")!;
    expect(abandon.attributes("disabled")).toBeDefined();
    expect(wrapper.text()).toContain("已有单题判定记录，提交整卷后才能结束本次练习。");
    expect(usePetStore().lastEvent).toEqual({
      type: "answer",
      correct: true,
      streak: 1,
      hinted: false,
    });
    wrapper.unmount();
  });

  it("答错时展示回答错误并默认展开解析与错因提示", async () => {
    vi.mocked(exercisesApi.checkExerciseItem).mockResolvedValue({
      item_id: "item-code",
      ...checkResultBase,
      is_correct: false,
      score: 0,
      submitted_answer: {
        keys: [],
        judge_value: null,
        blanks: ["continue", "break"],
        text: null,
      },
      analysis: "break 会立即结束当前循环。",
    });
    const wrapper = await mountView();
    const inputs = wrapper.findAll("textarea.exercise-code-input");
    await inputs[0]!.setValue("continue");
    await inputs[1]!.setValue("break");
    await wrapper.find('[data-testid="check-current"]').trigger("click");
    await flushPromises();

    const result = wrapper.find(".exercise-check-result");
    expect(result.classes()).toContain("exercise-check-result--wrong");
    expect(result.text()).toContain("回答错误");
    expect(result.find("details").attributes("open")).toBeDefined();
    expect(result.text()).toContain("break 会立即结束当前循环。");
    expect(result.text()).toContain("错因提示：概念理解");
    expect(usePetStore().lastEvent).toEqual({
      type: "answer",
      correct: false,
      streak: 0,
      hinted: false,
    });
    wrapper.unmount();
  });

  it("主动使用提示后判定答对会标记 hinted，并提供“让页页提示这道题”上下文", async () => {
    vi.mocked(exercisesApi.checkExerciseItem).mockResolvedValue({
      item_id: "item-code",
      ...checkResultBase,
    });
    const wrapper = await mountView();
    const pet = usePetStore();
    await flushPromises();

    expect(pet.askContext?.label).toBe("让页页提示这道题");
    expect(pet.askContext?.prompt).toContain("请先不要直接给答案");
    expect(pet.askContext?.prompt).toContain("题型：");
    expect(pet.askContext?.prompt).toContain("题目：");

    const tutor = wrapper.findComponent(QuestionTutor);
    expect(tutor.exists()).toBe(true);
    tutor.vm.$emit("hintUsed");
    const inputs = wrapper.findAll("textarea.exercise-code-input");
    await inputs[0]!.setValue("break");
    await inputs[1]!.setValue("continue");
    await wrapper.vm.$nextTick();
    expect(pet.askContext?.prompt).toContain("我的作答：");
    await wrapper.find('[data-testid="check-current"]').trigger("click");
    await flushPromises();
    expect(pet.lastEvent).toEqual({
      type: "answer",
      correct: true,
      streak: 1,
      hinted: true,
    });

    wrapper.unmount();
    expect(pet.askContext).toBeNull();
  });

  it("切换考试模式调用接口并隐藏提交本题", async () => {
    vi.mocked(exercisesApi.setExerciseMode).mockResolvedValue({
      exercise_id: "exercise-1",
      mode: "exam",
    });
    const wrapper = await mountView();
    const store = useExerciseStore();
    const examButton = wrapper.findAll(".exercise-mode-switch button")[1]!;
    await examButton.trigger("click");
    await flushPromises();

    expect(exercisesApi.setExerciseMode).toHaveBeenCalledWith("exercise-1", "exam");
    expect(store.detail?.mode).toBe("exam");
    expect(wrapper.find('[data-testid="check-current"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="submit-exercise"]').classes()).toContain(
      "primary-action",
    );
    // 考试进行中让页页保持安静，离开作答页后恢复。
    expect(usePetStore().examQuiet).toBe(true);
    wrapper.unmount();
    expect(usePetStore().examQuiet).toBe(false);
  });

  it("主观题在练习模式下也不显示提交本题", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...subjectiveDetail,
      mode: "practice",
    });
    const wrapper = await mountView();
    expect(wrapper.find('[data-testid="check-current"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="submit-exercise"]').classes()).toContain(
      "primary-action",
    );
    wrapper.unmount();
  });

  it("刷新后已判定题恢复判定结果并保持锁定", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...detail,
      mode: "practice",
      items: [
        {
          ...detail.items[0]!,
          draft_answer: {
            keys: [],
            judge_value: null,
            blanks: ["break", "continue"],
            text: null,
          },
          is_correct: true,
          check_result: checkResultBase,
        },
        detail.items[1]!,
      ],
    });
    const wrapper = await mountView();

    const result = wrapper.find(".exercise-check-result");
    expect(result.exists()).toBe(true);
    expect(result.text()).toContain("回答正确");
    expect(result.text()).toContain("break、continue");
    expect(wrapper.find('[data-testid="check-current"]').exists()).toBe(false);
    expect(
      wrapper.findAll("textarea.exercise-code-input")[0]!.attributes("disabled"),
    ).toBeDefined();
    wrapper.unmount();
  });
});

describe("作答选项判定状态", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
  });

  it("未判分使用钴蓝选中态，判分后正确项变绿、误选项变红", async () => {
    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...detail,
      mode: "practice",
      total_count: 1,
      items: [
        {
          ...detail.items[1]!,
          id: "item-choice",
          type: "single_choice",
          stem: "下列哪个是循环关键字？",
          options: [
            { key: "A", text: "loop" },
            { key: "B", text: "for" },
          ],
          blank_count: 0,
        },
      ],
    });
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
    vi.mocked(exercisesApi.checkExerciseItem).mockResolvedValue({
      item_id: "item-choice",
      ...checkResultBase,
      is_correct: false,
      score: 0,
      submitted_answer: {
        keys: ["A"],
        judge_value: null,
        blanks: [],
        text: null,
      },
      correct_answer: { correct_keys: ["B"] },
    });

    const wrapper = await mountView();
    const options = () => wrapper.findAll(".exercise-option");
    await options()[0]!.get("input").setValue(true);
    expect(options()[0]!.classes()).toContain("selected");
    expect(options()[0]!.classes()).not.toContain(
      "exercise-option--wrong",
    );
    expect(options()[0]!.find(".exercise-option__state").exists()).toBe(true);

    await wrapper.find('[data-testid="check-current"]').trigger("click");
    await flushPromises();

    expect(options()[0]!.classes()).toContain("exercise-option--wrong");
    expect(options()[0]!.classes()).not.toContain("selected");
    expect(options()[0]!.find(".exercise-option__state").classes()).toContain(
      "exercise-option__state--wrong",
    );
    expect(options()[1]!.classes()).toContain("exercise-option--correct");
    expect(options()[1]!.classes()).not.toContain("selected");
    expect(options()[1]!.find(".exercise-option__state").classes()).toContain(
      "exercise-option__state--correct",
    );
    expect(options()[1]!.find(".exercise-option__state").exists()).toBe(true);
    expect(wrapper.findAll(".exercise-numbers button")[0]!.attributes("title")).toBe(
      "第 2 题，当前题，已作答",
    );
    wrapper.unmount();
  });
});


describe("作答页专注模式与辅助面板页签", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(generationApi.getExercise).mockResolvedValue(detail);
    vi.mocked(exercisesApi.saveDraft).mockResolvedValue({} as never);
    vi.mocked(tutorApi.getQuestionTutor).mockImplementation(
      async (_exerciseId, questionId) => tutorState(questionId),
    );
  });

  it("进入专注后使用紧凑任务栏并隐藏旧标题与进度卡，退出后恢复", async () => {
    const wrapper = await mountView();
    const layout = useWorkspaceLayoutStore();
    expect(wrapper.find(".exercise-focus-bar").exists()).toBe(false);
    expect(wrapper.find(".exercise-progress-strip").exists()).toBe(true);

    await wrapper.find(".exercise-focus-enter").trigger("click");
    expect(layout.focusMode).toBe(true);
    const bar = wrapper.find(".exercise-focus-bar");
    expect(bar.exists()).toBe(true);
    expect(bar.text()).toContain("返回练习记录");
    expect(bar.text()).toContain("Python 程序设计 · 智能生成练习");
    expect(bar.text()).toContain("第 1 题 / 共 2 题");
    // 默认练习模式不显示计时，避免额外压力。
    expect(bar.text()).not.toContain("用时");
    expect(bar.find(".exercise-mode-switch").exists()).toBe(true);
    expect(wrapper.find(".workspace-title-row").exists()).toBe(false);
    expect(wrapper.find(".exercise-progress-strip").exists()).toBe(false);
    expect(wrapper.findAll(".exercise-mode-switch")).toHaveLength(1);

    await bar.find(".exercise-focus-exit").trigger("click");
    expect(layout.focusMode).toBe(false);
    expect(wrapper.find(".exercise-focus-bar").exists()).toBe(false);
    expect(wrapper.find(".workspace-title-row").exists()).toBe(true);
    wrapper.unmount();
  });

  it("进度轴练习模式不出现计时时钟，考试模式计时位于题目进度与模式切换之间", async () => {
    const practice = await mountView();
    const practiceStrip = practice.find(".exercise-progress-strip");
    expect(practiceStrip.exists()).toBe(true);
    expect(practiceStrip.find(".exercise-progress-strip__timer").exists()).toBe(false);
    expect(practiceStrip.findAll("svg")).toHaveLength(0);
    expect(practiceStrip.text()).not.toContain("用时");
    practice.unmount();

    vi.mocked(generationApi.getExercise).mockResolvedValue({
      ...detail,
      mode: "exam",
    });
    const exam = await mountView();
    const strip = exam.find(".exercise-progress-strip");
    const timer = strip.find(".exercise-progress-strip__timer");
    expect(timer.exists()).toBe(true);
    expect(timer.find("svg").exists()).toBe(true);
    expect(timer.text()).toContain("用时");
    const classes = Array.from(strip.element.children).map((node) =>
      node instanceof HTMLElement ? node.className : "",
    );
    const progressIndex = classes.findIndex((name) => name.includes("exercise-progress-strip__progress"));
    const timerIndex = classes.findIndex((name) => name.includes("exercise-progress-strip__timer"));
    const switchIndex = classes.findIndex((name) => name.includes("exercise-mode-switch"));
    expect(progressIndex).toBeGreaterThanOrEqual(0);
    expect(timerIndex).toBe(progressIndex + 1);
    expect(switchIndex).toBe(timerIndex + 1);
    exam.unmount();
  });

  it("右侧面板通过答题卡/提示/反馈页签切换，切换提示自动展开", async () => {
    const wrapper = await mountView();
    expect(wrapper.find("#exercise-aux-tab-card").attributes("aria-selected")).toBe("true");
    expect(wrapper.find("#exercise-aux-panel-card").isVisible()).toBe(true);
    expect(wrapper.find(".question-tutor__toggle").attributes("aria-expanded")).toBe("false");

    await wrapper.find("#exercise-aux-tab-tutor").trigger("click");
    await flushPromises();
    expect(wrapper.find("#exercise-aux-tab-tutor").attributes("aria-selected")).toBe("true");
    expect(wrapper.find("#exercise-aux-panel-tutor").isVisible()).toBe(true);
    expect(wrapper.find(".question-tutor__toggle").attributes("aria-expanded")).toBe("true");
    expect(tutorApi.getQuestionTutor).toHaveBeenCalledWith("exercise-1", "question-code");
    expect(wrapper.find(".question-tutor__panel").exists()).toBe(true);

    await wrapper.find("#exercise-aux-tab-feedback").trigger("click");
    expect(wrapper.find("#exercise-aux-panel-feedback").isVisible()).toBe(true);
    expect(wrapper.find(".question-feedback__toggle").attributes("aria-expanded")).toBe("true");
    wrapper.unmount();
  });

  it("底部操作区独立成吸底栏且保留提交本题与整卷按钮", async () => {
    const wrapper = await mountView();
    const bar = wrapper.find(".exercise-controls--sticky");
    expect(bar.exists()).toBe(true);
    expect(bar.text()).toContain("上一题");
    expect(bar.text()).toContain("下一题");
    expect(bar.find('[data-testid="submit-exercise"]').exists()).toBe(true);
    expect(wrapper.find(".exercise-question__card .exercise-controls").exists()).toBe(false);
    wrapper.unmount();
  });
});
