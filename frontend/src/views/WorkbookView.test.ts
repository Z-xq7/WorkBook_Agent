import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { nextTick } from "vue";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import type { KnowledgeTree } from "@/api/knowledge";
import type {
  PaperCandidateItem,
  PaperCandidatePage,
  PaperPreview,
  PaperReport,
} from "@/api/workbooks";

const pushMock = vi.hoisted(() => vi.fn());

vi.mock("vue-router", () => ({
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("@/api/knowledge", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/knowledge")>();
  return {
    ...original,
    listTree: vi.fn(),
  };
});

vi.mock("@/api/workbooks", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/workbooks")>();
  return {
    ...original,
    previewWorkbook: vi.fn(),
    createWorkbookExercise: vi.fn(),
    listWorkbookCandidates: vi.fn(),
  };
});

import { listTree } from "@/api/knowledge";
import { DEFAULT_PREFERENCES, useUserSettingsStore } from "@/stores/userSettings";
import {
  createWorkbookExercise,
  listWorkbookCandidates,
  previewWorkbook,
  type WorkbookCreated,
} from "@/api/workbooks";
import WorkbookView from "./WorkbookView.vue";

const tree: KnowledgeTree = {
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
              reference_difficulty: "basic",
              bloom_levels: ["remember", "understand"],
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
              reference_difficulty: "basic",
              bloom_levels: ["understand"],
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
              reference_difficulty: "basic",
              bloom_levels: ["understand"],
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
  ],
  relations: [],
};

const baseReport: PaperReport = {
  strategy: "mastery_driven",
  target_count: 15,
  actual_count: 2,
  shortfall: 13,
  offline_mode: true,
  kp_allocations: [
    {
      knowledge_point_id: "kp-1",
      kp_code: "loops.for",
      kp_name: "for 循环",
      in_scope: true,
      quota: 7,
      actual: 1,
      gap: 6,
      weight: 0.6125,
      prerequisite_boosted: false,
    },
    {
      knowledge_point_id: "kp-2",
      kp_code: "loops.while",
      kp_name: "while 循环",
      in_scope: true,
      quota: 7,
      actual: 1,
      gap: 6,
      weight: 0.4243,
      prerequisite_boosted: false,
    },
    {
      knowledge_point_id: "kp-3",
      kp_code: "func.define",
      kp_name: "函数定义",
      in_scope: true,
      quota: 1,
      actual: 0,
      gap: 1,
      weight: 0.2465,
      prerequisite_boosted: false,
    },
    {
      knowledge_point_id: "kp-list",
      kp_code: "list.basic",
      kp_name: "列表基础",
      in_scope: false,
      quota: 0,
      actual: 0,
      gap: 0,
      weight: 0.9,
      prerequisite_boosted: true,
    },
  ],
  uncovered_kps: [
    {
      knowledge_point_id: "kp-3",
      kp_code: "func.define",
      kp_name: "函数定义",
    },
  ],
  difficulty: {
    enforced: true,
    target: { basic: 9, intermediate: 4, advanced: 2 },
    actual: { basic: 1, intermediate: 1, advanced: 0 },
    satisfied: false,
  },
  bloom_substitutions: [
    {
      knowledge_point_id: "kp-1",
      kp_code: "loops.for",
      kp_name: "for 循环",
      target_level: "understand",
      fallback_count: 1,
    },
  ],
  dedup_skipped: 1,
  pool: { available: 8, shared: 6, personal: 2, excluded_recent: 1 },
  warnings: [
    "题量缺口：目标 15 题，当前题库只能组出 2 题。",
    "考点覆盖缺口：1 个所选考点没有可用题目。",
    "难度配比未达标：基础 1 题（目标 9 题）、提高 1 题（目标 4 题）、综合 0 题（目标 2 题）。",
  ],
};

function makePreview(overrides: Partial<PaperPreview> = {}): PaperPreview {
  return {
    subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
    strategy: "mastery_driven",
    total_count: 15,
    scope: {
      chapter_ids: [],
      knowledge_point_ids: [],
      knowledge_point_count: 3,
    },
    items: [
      {
        question_id: "q-1",
        seq: 1,
        type: "single_choice",
        stem: "下列哪个是 for 循环的迭代对象？",
        options: [
          { key: "A", text: "可迭代对象" },
          { key: "B", text: "只能是整数" },
        ],
        difficulty: "basic",
        bloom_level: "understand",
        knowledge_point_id: "kp-1",
        knowledge_point_code: "loops.for",
        knowledge_point_name: "for 循环",
        source: "shared",
      },
      {
        question_id: "q-2",
        seq: 2,
        type: "judge",
        stem: "while 循环条件为假时会继续执行循环体。",
        options: [],
        difficulty: "intermediate",
        bloom_level: "remember",
        knowledge_point_id: "kp-2",
        knowledge_point_code: "loops.while",
        knowledge_point_name: "while 循环",
        source: "personal",
      },
    ],
    report: baseReport,
    ...overrides,
  };
}

