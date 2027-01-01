import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as exercisesApi from "@/api/exercises";
import * as tutorApi from "@/api/tutor";
import type { TutorState } from "@/api/tutor";
import * as exportsApi from "@/api/workbookExports";
import { ApiError } from "@/api/http";
import { usePetStore } from "@/stores/pagePet";
import { DEFAULT_PREFERENCES, useUserSettingsStore } from "@/stores/userSettings";
import ExerciseResultView from "./ExerciseResultView.vue";

const pushMock = vi.hoisted(() => vi.fn());

vi.mock("@/api/exercises", () => ({
  getExerciseResult: vi.fn(),
}));

vi.mock("@/api/workbookExports", () => ({
  createWorkbookExport: vi.fn(),
}));

vi.mock("@/api/tutor", () => ({
  getQuestionTutor: vi.fn(),
  requestQuestionHint: vi.fn(),
  askQuestionTutor: vi.fn(),
}));

vi.mock("vue-router", () => ({
  useRoute: () => ({ params: { id: "exercise-1" } }),
  useRouter: () => ({ push: pushMock }),
}));

describe("练习结果诊断展示", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python" },
      correct_count: 0,
      total: 1,
      started_at: "2026-12-15T08:00:00Z",
      submitted_at: "2026-12-15T08:01:00Z",
      mastery_changes: [],
      items: [
        {
          item_id: "item-1",
          question_id: "question-1",
          seq: 1,
          type: "single_choice",
          stem: "break 的作用是什么？",
          options: [
            { key: "A", text: "结束循环" },
            { key: "B", text: "跳过本次循环" },
          ],
          submitted_answer: {
            keys: ["B"],
            judge_value: null,
            blanks: [],
            text: null,
          },
          is_correct: false,
          score: 0,
          correct_answer: { correct_keys: ["A"] },
          analysis: "break 结束循环。",
          error_cause_hint: "概念理解",
          duration_ms: 1000,
          attribution: {
            version: 1,
            conclusion: "self_weak",
            suspect_kp_id: null,
            current_kp_id: "point-current",
            bloom_level: "understand",
            thresholds: { intervention: 0.6, attribution: 0.4 },
            reason: "当前掌握度需要干预，应优先补当前考点。",
            computed_at: "2026-12-15T08:01:00+00:00",
            evidence: [
              {
                kp_id: "point-current",
                kp_name: "循环应用",
                role: "current",
                bloom_level: "understand",
                mastery: 0.28,
                mastery_degraded: false,
                recent_accuracy: 0.4,
                recent_sample_count: 5,
                relation_strength: null,
              },
            ],
          },
        },
      ],
    });
    vi.mocked(exportsApi.createWorkbookExport).mockResolvedValue({
      workbook_id: "workbook-1",
      task_id: "task-1",
    });
  });

  it("提交后的结果项展示诊断结论和证据入口", async () => {
    const wrapper = mount(ExerciseResultView, {
      global: {
        stubs: {
          RouterLink: { template: "<a><slot /></a>" },
        },
      },
    });
    await flushPromises();

    expect(wrapper.text()).toContain("当前考点薄弱");
    expect(wrapper.text()).toContain("干预阈值 60%");
    expect(wrapper.text()).toContain("归因阈值 40%");
    expect(
      wrapper
        .find(".question-feedback__toggle")
        .attributes("aria-controls")
        ?.startsWith("question-feedback-panel-question-1-"),
    ).toBe(true);
  });

  it("结果页默认仅勾选 PDF 并在成功后跳转导出记录", async () => {
    const wrapper = mount(ExerciseResultView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();
    const word = wrapper.find('input[name="result_export_docx"]');
    const pdf = wrapper.find('input[name="result_export_pdf"]');
    const markdown = wrapper.find('input[name="result_export_markdown"]');
    expect((word.element as HTMLInputElement).checked).toBe(false);
    expect((pdf.element as HTMLInputElement).checked).toBe(true);
    expect((markdown.element as HTMLInputElement).checked).toBe(false);
    const button = () =>
      wrapper.findAll("button").find((item) => item.text().startsWith("导出练习册"))!;
    await button().trigger("click");
    await flushPromises();
    expect(exportsApi.createWorkbookExport).toHaveBeenCalledWith(
      "exercise",
      "exercise-1",
      ["pdf"],
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
    expect(pushMock).toHaveBeenCalledWith("/workbooks");

    await pdf.setValue(false);
    expect(wrapper.text()).toContain("请至少选择一种导出格式。");
    expect(button().attributes("disabled")).toBeDefined();

    await markdown.setValue(true);
    await button().trigger("click");
    await flushPromises();
    expect(exportsApi.createWorkbookExport).toHaveBeenCalledWith(
      "exercise",
      "exercise-1",
      ["markdown"],
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
  });

  it("结果页导出失败时展示错误并复用幂等键", async () => {
    vi.mocked(exportsApi.createWorkbookExport)
      .mockRejectedValueOnce(new ApiError(409, "EXPORT_ACTIVE_EXISTS", "已有进行中的导出任务"))
      .mockResolvedValueOnce({ workbook_id: "workbook-1", task_id: "task-1" });
    const wrapper = mount(ExerciseResultView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();
    const button = () =>
      wrapper.findAll("button").find((item) => item.text().startsWith("导出练习册"))!;
    await button().trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("已有进行中的导出任务");
    expect(pushMock).not.toHaveBeenCalled();
    await button().trigger("click");
    await flushPromises();
    const firstKey = vi.mocked(exportsApi.createWorkbookExport).mock.calls[0]?.[3];
    const secondKey = vi.mocked(exportsApi.createWorkbookExport).mock.calls[1]?.[3];
    expect(secondKey).toBe(firstKey);
    expect(pushMock).toHaveBeenCalledWith("/workbooks");
  });
});

describe("练习结果页题内提示入口", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python" },
      correct_count: 1,
      total: 1,
      started_at: "2026-12-25T08:00:00Z",
      submitted_at: "2026-12-25T08:01:00Z",
      mastery_changes: [],
      items: [
        {
          item_id: "item-1",
          question_id: "question-1",
          seq: 1,
          type: "single_choice",
          stem: "break 的作用是什么？",
          options: [],
          submitted_answer: {
            keys: ["A"],
            judge_value: null,
            blanks: [],
            text: null,
          },
          is_correct: true,
          score: 5,
          correct_answer: { correct_keys: ["A"] },
          analysis: "break 结束循环。",
          error_cause_hint: "",
          duration_ms: 1000,
          attribution: null,
        },
      ],
    });
    const state: TutorState = {
      exercise_id: "exercise-1",
      question_id: "question-1",
      mode: "explain",
      mode_label: "完整讲解",
      unlocked_level: 0,
      max_level: 3,
      next_hint_level: null,
      can_request_hint: false,
      can_request_explain: true,
      hints: [],
      explain: null,
      followups: [],
      followup_used: 0,
      followup_limit: 5,
      usage: { used: 0, limit: 10, remaining: 10 },
      can_ask: false,
      ai_notice: "内容由 AI 生成，仅用于学习参考。",
    };
    vi.mocked(tutorApi.getQuestionTutor).mockResolvedValue(state);
  });

  it("每个结果题卡挂载已提交模式的题内提示并传入题目 ID", async () => {
    const wrapper = mount(ExerciseResultView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();

    const toggles = wrapper.findAll(".question-tutor__toggle");
    expect(toggles).toHaveLength(1);
    expect(toggles[0]!.attributes("aria-expanded")).toBe("false");
    await toggles[0]!.trigger("click");
    await flushPromises();

    expect(tutorApi.getQuestionTutor).toHaveBeenCalledWith(
      "exercise-1",
      "question-1",
    );
    const panel = wrapper.find(".question-tutor__panel").text();
    expect(panel).toContain("完整讲解（已提交）");
    expect(panel).toContain("查看完整讲解");
    wrapper.unmount();
  });

  it("未提交（409）时给出原因说明并可重试恢复", async () => {
    vi.mocked(exercisesApi.getExerciseResult)
      .mockRejectedValueOnce(
        new ApiError(409, "EXERCISE_NOT_SUBMITTED", "练习尚未提交"),
      )
      .mockResolvedValueOnce({
        exercise_id: "exercise-1",
        subject: { id: "subject-1", code: "python", name: "Python" },
        correct_count: 1,
        total: 1,
        started_at: "2026-12-15T08:00:00Z",
        submitted_at: "2026-12-15T08:01:00Z",
        mastery_changes: [],
        items: [],
      });

    const wrapper = mount(ExerciseResultView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();

    const alert = wrapper.find(".result-error-card");
    expect(alert.attributes("role")).toBe("alert");
    expect(alert.text()).toContain("结果加载失败");
    expect(alert.text()).toContain("请先完成作答并提交整卷");
    expect(alert.find("a").text()).toBe("返回练习记录");

    const retry = alert.findAll("button").find((button) => button.text() === "重试");
    expect(retry).toBeTruthy();
    await retry!.trigger("click");
    await flushPromises();

    expect(exercisesApi.getExerciseResult).toHaveBeenCalledTimes(2);
    expect(wrapper.find(".result-error-card").exists()).toBe(false);
    expect(wrapper.find(".result-summary").exists()).toBe(true);
    wrapper.unmount();
  });
});

