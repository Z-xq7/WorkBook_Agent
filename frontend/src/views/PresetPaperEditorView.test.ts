import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import type {
  AdminQuestionCandidate,
  AdminQuestionPage,
  PresetPaperAdminDetail,
  PresetValidationReport,
} from "@/api/presetPapers";

const routeState = vi.hoisted(() => ({
  params: {} as Record<string, string>,
}));
const replaceMock = vi.hoisted(() => vi.fn());
const pushMock = vi.hoisted(() => vi.fn());

vi.mock("vue-router", () => ({
  useRoute: () => routeState,
  useRouter: () => ({ replace: replaceMock, push: pushMock }),
}));

vi.mock("@/api/knowledge", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/knowledge")>();
  return { ...original, listTree: vi.fn() };
});

vi.mock("@/api/presetPapers", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/presetPapers")>();
  return {
    ...original,
    listAdminQuestions: vi.fn(),
    getAdminPresetPaper: vi.fn(),
    createAdminPresetPaper: vi.fn(),
    updateAdminPresetPaper: vi.fn(),
    validateAdminPresetPaper: vi.fn(),
    copyAdminPresetPaper: vi.fn(),
  };
});

import { listTree } from "@/api/knowledge";
import {
  copyAdminPresetPaper,
  createAdminPresetPaper,
  getAdminPresetPaper,
  listAdminQuestions,
  updateAdminPresetPaper,
  validateAdminPresetPaper,
} from "@/api/presetPapers";
import PresetPaperEditorView from "./PresetPaperEditorView.vue";

const RouterLinkStub = {
  props: ["to"],
  template:
    '<a :data-to="typeof to === \'string\' ? to : (to?.path ?? \'\')"><slot /></a>',
};

function makeTree() {
  return {
    subjects: [
      {
        id: "subject-1",
        code: "python",
        name: "Python 程序设计",
        description: null,
        sort_order: 0,
        is_active: true,
        chapters: [
          {
            id: "chapter-1",
            subject_id: "subject-1",
            code: "loops",
            name: "循环结构",
            description: null,
            sort_order: 0,
            is_active: true,
            knowledge_points: [
              {
                id: "kp-1",
                subject_id: "subject-1",
                chapter_id: "chapter-1",
                code: "loops.for",
                name: "for 循环",
                description: null,
                reference_difficulty: "basic" as const,
                bloom_levels: ["remember" as const, "understand" as const],
                sort_order: 0,
                is_active: true,
              },
              {
                id: "kp-2",
                subject_id: "subject-1",
                chapter_id: "chapter-1",
                code: "loops.while",
                name: "while 循环",
                description: null,
                reference_difficulty: "basic" as const,
                bloom_levels: ["understand" as const],
                sort_order: 1,
                is_active: true,
              },
            ],
          },
          {
            id: "chapter-2",
            subject_id: "subject-1",
            code: "functions",
            name: "函数",
            description: null,
            sort_order: 1,
            is_active: true,
            knowledge_points: [
              {
                id: "kp-3",
                subject_id: "subject-1",
                chapter_id: "chapter-2",
                code: "func.define",
                name: "函数定义",
                description: null,
                reference_difficulty: "basic" as const,
                bloom_levels: ["understand" as const],
                sort_order: 0,
                is_active: true,
              },
            ],
          },
          {
            id: "chapter-empty",
            subject_id: "subject-1",
            code: "empty",
            name: "空章节",
            description: null,
            sort_order: 2,
            is_active: true,
            knowledge_points: [],
          },
        ],
      },
      {
        id: "subject-off",
        code: "old",
        name: "停用课程",
        description: null,
        sort_order: 1,
        is_active: false,
        chapters: [],
      },
    ],
    relations: [],
  };
}

function makeCandidate(
  overrides: Partial<AdminQuestionCandidate> = {},
): AdminQuestionCandidate {
  return {
    question_id: "q-1",
    type: "single_choice",
    stem: "下列哪个是 for 循环关键字？",
    options: [
      { key: "A", text: "for" },
      { key: "B", text: "loop" },
    ],
    answer: { keys: ["A"] },
    analysis: "for 是循环关键字。",
    error_cause_hint: "混淆关键字。",
    difficulty: "basic",
    bloom_level: "remember",
    primary_knowledge_point: { id: "kp-1", code: "loops.for", name: "for 循环" },
    version: 2,
    quality_score: 4.5,
    created_at: "2026-12-20T08:00:00Z",
    ...overrides,
  };
}

function makeCandidatePage(
  items: AdminQuestionCandidate[] = [makeCandidate()],
  overrides: Partial<AdminQuestionPage> = {},
): AdminQuestionPage {
  return { items, total: items.length, page: 1, size: 10, ...overrides };
}