function makeEmptyPreview(): PaperPreview {
  return makePreview({
    items: [],
    report: {
      ...baseReport,
      actual_count: 0,
      shortfall: 15,
      difficulty: {
        enforced: true,
        target: { basic: 9, intermediate: 4, advanced: 2 },
        actual: { basic: 0, intermediate: 0, advanced: 0 },
        satisfied: false,
      },
      warnings: [
        "题量缺口：目标 15 题，当前题库只能组出 0 题。",
        "考点覆盖缺口：1 个所选考点没有可用题目。",
      ],
    },
  });
}

const created: WorkbookCreated = {
  exercise_id: "exercise-1",
  source: "workbook",
  total_count: 2,
  item_count: 2,
  offline_mode: true,
  report: baseReport,
};

async function mountView() {
  const wrapper = mount(WorkbookView, {
    global: {
      stubs: {
        RouterLink: { template: "<a><slot /></a>" },
      },
    },
  });
  await flushPromises();
  return wrapper;
}


function makeCandidate(
  overrides: Partial<PaperCandidateItem> = {},
): PaperCandidateItem {
  return {
    question_id: "q-3",
    type: "single_choice",
    stem: "下列哪个是 while 循环的正确写法？",
    options: [
      { key: "A", text: "while cond:" },
      { key: "B", text: "while (cond) {}" },
    ],
    difficulty: "basic",
    bloom_level: "understand",
    knowledge_point_id: "kp-2",
    knowledge_point_code: "loops.while",
    knowledge_point_name: "while 循环",
    source: "shared",
    ...overrides,
  };
}

function candidateToPreviewItem(candidate: PaperCandidateItem, seq: number) {
  return {
    question_id: candidate.question_id,
    seq,
    type: candidate.type,
    stem: candidate.stem,
    options: candidate.options,
    difficulty: candidate.difficulty,
    bloom_level: candidate.bloom_level,
    knowledge_point_id: candidate.knowledge_point_id,
    knowledge_point_code: candidate.knowledge_point_code,
    knowledge_point_name: candidate.knowledge_point_name,
    source: candidate.source,
  };
}

function makeCandidatePage(
  overrides: Partial<PaperCandidatePage> = {},
): PaperCandidatePage {
  return {
    total: 1,
    page: 1,
    size: 20,
    items: [makeCandidate()],
    ...overrides,
  };
}

function makeSwappedPreview(): PaperPreview {
  const base = makePreview();
  return makePreview({
    items: [
      { ...base.items[1]!, seq: 1 },
      { ...base.items[0]!, seq: 2 },
    ],
  });
}

function normalizedText(element: { text: () => string }): string {
  return element.text().replace(/\s+/g, " ");
}