describe("练习结果页掌握度标签", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("掌握度变化使用中文认知层次标签", async () => {
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python" },
      correct_count: 1,
      total: 1,
      started_at: "2026-12-15T08:00:00Z",
      submitted_at: "2026-12-15T08:01:00Z",
      mastery_changes: [
        {
          knowledge_point_id: "point-1",
          knowledge_point_code: "loops.break",
          knowledge_point_name: "break 语句",
          bloom_level: "understand",
          before_value: 0.3,
          after_value: 0.6,
          window_rate: 0.7,
        },
      ],
      items: [],
    } as never);
    const wrapper = mount(ExerciseResultView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();
    const changes = wrapper.find(".mastery-changes").text();
    expect(changes).toContain("break 语句");
    expect(changes).toContain("理解");
    expect(changes).not.toContain("understand");
    wrapper.unmount();
  });

  it("掌握度增量为 0 时显示灰色持平和 is-neutral，不按负面着色", async () => {
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python" },
      correct_count: 1,
      total: 1,
      started_at: "2026-12-15T08:00:00Z",
      submitted_at: "2026-12-15T08:01:00Z",
      mastery_changes: [
        {
          knowledge_point_id: "point-1",
          knowledge_point_code: "loops.break",
          knowledge_point_name: "break 语句",
          bloom_level: "understand",
          before_value: 0.11,
          after_value: 0.11,
          window_rate: 0.5,
        },
      ],
      items: [],
    } as never);
    const wrapper = mount(ExerciseResultView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();
    const delta = wrapper.find(".mastery-changes__delta");
    expect(delta.text()).toBe("持平");
    expect(delta.classes()).toContain("is-neutral");
    expect(delta.classes()).not.toContain("is-negative");
    const levelDelta = wrapper.find(".mastery-changes__detail em");
    expect(levelDelta.text()).toBe("持平");
    expect(levelDelta.classes()).toContain("is-neutral");
    wrapper.unmount();
  });
});