function makeReport(
  overrides: Partial<PresetValidationReport> = {},
): PresetValidationReport {
  return {
    passed: true,
    issues: [],
    checks: {
      count: { passed: true, actual: 2, target: 2 },
      coverage: {
        passed: true,
        rule: "kp_drill",
        covered_kp_ids: ["kp-1"],
        missing_kp_ids: [],
        hit_count: 2,
        required_hit_count: 2,
      },
      difficulty: {
        passed: true,
        target: { basic: 100, intermediate: 0, advanced: 0 },
        actual: { basic: 2, intermediate: 0, advanced: 0 },
        actual_ratio: { basic: 1, intermediate: 0, advanced: 0 },
        max_deviation: 0,
      },
      duplicates: { passed: true, pairs: [] },
      availability: { passed: true, issues: [] },
      scope: { passed: true, reason: null },
    },
    ...overrides,
  };
}

function makeDetail(
  overrides: Partial<PresetPaperAdminDetail> = {},
): PresetPaperAdminDetail {
  return {
    id: "paper-1",
    subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
    title: "循环结构专项",
    kind: "kp_drill",
    question_type: null,
    chapter: null,
    knowledge_point_ids: ["kp-1"],
    knowledge_points: [{ id: "kp-1", code: "loops.for", name: "for 循环" }],
    target_count: 5,
    difficulty_ratio: { basic: 100, intermediate: 0, advanced: 0 },
    dominant_difficulty: "basic",
    est_minutes: 10,
    intro: "覆盖循环基础",
    sort_no: 0,
    status: "draft",
    version: 3,
    last_validated_at: null,
    created_at: "2026-12-23T08:00:00Z",
    updated_at: "2026-12-23T08:00:00Z",
    items: [
      {
        seq: 1,
        question_id: "q-1",
        question_version: 2,
        add_way: "manual",
        type: "single_choice",
        stem: "下列哪个是 for 循环关键字？",
        options: [{ key: "A", text: "for" }],
        difficulty: "basic",
        bloom_level: "remember",
        primary_knowledge_point: {
          id: "kp-1",
          code: "loops.for",
          name: "for 循环",
        },
        current_status: "active",
        current_visibility: "public",
        current_version: 2,
        unavailable_reason: null,
      },
      {
        seq: 2,
        question_id: "q-2",
        question_version: 1,
        add_way: "manual",
        type: "judge",
        stem: "while 循环条件为真时会持续执行。",
        options: [],
        difficulty: "basic",
        bloom_level: "understand",
        primary_knowledge_point: {
          id: "kp-1",
          code: "loops.for",
          name: "for 循环",
        },
        current_status: "active",
        current_visibility: "public",
        current_version: 1,
        unavailable_reason: null,
      },
    ],
    validation: makeReport(),
    validity: { replaced_count: 0, invalid_count: 0 },
    replaced_count: 0,
    invalid_count: 0,
    ...overrides,
  };
}

function mountView() {
  return mount(PresetPaperEditorView, {
    global: { stubs: { RouterLink: RouterLinkStub } },
  });
}

function candidateByStem(wrapper: ReturnType<typeof mount>, stem: string) {
  return wrapper
    .findAll(".preset-candidate")
    .find((item) => item.find(".preset-candidate__stem").text() === stem)!;
}

function selectedByStem(wrapper: ReturnType<typeof mount>, stem: string) {
  return wrapper
    .findAll(".preset-selected-list .preset-item")
    .find((item) => item.find(".preset-item__stem").text() === stem)!;
}

function buttonByText(
  container: { findAll: (selector: string) => { text: () => string }[] },
  text: string,
) {
  const button = container.findAll("button").find((item) => item.text() === text);
  if (!button) {
    throw new Error(`未找到按钮：${text}`);
  }
  return button as unknown as {
    trigger: (event: string) => Promise<void>;
    attributes: (name: string) => string | undefined;
  };
}