describe("自动组卷页", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(listTree).mockResolvedValue(tree);
    vi.mocked(previewWorkbook).mockResolvedValue(makePreview());
    vi.mocked(createWorkbookExercise).mockResolvedValue(created);
  });

  it("加载知识树时显示状态提示，加载完成后默认选中第一门课程与 15 题", async () => {
    let resolveTree!: (value: KnowledgeTree) => void;
    vi.mocked(listTree).mockReturnValue(
      new Promise<KnowledgeTree>((resolve) => {
        resolveTree = resolve;
      }),
    );
    const wrapper = mount(WorkbookView, {
      global: { stubs: { RouterLink: { template: "<a><slot /></a>" } } },
    });
    await nextTick();

    expect(wrapper.find('[role="status"]').text()).toContain(
      "正在加载组卷条件",
    );
    expect(wrapper.find("form").exists()).toBe(false);

    resolveTree(tree);
    await flushPromises();

    expect(wrapper.find('[role="status"]').exists()).toBe(false);
    expect(wrapper.find("h1").text()).toBe("自动组卷");
    // 只有一个启用课程时显示静态课程上下文，不再出现无意义的下拉框。
    expect(wrapper.find("#workbook-subject").exists()).toBe(false);
    expect(
      wrapper.find(".workbook-form .generation-subject-static").text(),
    ).toContain("Python 程序设计");
    expect(
      (wrapper.find("#workbook-total-count").element as HTMLInputElement).value,
    ).toBe("15");
    const previewButton = wrapper.find(".workbook-preview-button");
    expect(previewButton.text()).toBe("预览组卷");
    expect(previewButton.attributes("disabled")).toBeUndefined();
  });

  it("知识树加载失败时展示服务端消息并支持重新加载", async () => {
    vi.mocked(listTree)
      .mockRejectedValueOnce(
        new ApiError(500, "INTERNAL_ERROR", "知识树服务暂时不可用"),
      )
      .mockResolvedValueOnce(tree);
    const wrapper = await mountView();

    expect(wrapper.find('[role="alert"]').text()).toContain(
      "知识树服务暂时不可用",
    );
    expect(wrapper.find("form").exists()).toBe(false);
    const retry = wrapper
      .findAll("button")
      .find((button) => button.text() === "重新加载");
    expect(retry).toBeDefined();

    await retry!.trigger("click");
    await flushPromises();

    expect(listTree).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.find("form").exists()).toBe(true);
  });

  it("总题量越界时禁用预览并提示，章节与考点模式需至少选一项", async () => {
    const wrapper = await mountView();
    const previewButton = wrapper.find(".workbook-preview-button");

    await wrapper.find("#workbook-total-count").setValue("4");
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "总题量需为 5–30 的整数。",
    );
    expect(previewButton.attributes("disabled")).toBeDefined();

    await wrapper.find("#workbook-total-count").setValue("16");
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(previewButton.attributes("disabled")).toBeUndefined();

    await wrapper
      .find('input[name="workbook-scope-mode"][value="chapter"]')
      .setValue();
    expect(wrapper.text()).toContain("请至少选择 1 个章节。");
    expect(previewButton.attributes("disabled")).toBeDefined();
    expect(wrapper.findAll('input[name="workbook-chapter"]')).toHaveLength(2);

    await wrapper
      .find('input[name="workbook-chapter"][value="chapter-1"]')
      .setValue(true);
    expect(wrapper.text()).not.toContain("请至少选择 1 个章节。");
    expect(previewButton.attributes("disabled")).toBeUndefined();

    await wrapper
      .find('input[name="workbook-scope-mode"][value="point"]')
      .setValue();
    expect(wrapper.text()).toContain("请至少选择 1 个考点。");
    expect(previewButton.attributes("disabled")).toBeDefined();
    expect(wrapper.findAll('input[name="workbook-point"]')).toHaveLength(3);

    await wrapper
      .find('input[name="workbook-point"][value="kp-1"]')
      .setValue(true);
    await wrapper
      .find('input[name="workbook-point"][value="kp-3"]')
      .setValue(true);
    expect(wrapper.text()).not.toContain("请至少选择 1 个考点。");

    await wrapper
      .find('input[name="workbook-strategy"][value="random"]')
      .setValue();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(previewWorkbook).toHaveBeenCalledWith({
      subject_id: "subject-1",
      strategy: "random",
      total_count: 16,
      chapter_ids: [],
      knowledge_point_ids: ["kp-1", "kp-3"],
    });
  });

  it("按考点范围以折叠章节展示，支持搜索、全选本章与移除已选", async () => {
    const wrapper = await mountView();
    await wrapper
      .find('input[name="workbook-scope-mode"][value="point"]')
      .setValue();

    const heads = wrapper.findAll(
      ".workbook-scope-panel .generation-chapter__head > button",
    );
    expect(heads).toHaveLength(2);
    expect(heads[0]!.attributes("aria-expanded")).toBe("true");
    expect(heads[1]!.attributes("aria-expanded")).toBe("false");

    await heads[1]!.trigger("click");
    expect(heads[1]!.attributes("aria-expanded")).toBe("true");

    const firstChapter = wrapper.findAll(
      ".workbook-scope-panel .generation-chapter",
    )[0]!;
    await firstChapter
      .find('.generation-chapter__head input[type="checkbox"]')
      .setValue(true);
    const checked = wrapper
      .findAll<HTMLInputElement>('input[name="workbook-point"]')
      .filter((input) => input.element.checked);
    expect(checked.map((input) => input.attributes("value"))).toEqual([
      "kp-1",
      "kp-2",
    ]);
    expect(wrapper.find(".generation-selected-points").text()).toContain(
      "已选 2 个",
    );

    await wrapper.find('input[name="workbook-point-search"]').setValue("函数定义");
    expect(wrapper.find(".generation-point-search__count").text()).toContain(
      "匹配 1 个考点",
    );
    expect(
      wrapper.findAll(".workbook-scope-panel .generation-chapter"),
    ).toHaveLength(1);

    await wrapper
      .find('button[aria-label="移除考点 for 循环"]')
      .trigger("click");
    expect(wrapper.find(".generation-selected-points").text()).toContain(
      "已选 1 个",
    );
    wrapper.unmount();
  });

  it("按章节范围预览时提交对应章节列表", async () => {
    const wrapper = await mountView();
    await wrapper
      .find('input[name="workbook-scope-mode"][value="chapter"]')
      .setValue();
    await wrapper
      .find('input[name="workbook-chapter"][value="chapter-1"]')
      .setValue(true);
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(previewWorkbook).toHaveBeenCalledWith({
      subject_id: "subject-1",
      strategy: "mastery_driven",
      total_count: 15,
      chapter_ids: ["chapter-1"],
      knowledge_point_ids: [],
    });
  });

  it("预览成功展示离线提示、约束报告、警告与题目列表且不含答案", async () => {
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find(".workbook-placeholder").exists()).toBe(false);
    const preview = wrapper.find(".workbook-preview");
    expect(preview.exists()).toBe(true);
    const text = normalizedText(preview);
    expect(text).toContain("掌握度驱动");
    expect(text).toContain("可组 2/15 题");
    expect(text).toContain("本次为题库组卷（离线模式）");
    const poolMetrics = normalizedText(preview.find(".workbook-pool-metrics"));
    expect(poolMetrics).toMatch(/可用\s*8\s*题/);
    expect(poolMetrics).toMatch(/共享\s*6\s*题/);
    expect(poolMetrics).toMatch(/我的\s*2\s*题/);
    expect(poolMetrics).toMatch(/近 30 天已答\s*1\s*题/);
    expect(text).toContain("实际 2 题 / 目标 15 题");
    expect(text).toContain("缺口 13 题");
    expect(text).toContain("目标：基础 9 题、提高 4 题、综合 2 题");
    expect(text).toContain("实际：基础 1 题、提高 1 题、综合 0 题");
    expect(text).toContain("有偏差");
    expect(text).toContain("已覆盖 2/3 个所选考点");
    expect(text).toContain("函数定义（func.define）");
    expect(text).toContain("已跳过重复候选 1 题");
    expect(text).toContain("已并入前驱考点：列表基础（list.basic）");
    expect(text).toContain(
      "「for 循环」目标层次题量不足，已用其他层次补足 1 题",
    );
    for (const warning of baseReport.warnings) {
      expect(text).toContain(warning);
    }
    expect(
      preview.find('.workbook-gaps a').text(),
    ).toBe("前往智能出题");
    expect(preview.find(".workbook-gap-hint").exists()).toBe(false);

    const list = preview.find('[aria-label="组卷题目预览"]');
    expect(list.findAll(".workbook-item")).toHaveLength(2);
    const firstItem = normalizedText(list.findAll(".workbook-item")[0]!);
    expect(firstItem).toContain("第 1 题");
    expect(firstItem).toContain("单选题");
    expect(firstItem).toContain("基础");
    expect(firstItem).toContain("理解");
    expect(firstItem).toContain("共享题库");
    expect(firstItem).toContain("主考点：for 循环（loops.for）");
    expect(firstItem).toContain("下列哪个是 for 循环的迭代对象？");
    expect(firstItem).toContain("可迭代对象");
    expect(firstItem).not.toContain("答案");
    expect(firstItem).not.toContain("解析");

    const secondItem = normalizedText(list.findAll(".workbook-item")[1]!);
    expect(secondItem).toContain("判断题");
    expect(secondItem).toContain("提高");
    expect(secondItem).toContain("记忆");
    expect(secondItem).toContain("个人题库");
    expect(secondItem).toContain("while 循环");
  });

  it("空结果展示空态、缺口报告与禁用的确认按钮", async () => {
    vi.mocked(previewWorkbook).mockResolvedValue(makeEmptyPreview());
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    const preview = wrapper.find(".workbook-preview");
    expect(preview.exists()).toBe(true);
    expect(normalizedText(preview)).toContain("可组 0/15 题");
    expect(preview.find(".workbook-empty").text()).toContain(
      "当前条件下暂无可组题目",
    );
    expect(preview.find(".workbook-empty").text()).toContain("前往智能出题");
    const confirmButton = preview.find(".workbook-confirm-bar button");
    expect(confirmButton.attributes("disabled")).toBeDefined();
  });

  it("预览失败展示服务端消息且不显示预览结果", async () => {
    vi.mocked(previewWorkbook).mockRejectedValue(
      new ApiError(422, "PAPER_SCOPE_INVALID", "所选范围不存在或已停用"),
    );
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain(
      "所选范围不存在或已停用",
    );
    expect(wrapper.find(".workbook-preview").exists()).toBe(false);
  });

  it("确认创建时按钮禁用并显示正在创建，成功后跳转到作答页", async () => {
    let resolveCreated!: (value: WorkbookCreated) => void;
    vi.mocked(createWorkbookExercise).mockReturnValue(
      new Promise<WorkbookCreated>((resolve) => {
        resolveCreated = resolve;
      }),
    );
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    const confirmButton = wrapper.find(".workbook-confirm-bar button");
    expect(confirmButton.text()).toBe("确认创建并开始作答");
    await confirmButton.trigger("click");

    expect(confirmButton.attributes("disabled")).toBeDefined();
    expect(confirmButton.text()).toBe("正在创建…");
    expect(
      wrapper.find(".workbook-preview-button").attributes("disabled"),
    ).toBeDefined();
    expect(createWorkbookExercise).toHaveBeenCalledTimes(1);
    const [payload, key] = vi.mocked(createWorkbookExercise).mock.calls[0]!;
    expect(payload).toEqual({
      subject_id: "subject-1",
      strategy: "mastery_driven",
      total_count: 15,
      chapter_ids: [],
      knowledge_point_ids: [],
      question_ids: ["q-1", "q-2"],
    });
    expect(key).toMatch(/^[A-Za-z0-9_-]{16,64}$/);

    resolveCreated(created);
    await flushPromises();

    expect(pushMock).toHaveBeenCalledWith({ path: "/exercises/exercise-1" });
  });

  it("确认失败保留预览并在重试时复用同一幂等键，重新预览则更换幂等键", async () => {
    vi.mocked(createWorkbookExercise)
      .mockRejectedValueOnce(
        new ApiError(500, "INTERNAL_ERROR", "创建组卷练习失败，请稍后再试"),
      )
      .mockResolvedValueOnce(created);
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    await wrapper.find(".workbook-confirm-bar button").trigger("click");
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain(
      "创建组卷练习失败，请稍后再试",
    );
    expect(wrapper.find(".workbook-preview").exists()).toBe(true);
    const retryButton = wrapper.find(".workbook-confirm-bar button");
    expect(retryButton.attributes("disabled")).toBeUndefined();
    await retryButton.trigger("click");
    await flushPromises();

    const calls = vi.mocked(createWorkbookExercise).mock.calls;
    expect(calls).toHaveLength(2);
    expect(calls[1]![1]).toBe(calls[0]![1]);
    expect(pushMock).toHaveBeenCalledWith({ path: "/exercises/exercise-1" });
  });

  it("重新预览生成新的幂等键", async () => {
    vi.mocked(createWorkbookExercise).mockRejectedValue(
      new ApiError(500, "INTERNAL_ERROR", "创建组卷练习失败，请稍后再试"),
    );
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    await wrapper.find(".workbook-confirm-bar button").trigger("click");
    await flushPromises();
    const firstKey = vi.mocked(createWorkbookExercise).mock.calls[0]![1];

    await wrapper.find("form").trigger("submit");
    await flushPromises();
    await wrapper.find(".workbook-confirm-bar button").trigger("click");
    await flushPromises();

    const calls = vi.mocked(createWorkbookExercise).mock.calls;
    expect(calls).toHaveLength(2);
    expect(calls[1]![1]).not.toBe(firstKey);
  });

  it("题目不可用时清空预览与幂等键，重新预览后使用新键", async () => {
    vi.mocked(createWorkbookExercise)
      .mockRejectedValueOnce(
        new ApiError(
          409,
          "PAPER_QUESTION_UNAVAILABLE",
          "所选题目已不可用，请重新预览组卷。",
        ),
      )
      .mockResolvedValueOnce(created);
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    await wrapper.find(".workbook-confirm-bar button").trigger("click");
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain(
      "所选题目已不可用，请重新预览组卷。",
    );
    expect(wrapper.find(".workbook-preview").exists()).toBe(false);
    const firstKey = vi.mocked(createWorkbookExercise).mock.calls[0]![1];

    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".workbook-preview").exists()).toBe(true);
    await wrapper.find(".workbook-confirm-bar button").trigger("click");
    await flushPromises();

    const calls = vi.mocked(createWorkbookExercise).mock.calls;
    expect(calls).toHaveLength(2);
    expect(calls[1]![1]).not.toBe(firstKey);
    expect(pushMock).toHaveBeenCalledWith({ path: "/exercises/exercise-1" });
  });

  it("手动下移题目会按新题序请求选择预览并更新预览与确认顺序", async () => {
    vi.mocked(previewWorkbook)
      .mockResolvedValueOnce(makePreview())
      .mockResolvedValueOnce(makeSwappedPreview());
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    const first = wrapper.findAll(".workbook-item")[0]!;
    expect(
      first.find('button[aria-label="上移第 1 题"]').attributes("disabled"),
    ).toBeDefined();
    expect(
      wrapper
        .findAll(".workbook-item")[1]!
        .find('button[aria-label="下移第 2 题"]')
        .attributes("disabled"),
    ).toBeDefined();

    await first.find('button[aria-label="下移第 1 题"]').trigger("click");
    await flushPromises();

    expect(previewWorkbook).toHaveBeenLastCalledWith({
      subject_id: "subject-1",
      strategy: "mastery_driven",
      total_count: 15,
      chapter_ids: [],
      knowledge_point_ids: [],
      question_ids: ["q-2", "q-1"],
    });
    const items = wrapper.findAll(".workbook-item");
    expect(items[0]!.text()).toContain("while 循环条件为假时会继续执行循环体。");
    expect(items[1]!.text()).toContain("下列哪个是 for 循环的迭代对象？");
    expect(wrapper.find(".workbook-item-toolbar").text()).toContain("恢复自动组卷");

    await wrapper.find(".workbook-confirm-bar button").trigger("click");
    await flushPromises();
    expect(vi.mocked(createWorkbookExercise).mock.calls[0]![0].question_ids).toEqual([
      "q-2",
      "q-1",
    ]);
  });

  it("移除题目按剩余题序预览，仅剩 1 题时禁用移除", async () => {
    const single = makePreview({
      items: [makePreview().items[0]!],
      report: { ...baseReport, actual_count: 1, shortfall: 14 },
    });
    vi.mocked(previewWorkbook)
      .mockResolvedValueOnce(makePreview())
      .mockResolvedValueOnce(single);
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    await wrapper
      .find('button[aria-label="移除第 2 题"]')
      .trigger("click");
    await flushPromises();

    expect(previewWorkbook).toHaveBeenLastCalledWith({
      subject_id: "subject-1",
      strategy: "mastery_driven",
      total_count: 15,
      chapter_ids: [],
      knowledge_point_ids: [],
      question_ids: ["q-1"],
    });
    expect(wrapper.findAll(".workbook-item")).toHaveLength(1);
    expect(
      wrapper
        .find('button[aria-label="移除第 1 题"]')
        .attributes("disabled"),
    ).toBeDefined();
    expect(wrapper.find(".workbook-preview").text()).toContain("缺口 14 题");
  });

  it("首轮组卷预览加载时展示与最终结构一致的骨架", async () => {
    let resolvePreview!: (value: PaperPreview) => void;
    vi.mocked(previewWorkbook).mockImplementationOnce(
      () =>
        new Promise<PaperPreview>((resolve) => {
          resolvePreview = resolve;
        }),
    );
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await nextTick();
    const skeleton = wrapper.find(".workbook-preview-skeleton");
    expect(skeleton.exists()).toBe(true);
    expect(skeleton.text()).toContain("正在生成组卷预览…");
    expect(wrapper.find(".paper-preview__skeleton").exists()).toBe(true);
    expect(wrapper.find(".workbook-preview").exists()).toBe(false);

    resolvePreview(makePreview());
    await flushPromises();
    expect(wrapper.find(".workbook-preview-skeleton").exists()).toBe(false);
    expect(wrapper.find(".paper-preview__skeleton").exists()).toBe(false);
    expect(wrapper.find(".workbook-preview").exists()).toBe(true);
  });

  it("更新预览期间显示状态并禁用操作与确认，失败保留原预览", async () => {
    let rejectPreview!: (reason: unknown) => void;
    vi.mocked(previewWorkbook)
      .mockResolvedValueOnce(makePreview())
      .mockImplementationOnce(
        () =>
          new Promise<PaperPreview>((_resolve, reject) => {
            rejectPreview = reject;
          }),
      );
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    await wrapper
      .find('button[aria-label="下移第 1 题"]')
      .trigger("click");
    await nextTick();

    expect(wrapper.find(".workbook-updating").text()).toContain(
      "正在更新组卷预览…",
    );
    expect(
      wrapper.find(".workbook-confirm-bar button").attributes("disabled"),
    ).toBeDefined();
    expect(
      wrapper
        .find('button[aria-label="下移第 1 题"]')
        .attributes("disabled"),
    ).toBeDefined();

    rejectPreview(
      new ApiError(409, "PAPER_QUESTION_UNAVAILABLE", "所选题目已不可用"),
    );
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain("所选题目已不可用");
    const items = wrapper.findAll(".workbook-item");
    expect(items).toHaveLength(2);
    expect(items[0]!.text()).toContain("下列哪个是 for 循环的迭代对象？");
    expect(wrapper.find(".workbook-item-toolbar").text()).not.toContain(
      "恢复自动组卷",
    );
    expect(
      wrapper.find(".workbook-confirm-bar button").attributes("disabled"),
    ).toBeUndefined();
  });

  it("打开添加题目加载候选，筛选分页并添加后刷新预览与候选", async () => {
    const candidate = makeCandidate();
    const pageWithOne = makeCandidatePage({ total: 3 });
    const previewWithCandidate = makePreview({
      items: [
        ...makePreview().items,
        candidateToPreviewItem(candidate, 3),
      ],
    });
    vi.mocked(listWorkbookCandidates).mockResolvedValue(pageWithOne);
    vi.mocked(previewWorkbook)
      .mockResolvedValueOnce(makePreview())
      .mockResolvedValueOnce(previewWithCandidate);
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "添加题目")!
      .trigger("click");
    await flushPromises();

    expect(listWorkbookCandidates).toHaveBeenLastCalledWith({
      subject_id: "subject-1",
      strategy: "mastery_driven",
      total_count: 15,
      chapter_ids: [],
      knowledge_point_ids: [],
      question_ids: ["q-1", "q-2"],
      knowledge_point_id: null,
      difficulty: null,
      type: null,
      keyword: null,
      page: 1,
      size: 20,
    });
    const panel = wrapper.find('[aria-label="添加题目"]');
    expect(panel.text()).toContain("下列哪个是 while 循环的正确写法？");
    expect(panel.text()).toContain("第 1/1 页，共 3 题");

    await panel.find("#candidate-kp").setValue("kp-2");
    await panel.find("#candidate-difficulty").setValue("basic");
    await panel.find("#candidate-type").setValue("single_choice");
    await panel.find("#candidate-keyword").setValue("  循环  ");
    await panel
      .findAll("button")
      .find((button) => button.text() === "查询")!
      .trigger("click");
    await flushPromises();

    expect(listWorkbookCandidates).toHaveBeenLastCalledWith(
      expect.objectContaining({
        knowledge_point_id: "kp-2",
        difficulty: "basic",
        type: "single_choice",
        keyword: "循环",
        page: 1,
      }),
    );

    await panel
      .findAll("button")
      .find((button) => button.text() === "添加")!
      .trigger("click");
    await flushPromises();

    expect(previewWorkbook).toHaveBeenLastCalledWith({
      subject_id: "subject-1",
      strategy: "mastery_driven",
      total_count: 15,
      chapter_ids: [],
      knowledge_point_ids: [],
      question_ids: ["q-1", "q-2", "q-3"],
    });
    expect(wrapper.findAll(".workbook-item")).toHaveLength(3);
    expect(listWorkbookCandidates).toHaveBeenLastCalledWith(
      expect.objectContaining({
        question_ids: ["q-1", "q-2", "q-3"],
        page: 1,
      }),
    );
  });

  it("候选分页使用筛选条件并支持加载失败重试", async () => {
    vi.mocked(listWorkbookCandidates)
      .mockRejectedValueOnce(new ApiError(500, "INTERNAL_ERROR", "候选题目加载失败"))
      .mockResolvedValueOnce(
        makeCandidatePage({
          total: 45,
          page: 1,
          items: [makeCandidate({ question_id: "q-3" })],
        }),
      )
      .mockResolvedValueOnce(
        makeCandidatePage({
          total: 45,
          page: 2,
          items: [makeCandidate({ question_id: "q-4", stem: "第二页候选题" })],
        }),
      );
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "添加题目")!
      .trigger("click");
    await flushPromises();

    const panel = wrapper.find('[aria-label="添加题目"]');
    expect(panel.find('[role="alert"]').text()).toContain("候选题目加载失败");
    await panel
      .findAll("button")
      .find((button) => button.text() === "重试")!
      .trigger("click");
    await flushPromises();

    expect(panel.text()).toContain("第 1/3 页，共 45 题");
    await panel
      .findAll("button")
      .find((button) => button.text() === "下一页")!
      .trigger("click");
    await flushPromises();
    expect(listWorkbookCandidates).toHaveBeenLastCalledWith(
      expect.objectContaining({ page: 2 }),
    );
    expect(panel.text()).toContain("第二页候选题");
    expect(panel.text()).toContain("第 2/3 页，共 45 题");
  });

  it("候选面板打开时移除题目会按新的已选题目刷新候选", async () => {
    const single = makePreview({
      items: [makePreview().items[0]!],
      report: { ...baseReport, actual_count: 1, shortfall: 14 },
    });
    vi.mocked(previewWorkbook)
      .mockResolvedValueOnce(makePreview())
      .mockResolvedValueOnce(single);
    vi.mocked(listWorkbookCandidates)
      .mockResolvedValueOnce(makeCandidatePage({ total: 0, items: [] }))
      .mockResolvedValueOnce(
        makeCandidatePage({
          total: 1,
          items: [
            makeCandidate({
              question_id: "q-2",
              stem: "刚被移除的 while 循环题",
            }),
          ],
        }),
      );
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "添加题目")!
      .trigger("click");
    await flushPromises();
    const panel = wrapper.find('[aria-label="添加题目"]');
    expect(panel.text()).toContain("当前条件下没有可添加的题目");

    await wrapper
      .find('button[aria-label="移除第 2 题"]')
      .trigger("click");
    await flushPromises();

    expect(listWorkbookCandidates).toHaveBeenLastCalledWith(
      expect.objectContaining({
        question_ids: ["q-1"],
        page: 1,
      }),
    );
    expect(panel.text()).toContain("刚被移除的 while 循环题");
  });

  it("达到目标题量后禁用添加并提示，恢复自动组卷重新请求自动预览", async () => {
    const full = makePreview({
      total_count: 2,
      report: {
        ...baseReport,
        target_count: 2,
        actual_count: 2,
        shortfall: 0,
        warnings: [],
      },
    });
    const swapped = { ...makeSwappedPreview(), total_count: 2 };
    const restored = makePreview({
      report: {
        ...baseReport,
        target_count: 2,
        actual_count: 2,
        shortfall: 0,
        warnings: [],
      },
    });
    vi.mocked(listWorkbookCandidates).mockResolvedValue(makeCandidatePage());
    vi.mocked(previewWorkbook)
      .mockResolvedValueOnce(full)
      .mockResolvedValueOnce(swapped)
      .mockResolvedValueOnce(restored);
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    await wrapper
      .find('button[aria-label="下移第 1 题"]')
      .trigger("click");
    await flushPromises();
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "添加题目")!
      .trigger("click");
    await flushPromises();

    const panel = wrapper.find('[aria-label="添加题目"]');
    expect(panel.text()).toContain(
      "已达目标题量 2 题，如需添加请先移除题目或调整总题量后重新预览。",
    );
    expect(
      panel
        .findAll("button")
        .find((button) => button.text() === "添加")!
        .attributes("disabled"),
    ).toBeDefined();

    await wrapper
      .findAll("button")
      .find((button) => button.text() === "恢复自动组卷")!
      .trigger("click");
    await flushPromises();

    const lastRequest = vi.mocked(previewWorkbook).mock.calls.at(-1)![0];
    expect(lastRequest).toEqual({
      subject_id: "subject-1",
      strategy: "mastery_driven",
      total_count: 15,
      chapter_ids: [],
      knowledge_point_ids: [],
    });
    expect(lastRequest.question_ids).toBeUndefined();
    expect(wrapper.find(".workbook-item-toolbar").text()).not.toContain(
      "恢复自动组卷",
    );
    expect(wrapper.find('[aria-label="添加题目"]').exists()).toBe(false);
  });

  it("条件变化清空手动标记、候选面板与幂等键", async () => {
    vi.mocked(listWorkbookCandidates).mockResolvedValue(makeCandidatePage());
    vi.mocked(previewWorkbook)
      .mockResolvedValueOnce(makePreview())
      .mockResolvedValueOnce(makeSwappedPreview());
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    await wrapper
      .find('button[aria-label="下移第 1 题"]')
      .trigger("click");
    await flushPromises();
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "添加题目")!
      .trigger("click");
    await flushPromises();
    expect(wrapper.find('[aria-label="添加题目"]').exists()).toBe(true);

    await wrapper
      .find('input[name="workbook-strategy"][value="difficulty_gradient"]')
      .setValue();
    await nextTick();

    expect(wrapper.find(".workbook-preview").exists()).toBe(false);
    expect(wrapper.find('[aria-label="添加题目"]').exists()).toBe(false);

    await wrapper.find("form").trigger("submit");
    await flushPromises();
    const request = vi.mocked(previewWorkbook).mock.calls[2]![0];
    expect(request.question_ids).toBeUndefined();
    expect(wrapper.find(".workbook-item-toolbar").text()).not.toContain(
      "恢复自动组卷",
    );
  });

  it("任一表单条件变化都会清空上次预览", async () => {
    const wrapper = await mountView();
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".workbook-preview").exists()).toBe(true);

    await wrapper
      .find('input[name="workbook-strategy"][value="difficulty_gradient"]')
      .setValue();
    await nextTick();

    expect(wrapper.find(".workbook-preview").exists()).toBe(false);
    // 未预览时右栏只显示居中的说明块与计划题量，不再展示“卷面题量 15 / 15 题”。
    expect(wrapper.find(".paper-preview").exists()).toBe(false);
    const placeholder = wrapper.find(".workbook-preview-placeholder");
    expect(placeholder.exists()).toBe(true);
    expect(placeholder.text()).toContain("配置左侧条件后生成卷面预览");
    expect(placeholder.text()).toContain("计划题量 15 题");
    expect(wrapper.text()).not.toContain("卷面题量");

    await wrapper.find("form").trigger("submit");
    await flushPromises();
    const request = vi.mocked(previewWorkbook).mock.calls[1]![0];
    expect(request.strategy).toBe("difficulty_gradient");
  });
});


describe("WorkbookView 默认题量偏好", () => {
  function setPreferences(count: number, loaded = true): void {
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
        default_question_count: count,
      },
      deletion: null,
    };
    store.loaded = loaded;
  }

  beforeEach(() => {
    vi.resetAllMocks();
    setActivePinia(createPinia());
    vi.mocked(listTree).mockResolvedValue(tree);
  });

  it("prefills the total count and respects user edits", async () => {
    setPreferences(9);
    const wrapper = await mountView();
    const input = wrapper.find("#workbook-total-count");
    expect((input.element as HTMLInputElement).value).toBe("9");

    await input.setValue("12");
    setPreferences(10);
    await nextTick();
    expect((input.element as HTMLInputElement).value).toBe("12");
    wrapper.unmount();
  });

  it("applies preferences that finish loading after mount until edited", async () => {
    setPreferences(15, false);
    const wrapper = await mountView();
    const input = wrapper.find("#workbook-total-count");
    expect((input.element as HTMLInputElement).value).toBe("15");

    setPreferences(7, true);
    await nextTick();
    expect((input.element as HTMLInputElement).value).toBe("7");
    wrapper.unmount();
  });
});