describe("练习结果页导出默认格式不受用户偏好影响", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    setActivePinia(createPinia());
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python" },
      correct_count: 1,
      total: 1,
      started_at: "2026-12-25T08:00:00Z",
      submitted_at: "2026-12-25T08:01:00Z",
      mastery_changes: [],
      items: [
        {
          item_id: "item-1",
          question_id: "question-1",
          seq: 1,
          type: "single_choice",
          stem: "break 的作用是什么？",
          options: [],
          submitted_answer: {
            keys: ["A"],
            judge_value: null,
            blanks: [],
            text: null,
          },
          is_correct: true,
          score: 5,
          correct_answer: { correct_keys: ["A"] },
          analysis: "break 结束循环。",
          error_cause_hint: "",
          duration_ms: 1000,
          attribution: null,
        },
      ],
    });
    vi.mocked(exportsApi.createWorkbookExport).mockResolvedValue({
      workbook_id: "workbook-1",
      task_id: "task-1",
    });
    const store = useUserSettingsStore();
    store.settings = {
      account: { login: "student@example.com", role: "student" },
      profile: {
        nickname: null,
        display_name: "student",
        gender: "unspecified",
        age: null,
        email: null,
        student_no: null,
      },
      preferences: {
        ...DEFAULT_PREFERENCES,
      },
      deletion: null,
    };
    store.loaded = true;
  });

  it("始终默认仅勾选 PDF 且不读取用户偏好", async () => {
    const wrapper = mount(ExerciseResultView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();
    const word = wrapper.find('input[name="result_export_docx"]');
    const pdf = wrapper.find('input[name="result_export_pdf"]');
    const markdown = wrapper.find('input[name="result_export_markdown"]');
    expect((word.element as HTMLInputElement).checked).toBe(false);
    expect((pdf.element as HTMLInputElement).checked).toBe(true);
    expect((markdown.element as HTMLInputElement).checked).toBe(false);
    const button = wrapper
      .findAll("button")
      .find((item) => item.text().startsWith("导出练习册"))!;
    await button.trigger("click");
    await flushPromises();
    expect(exportsApi.createWorkbookExport).toHaveBeenCalledWith(
      "exercise",
      "exercise-1",
      ["pdf"],
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
    wrapper.unmount();
  });
});