describe("预置卷编排页", () => {
  beforeEach(() => {
    routeState.params = {};
    vi.resetAllMocks();
    vi.mocked(listTree).mockResolvedValue(makeTree());
    vi.mocked(listAdminQuestions).mockResolvedValue(makeCandidatePage());
    vi.mocked(getAdminPresetPaper).mockResolvedValue(makeDetail());
    vi.mocked(createAdminPresetPaper).mockResolvedValue(
      makeDetail({ id: "paper-new" }),
    );
    vi.mocked(updateAdminPresetPaper).mockResolvedValue(
      makeDetail({ version: 4 }),
    );
    vi.mocked(validateAdminPresetPaper).mockResolvedValue(makeDetail());
    vi.mocked(copyAdminPresetPaper).mockResolvedValue(
      makeDetail({ id: "paper-copy", title: "循环结构专项（副本）" }),
    );
  });

  it("新建默认填值，卷种切换显示对应条件字段并联动默认题量", async () => {
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find("h1").text()).toBe("预置卷编排");
    expect(wrapper.text()).toContain("保存草稿后由系统校验。");
    expect(
      (wrapper.find("#preset-target-count").element as HTMLInputElement).value,
    ).toBe("15");
    expect(
      (wrapper.find("#preset-est-minutes").element as HTMLInputElement).value,
    ).toBe("30");
    expect(wrapper.find("#preset-knowledge-point").exists()).toBe(true);
    expect(wrapper.find("#preset-chapter").exists()).toBe(false);
    expect(wrapper.find("#preset-question-type").exists()).toBe(false);
    expect(wrapper.findAll("#preset-knowledge-point optgroup")).toHaveLength(2);
    expect(wrapper.findAll("#preset-knowledge-point optgroup")[0]!.text()).toContain(
      "for 循环（loops.for）",
    );
    expect(wrapper.find("#preset-subject").text()).not.toContain("停用课程");

    await wrapper.find("#preset-kind").setValue("chapter");
    await flushPromises();
    expect(wrapper.find("#preset-chapter").exists()).toBe(true);
    expect(wrapper.find("#preset-knowledge-point").exists()).toBe(false);
    expect(wrapper.find("#preset-chapter").text()).toContain("循环结构（loops）");
    expect(
      (wrapper.find("#preset-target-count").element as HTMLInputElement).value,
    ).toBe("20");
    expect(
      (wrapper.find("#preset-est-minutes").element as HTMLInputElement).value,
    ).toBe("40");

    await wrapper.find("#preset-kind").setValue("mock");
    await flushPromises();
    expect(wrapper.text()).toContain(
      "期末模拟固定基础 50%、提高 35%、综合 15%",
    );
    expect(wrapper.find("#preset-question-type").exists()).toBe(false);
    expect(
      (wrapper.find("#preset-target-count").element as HTMLInputElement).value,
    ).toBe("30");
    expect(
      (wrapper.find("#preset-est-minutes").element as HTMLInputElement).value,
    ).toBe("60");
    const ratioBasic = wrapper.find("#preset-ratio-basic");
    expect(ratioBasic.attributes("disabled")).toBeDefined();
    expect((ratioBasic.element as HTMLInputElement).value).toBe("50");
    expect(
      (wrapper.find("#preset-ratio-intermediate").element as HTMLInputElement)
        .value,
    ).toBe("35");
    expect(
      (wrapper.find("#preset-ratio-advanced").element as HTMLInputElement).value,
    ).toBe("15");

    await wrapper.find("#preset-kind").setValue("type_drill");
    await flushPromises();
    expect(wrapper.find("#preset-question-type").exists()).toBe(true);
    expect(wrapper.find("#preset-question-type").text()).toContain("单选题");
    expect(
      (wrapper.find("#preset-target-count").element as HTMLInputElement).value,
    ).toBe("15");
    expect(
      (wrapper.find("#preset-est-minutes").element as HTMLInputElement).value,
    ).toBe("30");

    await wrapper.find("#preset-target-count").setValue("12");
    expect(
      (wrapper.find("#preset-est-minutes").element as HTMLInputElement).value,
    ).toBe("24");
    await wrapper.find("#preset-kind").setValue("chapter");
    await flushPromises();
    expect(
      (wrapper.find("#preset-target-count").element as HTMLInputElement).value,
    ).toBe("12");
    expect(
      (wrapper.find("#preset-est-minutes").element as HTMLInputElement).value,
    ).toBe("24");
  });

  it("难度配比非法时行内提示并禁用保存", async () => {
    const wrapper = mountView();
    await flushPromises();

    await wrapper.find("#preset-title").setValue("循环结构专项");
    await wrapper.find("#preset-knowledge-point").setValue("kp-1");
    const saveButton = () =>
      wrapper.find('.preset-editor__actions button[type="submit"]');
    expect(saveButton().attributes("disabled")).toBeUndefined();

    await wrapper.find("#preset-ratio-basic").setValue("50");
    await wrapper.find("#preset-ratio-intermediate").setValue("30");
    await wrapper.find("#preset-ratio-advanced").setValue("10");
    expect(wrapper.text()).toContain("三项配比须为非负整数且合计 100%。");
    expect(saveButton().attributes("disabled")).toBeDefined();

    await wrapper.find("#preset-ratio-intermediate").setValue("35");
    await wrapper.find("#preset-ratio-advanced").setValue("15");
    expect(wrapper.text()).not.toContain("三项配比须为非负整数且合计 100%。");
    expect(saveButton().attributes("disabled")).toBeUndefined();
  });

  it("候选题筛选、搜索与分页均携带查询参数", async () => {
    vi.mocked(listAdminQuestions).mockResolvedValue(
      makeCandidatePage([makeCandidate()], { total: 25 }),
    );
    const wrapper = mountView();
    await flushPromises();

    const firstCall = vi.mocked(listAdminQuestions).mock.calls[0]?.[0];
    expect(firstCall).toEqual(
      expect.objectContaining({
        subject_id: "subject-1",
        page: 1,
        size: 10,
      }),
    );
    const candidate = wrapper.find(".preset-candidate");
    expect(candidate.text()).toContain("下列哪个是 for 循环关键字？");
    expect(candidate.text()).toContain("单选题");
    expect(candidate.text()).toContain("基础");
    expect(candidate.text()).toContain("记忆");
    expect(candidate.text()).toContain("for 循环（loops.for）");
    expect(candidate.text()).toContain("4.50");
    expect(wrapper.find(".preset-candidates .pagination").text()).toContain(
      "第 1 / 3 页 · 共 25 题",
    );

    await wrapper.find("#preset-cand-kp").setValue("kp-2");
    await flushPromises();
    expect(listAdminQuestions).toHaveBeenLastCalledWith(
      expect.objectContaining({
        subject_id: "subject-1",
        knowledge_point_id: "kp-2",
        page: 1,
      }),
    );

    await wrapper.find("#preset-cand-type").setValue("judge");
    await flushPromises();
    expect(listAdminQuestions).toHaveBeenLastCalledWith(
      expect.objectContaining({ question_type: "judge", page: 1 }),
    );

    await wrapper.find("#preset-cand-difficulty").setValue("intermediate");
    await flushPromises();
    expect(listAdminQuestions).toHaveBeenLastCalledWith(
      expect.objectContaining({ difficulty: "intermediate", page: 1 }),
    );

    await wrapper.find("#preset-cand-search").setValue("循环");
    await wrapper
      .find(".preset-candidates__filters")
      .trigger("submit");
    await flushPromises();
    expect(listAdminQuestions).toHaveBeenLastCalledWith(
      expect.objectContaining({
        knowledge_point_id: "kp-2",
        question_type: "judge",
        difficulty: "intermediate",
        search: "循环",
        page: 1,
      }),
    );

    await buttonByText(wrapper.find(".preset-candidates"), "下一页").trigger("click");
    await flushPromises();
    expect(listAdminQuestions).toHaveBeenLastCalledWith(
      expect.objectContaining({ search: "循环", page: 2 }),
    );
  });

  it("候选题加载失败展示错误并支持重新加载", async () => {
    vi.mocked(listAdminQuestions)
      .mockRejectedValueOnce(new ApiError(500, "INTERNAL", "候选题暂不可用"))
      .mockResolvedValueOnce(makeCandidatePage([makeCandidate()]));
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find(".preset-candidates [role='alert']").text()).toContain(
      "候选题暂不可用",
    );
    await buttonByText(wrapper.find(".preset-candidates"), "重新加载").trigger(
      "click",
    );
    await flushPromises();
    expect(wrapper.findAll(".preset-candidate")).toHaveLength(1);
  });

  it("加入候选题后显示已加入并禁用重复，支持上移下移移除", async () => {
    vi.mocked(listAdminQuestions).mockResolvedValue(
      makeCandidatePage([
        makeCandidate(),
        makeCandidate({
          question_id: "q-2",
          stem: "while 循环条件为真时会持续执行。",
          type: "judge",
          version: 1,
        }),
      ]),
    );
    const wrapper = mountView();
    await flushPromises();

    await buttonByText(
      candidateByStem(wrapper, "下列哪个是 for 循环关键字？"),
      "加入",
    ).trigger("click");
    await buttonByText(
      candidateByStem(wrapper, "while 循环条件为真时会持续执行。"),
      "加入",
    ).trigger("click");
    expect(wrapper.findAll(".preset-selected-list .preset-item")).toHaveLength(2);
    expect(
      candidateByStem(wrapper, "下列哪个是 for 循环关键字？")
        .find("button")
        .text(),
    ).toBe("已加入");
    expect(
      candidateByStem(wrapper, "下列哪个是 for 循环关键字？")
        .find("button")
        .attributes("disabled"),
    ).toBeDefined();

    let selected = wrapper.findAll(".preset-selected-list .preset-item");
    expect(selected[0]!.text()).toContain("第 1 题");
    expect(selected[0]!.text()).toContain("手工");
    expect(selected[1]!.text()).toContain("第 2 题");
    expect(buttonByText(selected[0]!, "上移").attributes("disabled")).toBeDefined();
    expect(buttonByText(selected[1]!, "下移").attributes("disabled")).toBeDefined();

    await buttonByText(selected[1]!, "上移").trigger("click");
    selected = wrapper.findAll(".preset-selected-list .preset-item");
    expect(selected[0]!.find(".preset-item__stem").text()).toBe(
      "while 循环条件为真时会持续执行。",
    );
    expect(selected[1]!.find(".preset-item__stem").text()).toBe("下列哪个是 for 循环关键字？");

    await buttonByText(selected[0]!, "下移").trigger("click");
    selected = wrapper.findAll(".preset-selected-list .preset-item");
    expect(selected[1]!.find(".preset-item__stem").text()).toBe(
      "while 循环条件为真时会持续执行。",
    );

    await buttonByText(selected[0]!, "移除").trigger("click");
    expect(wrapper.findAll(".preset-selected-list .preset-item")).toHaveLength(1);
    expect(
      candidateByStem(wrapper, "下列哪个是 for 循环关键字？")
        .find("button")
        .text(),
    ).toBe("加入");
  });

  it("已选题目可通过拖柄排序，底部摘要同步题数、时长与校验状态", async () => {
    routeState.params = { id: "paper-1" };
    const wrapper = mountView();
    await flushPromises();

    const items = wrapper.findAll(".preset-selected-list .preset-item");
    const handles = wrapper.findAll(".preset-item__drag");
    expect(handles[0]!.attributes("draggable")).toBe("true");
    await handles[1]!.trigger("dragstart");
    await items[0]!.trigger("drop");

    const reordered = wrapper.findAll(".preset-selected-list .preset-item");
    expect(reordered[0]!.find(".preset-item__stem").text()).toBe(
      "while 循环条件为真时会持续执行。",
    );
    const status = wrapper.find(".preset-editor__status").text();
    expect(status).toContain("2 / 5 题");
    expect(status).toContain("10 分钟");
    expect(status).toContain("校验通过");
    expect(wrapper.find(".preset-selected .paper-preview").text()).toContain(
      "单选题",
    );
  });

  it("保存新建按当前顺序提交配置，跳转编辑地址并展示校验报告", async () => {
    const report = makeReport({
      passed: false,
      issues: [
        {
          code: "count_mismatch",
          message: "题量不符：目标 5 题，当前 2 题。",
          question_ids: [],
        },
        {
          code: "duplicate_questions",
          message: "卷内存在 1 组重复或高度相似题目。",
          question_ids: ["q-1", "q-2"],
        },
      ],
      checks: {
        count: { passed: false, actual: 2, target: 5 },
        coverage: {
          passed: true,
          rule: "type_drill",
          covered_kp_ids: [],
          missing_kp_ids: [],
          hit_count: 2,
          required_hit_count: 2,
        },
        difficulty: {
          passed: true,
          target: { basic: 100, intermediate: 0, advanced: 0 },
          actual: { basic: 2, intermediate: 0, advanced: 0 },
          actual_ratio: { basic: 1, intermediate: 0, advanced: 0 },
          max_deviation: 0,
        },
        duplicates: {
          passed: false,
          pairs: [
            {
              left_question_id: "q-1",
              right_question_id: "q-2",
              reason: "high_similarity",
            },
          ],
        },
        availability: {
          passed: false,
          issues: [
            { seq: 2, question_id: "q-2", reason: "deleted" },
          ],
        },
        scope: { passed: true, reason: null },
      },
    });
    vi.mocked(listAdminQuestions).mockResolvedValue(
      makeCandidatePage([
        makeCandidate(),
        makeCandidate({
          question_id: "q-2",
          stem: "while 循环条件为真时会持续执行。",
          type: "judge",
          version: 1,
        }),
      ]),
    );
    vi.mocked(createAdminPresetPaper).mockResolvedValue(
      makeDetail({
        id: "paper-new",
        title: "循环结构专项",
        kind: "type_drill",
        question_type: "single_choice",
        knowledge_point_ids: [],
        knowledge_points: [],
        target_count: 5,
        est_minutes: 10,
        intro: null,
        validation: report,
      }),
    );
    const wrapper = mountView();
    await flushPromises();

    await wrapper.find("#preset-title").setValue("循环结构专项");
    await wrapper.find("#preset-kind").setValue("type_drill");
    await flushPromises();
    await wrapper.find("#preset-question-type").setValue("single_choice");
    await flushPromises();
    await wrapper.find("#preset-target-count").setValue("5");
    await wrapper.find("#preset-ratio-basic").setValue("100");
    await wrapper.find("#preset-ratio-intermediate").setValue("0");
    await wrapper.find("#preset-ratio-advanced").setValue("0");

    await buttonByText(
      candidateByStem(wrapper, "下列哪个是 for 循环关键字？"),
      "加入",
    ).trigger("click");
    await buttonByText(
      candidateByStem(wrapper, "while 循环条件为真时会持续执行。"),
      "加入",
    ).trigger("click");

    await wrapper.find("form.preset-editor__form").trigger("submit");
    await flushPromises();

    expect(createAdminPresetPaper).toHaveBeenCalledWith({
      title: "循环结构专项",
      subject_id: "subject-1",
      kind: "type_drill",
      intro: null,
      target_count: 5,
      question_type: "single_choice",
      chapter_id: null,
      knowledge_point_ids: [],
      difficulty_ratio: { basic: 100, intermediate: 0, advanced: 0 },
      est_minutes: 10,
      sort_no: 0,
      items: [{ question_id: "q-1" }, { question_id: "q-2" }],
    });
    expect(replaceMock).toHaveBeenCalledWith("/admin/preset-papers/paper-new");
    expect(wrapper.find('[role="status"]').text()).toContain("草稿已保存。");

    const reportSection = wrapper.find(".preset-validation");
    expect(reportSection.text()).toContain("未通过");
    expect(reportSection.text()).toContain("实际 2 题 / 目标 5 题");
    expect(reportSection.text()).toContain("重复对 1 组");
    expect(reportSection.text()).toContain("不可用题 1 题");
    expect(reportSection.text()).toContain(
      "重复对：第 1 题 / 第 2 题（高度相似）",
    );
    expect(reportSection.text()).toContain("不可用题：第 2 题（题目已删除）");
    const issues = reportSection.findAll(".preset-issue-list li");
    expect(issues.map((item) => item.text())).toEqual([
      "题量不符：目标 5 题，当前 2 题。",
      "卷内存在 1 组重复或高度相似题目。",
    ]);
  });

  it("编辑保存携带期望版本，版本冲突提示并支持重新加载", async () => {
    routeState.params = { id: "paper-1" };
    const updatedDetail = makeDetail({
      title: "更新后的标题",
      version: 4,
    });
    vi.mocked(getAdminPresetPaper)
      .mockResolvedValueOnce(makeDetail())
      .mockResolvedValueOnce(updatedDetail);
    vi.mocked(updateAdminPresetPaper)
      .mockRejectedValueOnce(
        new ApiError(
          409,
          "PRESET_PAPER_VERSION_CONFLICT",
          "预置卷版本已变化，请刷新后重试",
        ),
      )
      .mockResolvedValueOnce({ ...updatedDetail, version: 5 });
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find("h1").text()).toBe("预置卷编排");
    expect(wrapper.text()).toContain("循环结构专项");
    expect(
      (wrapper.find("#preset-title").element as HTMLInputElement).value,
    ).toBe("循环结构专项");
    expect(
      (wrapper.find("#preset-knowledge-point").element as HTMLSelectElement)
        .value,
    ).toBe("kp-1");
    expect(wrapper.findAll(".preset-selected-list .preset-item")).toHaveLength(2);
    expect(wrapper.find(".preset-validation").text()).toContain("通过");

    await wrapper.find("form.preset-editor__form").trigger("submit");
    await flushPromises();
    expect(updateAdminPresetPaper).toHaveBeenNthCalledWith(
      1,
      "paper-1",
      expect.objectContaining({
        title: "循环结构专项",
        expected_version: 3,
        items: [{ question_id: "q-1" }, { question_id: "q-2" }],
      }),
    );
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "该预置卷已被更新，请刷新后再编辑。",
    );

    await buttonByText(wrapper.find(".preset-conflict"), "重新加载").trigger(
      "click",
    );
    await flushPromises();
    expect(getAdminPresetPaper).toHaveBeenCalledTimes(2);
    expect(
      (wrapper.find("#preset-title").element as HTMLInputElement).value,
    ).toBe("更新后的标题");
    expect(wrapper.find(".preset-conflict").exists()).toBe(false);

    await wrapper.find("#preset-title").setValue("再次修改");
    await wrapper.find("form.preset-editor__form").trigger("submit");
    await flushPromises();
    expect(updateAdminPresetPaper).toHaveBeenNthCalledWith(
      2,
      "paper-1",
      expect.objectContaining({
        title: "再次修改",
        expected_version: 4,
      }),
    );
    expect(wrapper.find('[role="status"]').text()).toContain("草稿已保存。");
  });

  it("范围或条目非法时展示错误信息并列出题目 ID", async () => {
    routeState.params = { id: "paper-1" };
    vi.mocked(updateAdminPresetPaper)
      .mockRejectedValueOnce(
        new ApiError(
          422,
          "PRESET_PAPER_ITEM_INVALID",
          "所选题目不存在、不属于当前课程或不是受支持的客观题",
          "",
          { question_ids: ["q-missing"] },
        ),
      )
      .mockRejectedValueOnce(
        new ApiError(422, "PRESET_PAPER_SCOPE_INVALID", "章节已停用"),
      );
    const wrapper = mountView();
    await flushPromises();

    await wrapper.find("form.preset-editor__form").trigger("submit");
    await flushPromises();
    let alert = wrapper.find('[role="alert"]');
    expect(alert.text()).toContain(
      "所选题目不存在、不属于当前课程或不是受支持的客观题",
    );
    expect(alert.text()).toContain("q-missing");

    await wrapper.find("form.preset-editor__form").trigger("submit");
    await flushPromises();
    alert = wrapper.find('[role="alert"]');
    expect(alert.text()).toContain("章节已停用");
    expect(alert.text()).not.toContain("q-missing");
  });

  it("编辑已有卷切换课程或卷种时回填默认题量并清空隐藏范围字段", async () => {
    routeState.params = { id: "paper-1" };
    const tree = makeTree();
    tree.subjects.push({
      id: "subject-2",
      code: "data",
      name: "数据结构",
      description: null,
      sort_order: 2,
      is_active: true,
      chapters: [
        {
          id: "chapter-s2",
          subject_id: "subject-2",
          code: "stack",
          name: "栈",
          description: null,
          sort_order: 0,
          is_active: true,
          knowledge_points: [
            {
              id: "kp-s2",
              subject_id: "subject-2",
              chapter_id: "chapter-s2",
              code: "stack.push",
              name: "入栈",
              description: null,
              reference_difficulty: "basic",
              bloom_levels: ["remember"],
              sort_order: 0,
              is_active: true,
            },
          ],
        },
      ],
    });
    vi.mocked(listTree).mockResolvedValue(tree);
    const wrapper = mountView();
    await flushPromises();

    expect(
      (wrapper.find("#preset-target-count").element as HTMLInputElement).value,
    ).toBe("5");
    expect(
      (wrapper.find("#preset-knowledge-point").element as HTMLSelectElement)
        .value,
    ).toBe("kp-1");

    await wrapper.find("#preset-kind").setValue("chapter");
    await flushPromises();
    expect(
      (wrapper.find("#preset-target-count").element as HTMLInputElement).value,
    ).toBe("20");
    expect(
      (wrapper.find("#preset-est-minutes").element as HTMLInputElement).value,
    ).toBe("40");
    await wrapper.find("#preset-chapter").setValue("chapter-1");

    await wrapper.find("#preset-kind").setValue("kp_drill");
    await flushPromises();
    expect(wrapper.find("#preset-chapter").exists()).toBe(false);
    expect(
      (wrapper.find("#preset-knowledge-point").element as HTMLSelectElement)
        .value,
    ).toBe("");
    await wrapper.find("#preset-knowledge-point").setValue("kp-2");
    await wrapper.find("#preset-kind").setValue("type_drill");
    await flushPromises();
    await wrapper.find("#preset-question-type").setValue("single_choice");
    await wrapper.find("#preset-kind").setValue("kp_drill");
    await flushPromises();
    expect(wrapper.find("#preset-question-type").exists()).toBe(false);
    expect(
      (wrapper.find("#preset-knowledge-point").element as HTMLSelectElement)
        .value,
    ).toBe("");

    await wrapper.find("#preset-subject").setValue("subject-2");
    await flushPromises();
    expect(
      (wrapper.find("#preset-knowledge-point").element as HTMLSelectElement)
        .value,
    ).toBe("");
    await wrapper.find("#preset-knowledge-point").setValue("kp-s2");
    await wrapper.find("form.preset-editor__form").trigger("submit");
    await flushPromises();
    expect(updateAdminPresetPaper).toHaveBeenCalledWith(
      "paper-1",
      expect.objectContaining({
        subject_id: "subject-2",
        kind: "kp_drill",
        question_type: null,
        chapter_id: null,
        knowledge_point_ids: ["kp-s2"],
        target_count: 15,
        est_minutes: 30,
      }),
    );
  });

  it("本地有未保存改动时校验并更新需站内确认覆盖", async () => {
    routeState.params = { id: "paper-1" };
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    const dialog = () => document.body.querySelector<HTMLElement>(".confirm-dialog");
    const dialogButton = (name: string) =>
      Array.from(dialog()?.querySelectorAll<HTMLButtonElement>("button") ?? []).find(
        (button) => button.textContent?.trim() === name,
      );
    const wrapper = mountView();
    await flushPromises();

    await buttonByText(
      wrapper.find(".preset-editor__actions"),
      "校验并更新",
    ).trigger("click");
    await flushPromises();
    expect(dialog()).toBeNull();
    expect(validateAdminPresetPaper).toHaveBeenCalledTimes(1);

    vi.mocked(validateAdminPresetPaper).mockClear();
    await wrapper.find("#preset-title").setValue("改过的标题");
    await buttonByText(
      wrapper.find(".preset-editor__actions"),
      "校验并更新",
    ).trigger("click");
    await flushPromises();
    expect(dialog()?.textContent).toContain("覆盖未保存的改动？");
    expect(confirmSpy).not.toHaveBeenCalled();
    expect(validateAdminPresetPaper).not.toHaveBeenCalled();

    dialogButton("返回编辑")?.click();
    await flushPromises();
    expect(dialog()).toBeNull();
    expect(validateAdminPresetPaper).not.toHaveBeenCalled();

    await buttonByText(
      wrapper.find(".preset-editor__actions"),
      "校验并更新",
    ).trigger("click");
    await flushPromises();
    dialogButton("继续校验")?.click();
    await flushPromises();
    expect(dialog()).toBeNull();
    expect(validateAdminPresetPaper).toHaveBeenCalledWith("paper-1");
    confirmSpy.mockRestore();
    wrapper.unmount();
  });

  it("校验并更新刷新条目顺序、替换结果与校验报告", async () => {
    routeState.params = { id: "paper-1" };
    vi.mocked(validateAdminPresetPaper).mockResolvedValue(
      makeDetail({
        version: 4,
        items: [
          {
            seq: 1,
            question_id: "q-9",
            question_version: 5,
            add_way: "replaced",
            type: "single_choice",
            stem: "替换后的题目",
            options: [{ key: "A", text: "A" }],
            difficulty: "basic",
            bloom_level: "remember",
            primary_knowledge_point: {
              id: "kp-1",
              code: "loops.for",
              name: "for 循环",
            },
            current_status: "active",
            current_visibility: "public",
            current_version: 5,
            unavailable_reason: null,
          },
          makeDetail().items[1]!,
        ],
        validity: { replaced_count: 1, invalid_count: 0 },
        replaced_count: 1,
        invalid_count: 0,
      }),
    );
    const wrapper = mountView();
    await flushPromises();

    await buttonByText(wrapper.find(".preset-editor__actions"), "校验并更新").trigger(
      "click",
    );
    await flushPromises();

    expect(validateAdminPresetPaper).toHaveBeenCalledWith("paper-1");
    const selected = wrapper.findAll(".preset-selected-list .preset-item");
    expect(selected[0]!.text()).toContain("替换后的题目");
    expect(selected[0]!.text()).toContain("校验替换");
    expect(wrapper.find('[role="status"]').text()).toContain("已更新 1 道题。");
    expect(wrapper.find(".preset-validation").text()).toContain("通过");
  });

  it("已上架卷只读提示并禁用保存，支持复制改卷跳转", async () => {
    routeState.params = { id: "paper-published" };
    vi.mocked(getAdminPresetPaper).mockResolvedValue(
      makeDetail({ id: "paper-published", status: "published", version: 6 }),
    );
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.text()).toContain("该预置卷已上架，不可直接编辑；请先下架或复制改卷。");
    expect(wrapper.find("#preset-title").attributes("disabled")).toBeDefined();
    expect(
      wrapper
        .find('.preset-editor__actions button[type="submit"]')
        .attributes("disabled"),
    ).toBeDefined();
    expect(
      buttonByText(wrapper.find(".preset-editor__actions"), "校验并更新").attributes(
        "disabled",
      ),
    ).toBeDefined();

    await buttonByText(wrapper.find(".preset-status-note"), "复制改卷").trigger(
      "click",
    );
    await flushPromises();
    expect(copyAdminPresetPaper).toHaveBeenCalledWith("paper-published");
    expect(pushMock).toHaveBeenCalledWith("/admin/preset-papers/paper-copy");
  });

  it("编辑加载失败展示错误信息并支持重新加载", async () => {
    routeState.params = { id: "paper-1" };
    vi.mocked(getAdminPresetPaper)
      .mockRejectedValueOnce(
        new ApiError(404, "PRESET_PAPER_NOT_FOUND", "预置练习卷不存在或未上架"),
      )
      .mockResolvedValueOnce(makeDetail());
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain(
      "预置练习卷不存在或未上架",
    );
    expect(wrapper.find('a[data-to="/admin/preset-papers"]').exists()).toBe(true);

    await buttonByText(wrapper.find(".preset-state"), "重新加载").trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(
      (wrapper.find("#preset-title").element as HTMLInputElement).value,
    ).toBe("循环结构专项");
  });
});