describe("练习结果参考评分口径", () => {
  it("展示 0—5 分、≥3 分达标与要点命中口径说明", async () => {
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python" },
      correct_count: 0,
      total: 1,
      started_at: "2026-12-15T08:00:00Z",
      submitted_at: "2026-12-15T08:01:00Z",
      mastery_changes: [],
      items: [
        {
          item_id: "item-short",
          question_id: "question-short",
          seq: 1,
          type: "short_answer",
          stem: "说明 break 与 continue 的区别。",
          options: [],
          submitted_answer: {
            keys: [],
            judge_value: null,
            blanks: [],
            text: "break 结束整个循环，continue 跳过本次循环。",
          },
          is_correct: false,
          score: 0.5,
          correct_answer: {
            reference_points: ["break 结束整个循环"],
            reference_answer: "break 结束整个循环。",
          },
          analysis: "",
          error_cause_hint: "",
          duration_ms: 1000,
          attribution: null,
          reference_grade: {
            status: "completed",
            score: 4,
            max_score: 5,
            pass_score: 3,
            points: [{ text: "break 结束整个循环", hit: true, similarity: 0.91 }],
            reason: "要点覆盖较完整。",
            error: null,
            ai_notice: "AI 参考评分，非教师评分",
          },
        },
      ],
    });
    const wrapper = mount(ExerciseResultView, {
      global: {
        stubs: { RouterLink: { template: "<a><slot /></a>" } },
      },
    });
    await flushPromises();

    const detail = wrapper.find(".reference-grade-detail");
    expect(detail.text()).toContain("AI 参考评分，非教师评分；代码编写题不执行代码。");
    expect(detail.text()).toContain(
      "评分口径：0—5 分，≥3 分视为达标；要点按语义相似度判定是否命中，仅作改进参考。",
    );
    expect(detail.text()).toContain("参考达标（≥3 分）");
    expect(detail.text()).toContain("评分理由：要点覆盖较完整。");
    wrapper.unmount();
  });
});

describe("结果页紧凑列表与掌握度聚合", () => {
  it("同一考点多次变化聚合为一行，逐题默认收起并支持只看错题与全部展开", async () => {
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python" },
      correct_count: 1,
      total: 2,
      started_at: "2026-12-15T08:00:00Z",
      submitted_at: "2026-12-15T08:01:00Z",
      mastery_changes: [
        {
          knowledge_point_id: "point-1",
          knowledge_point_code: "loops.for",
          knowledge_point_name: "for 循环",
          bloom_level: "understand",
          before_value: 0.4,
          after_value: 0.66,
          window_rate: 0.7,
        },
        {
          knowledge_point_id: "point-1",
          knowledge_point_code: "loops.for",
          knowledge_point_name: "for 循环",
          bloom_level: "apply",
          before_value: 0.3,
          after_value: 0.42,
          window_rate: 0.6,
        },
      ],
      items: [
        {
          item_id: "item-1",
          question_id: "question-1",
          seq: 1,
          type: "single_choice",
          stem: "以下代码输出什么？",
          options: [],
          submitted_answer: { keys: ["A"] },
          correct_answer: { keys: ["B"] },
          is_correct: false,
          score: 0,
          duration_ms: 12000,
          analysis: "解析一",
          error_cause_hint: "概念不清",
        },
        {
          item_id: "item-2",
          question_id: "question-2",
          seq: 2,
          type: "single_choice",
          stem: "第二个问题？",
          options: [],
          submitted_answer: { keys: ["A"] },
          correct_answer: { keys: ["A"] },
          is_correct: true,
          score: 1,
          duration_ms: 8000,
          analysis: "解析二",
          error_cause_hint: null,
        },
      ],
    } as never);
    const wrapper = mount(ExerciseResultView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();

    // 同一考点两条层次变化聚合为一行，层次明细收进 details。
    const rows = wrapper.findAll(".mastery-changes__list > li");
    expect(rows).toHaveLength(1);
    expect(rows[0]!.text()).toContain("for 循环");
    expect(rows[0]!.text()).toContain("理解");
    expect(rows[0]!.text()).toContain("应用");
    expect(wrapper.find(".mastery-changes__delta").text()).toBe("+19%");

    // 逐题默认收起，仅显示摘要行；可切换只看错题与展开全部。
    expect(wrapper.findAll(".result-item")).toHaveLength(2);
    const bodies = wrapper.findAll(".result-item__body");
    expect(bodies[0]!.attributes("style") ?? "").toContain("display: none");
    expect(wrapper.find(".result-item__snippet").text()).toContain("以下代码输出什么");

    await wrapper.find(".result-only-wrong input").setValue(true);
    await flushPromises();
    expect(wrapper.findAll(".result-item")).toHaveLength(1);
    expect(wrapper.find(".result-item__seq").text()).toContain("第 1 题");

    await wrapper.find(".result-only-wrong input").setValue(false);
    await flushPromises();
    expect(wrapper.findAll(".result-item__body")[0]!.attributes("style") ?? "").toContain("display: none");
    await wrapper.find(".result-toggle-all").trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".result-item__body")[0]!.attributes("style") ?? "").not.toContain("display: none");
    expect(wrapper.find(".result-toggle-all").text()).toBe("收起全部");
    await wrapper.find(".result-item__toggle").trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".result-item__body")[0]!.attributes("style") ?? "").toContain("display: none");
    wrapper.unmount();
  });
});


describe("结果页问页页上下文", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
  });

  it("根据真实结果生成“推荐下一步”提示词，离开页面清空", async () => {
    vi.mocked(exercisesApi.getExerciseResult).mockResolvedValue({
      exercise_id: "exercise-1",
      subject: { id: "subject-1", code: "python", name: "Python" },
      correct_count: 1,
      total: 2,
      started_at: "2026-12-15T08:00:00Z",
      submitted_at: "2026-12-15T08:01:00Z",
      mastery_changes: [
        {
          knowledge_point_id: "point-1",
          knowledge_point_code: "loops.break",
          knowledge_point_name: "break 语句",
          bloom_level: "understand",
          before_value: 0.52,
          after_value: 0.64,
          window_rate: 1,
        },
      ],
      items: [
        {
          item_id: "item-1",
          question_id: "question-1",
          seq: 1,
          type: "single_choice",
          stem: "break 的作用是什么？",
          options: [{ key: "A", text: "结束循环" }],
          submitted_answer: { keys: ["A"], judge_value: null, blanks: [], text: null },
          is_correct: true,
          score: 1,
          correct_answer: { correct_keys: ["A"] },
          analysis: "break 结束循环。",
          error_cause_hint: "",
          duration_ms: 1000,
          attribution: null,
        },
        {
          item_id: "item-2",
          question_id: "question-2",
          seq: 2,
          type: "single_choice",
          stem: "continue 的作用是什么？",
          options: [{ key: "A", text: "跳过本次循环" }],
          submitted_answer: { keys: ["B"], judge_value: null, blanks: [], text: null },
          is_correct: false,
          score: 0,
          correct_answer: { correct_keys: ["A"] },
          analysis: "continue 跳过本次循环。",
          error_cause_hint: "",
          duration_ms: 1000,
          attribution: null,
        },
      ],
    } as never);
    const wrapper = mount(ExerciseResultView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await flushPromises();
    const pet = usePetStore();
    expect(pet.askContext?.label).toBe("根据这次结果推荐下一步");
    expect(pet.askContext?.prompt).toContain("答对 1 / 2 题");
    expect(pet.askContext?.prompt).toContain("continue 的作用是什么？");
    expect(pet.askContext?.prompt).toContain("break 语句 52%→64%");
    wrapper.unmount();
    expect(pet.askContext).toBeNull();
  });
});
