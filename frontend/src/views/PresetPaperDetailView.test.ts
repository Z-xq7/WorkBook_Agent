import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import type {
  PresetPaperDetail,
  PresetPaperStartResult,
} from "@/api/presetPapers";

const pushMock = vi.hoisted(() => vi.fn());

vi.mock("vue-router", () => ({
  useRoute: () => ({ params: { id: "paper-1" } }),
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("@/api/presetPapers", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/presetPapers")>();
  return {
    ...original,
    getPresetPaper: vi.fn(),
    startPresetPaper: vi.fn(),
  };
});

vi.mock("@/api/workbookExports", () => ({
  exportPresetPaper: vi.fn(),
}));

import { getPresetPaper, startPresetPaper } from "@/api/presetPapers";
import { DEFAULT_PREFERENCES, useUserSettingsStore } from "@/stores/userSettings";
import { exportPresetPaper } from "@/api/workbookExports";
import PresetPaperDetailView from "./PresetPaperDetailView.vue";

const RouterLinkStub = {
  props: ["to"],
  template:
    '<a :data-to="typeof to === \'string\' ? to : (to?.path ?? \'\')"><slot /></a>',
};

function makeDetail(
  overrides: Partial<PresetPaperDetail> = {},
): PresetPaperDetail {
  return {
    id: "paper-1",
    subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
    title: "循环结构专项",
    kind: "kp_drill",
    intro: "覆盖循环基础",
    target_count: 2,
    est_minutes: 4,
    difficulty_ratio: { basic: 100, intermediate: 0, advanced: 0 },
    dominant_difficulty: "basic",
    sort_no: 0,
    attempt_count: 0,
    completed: false,
    latest_attempt: null,
    latest_score: null,
    active_exercise_id: null,
    items: [
      {
        seq: 1,
        question_id: "question-1",
        type: "single_choice",
        stem: "下列哪个是 for 循环关键字？",
        options: [
          { key: "A", text: "for" },
          { key: "B", text: "repeat" },
        ],
        difficulty: "basic",
        bloom_level: "remember",
        knowledge_point_code: "loops.for",
        knowledge_point_name: "for 循环",
      },
      {
        seq: 2,
        question_id: "question-2",
        type: "judge",
        stem: "while 循环条件始终为真会无限执行。",
        options: [],
        difficulty: "basic",
        bloom_level: "understand",
        knowledge_point_code: "loops.while",
        knowledge_point_name: "while 循环",
      },
    ],
    scope: {
      chapter: null,
      knowledge_points: [
        { id: "kp-1", code: "loops.for", name: "for 循环" },
      ],
    },
    replaced_count: 0,
    last_validated_at: null,
    ...overrides,
  };
}

const startResult: PresetPaperStartResult = {
  exercise_id: "exercise-new",
  source: "preset_paper",
  mode: "hybrid",
  item_count: 7,
  append_requested: 5,
  appended_count: 5,
  replaced_count: 0,
  offline_mode: true,
};

function mountView() {
  return mount(PresetPaperDetailView, {
    global: { stubs: { RouterLink: RouterLinkStub } },
  });
}

function startButton(wrapper: ReturnType<typeof mount>) {
  return wrapper
    .findAll("button")
    .find((button) => button.text().startsWith("开始练习") || button.text() === "正在创建…")!;
}

describe("预置卷详情与开练", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(getPresetPaper).mockResolvedValue(makeDetail());
    vi.mocked(startPresetPaper).mockResolvedValue(startResult);
    vi.mocked(exportPresetPaper).mockResolvedValue({
      workbook_id: "workbook-1",
      task_id: "task-1",
    });
  });

  it("加载详情并渲染元数据、范围标签与题目预览", async () => {
    const wrapper = mountView();
    await flushPromises();

    expect(getPresetPaper).toHaveBeenCalledWith("paper-1");
    const text = wrapper.text();
    expect(text).toContain("考点专项");
    expect(text).toContain("循环结构专项");
    expect(text).toContain("Python 程序设计");
    expect(text).toContain("覆盖循环基础");
    expect(text).toContain("2 题");
    expect(text).toContain("4 分钟");
    expect(text).toContain("卷面题量2 / 2 题");
    expect(wrapper.find(".paper-preview").text()).toContain("基础2提高0综合0");
    expect(text).toContain("for 循环（loops.for）");
    expect(text).toContain("本卷为预置题库卷，开练不调用模型，秒开且无生成成本。");
    expect(text).toContain("尚未练习");

    const items = wrapper.findAll('ol[aria-label="预置卷题目列表"] .preset-item');
    expect(items).toHaveLength(2);
    expect(items[0]!.text()).toContain("第 1 题");
    expect(items[0]!.text()).toContain("单选题");
    expect(items[0]!.text()).toContain("下列哪个是 for 循环关键字？");
    expect(items[0]!.text()).toContain("基础");
    expect(items[0]!.text()).toContain("记忆");
    expect(items[0]!.text()).toContain("主考点：loops.for");
    expect(items[0]!.find(".question-stem").exists()).toBe(true);
    expect(items[0]!.find("h3").exists()).toBe(false);
    expect(items[1]!.text()).toContain("判断题");
    expect(items[1]!.text()).toContain("理解");
    expect(wrapper.text()).not.toContain("repeat");
    expect(wrapper.text()).not.toContain("解析");
    expect(wrapper.find(".preset-status-note").exists()).toBe(false);
  });

  it("章节范围显示章节名，模拟卷显示全课程", async () => {
    vi.mocked(getPresetPaper).mockResolvedValue(
      makeDetail({
        kind: "chapter",
        scope: {
          chapter: { id: "chapter-1", code: "loops", name: "循环结构" },
          knowledge_points: [],
        },
      }),
    );
    let wrapper = mountView();
    await flushPromises();
    expect(wrapper.text()).toContain("循环结构");

    vi.mocked(getPresetPaper).mockResolvedValue(
      makeDetail({
        kind: "mock",
        scope: { chapter: null, knowledge_points: [] },
      }),
    );
    wrapper = mountView();
    await flushPromises();
    expect(wrapper.text()).toContain("全课程");
  });

  it("打开修复替换后显示更新提示与最近成绩", async () => {
    vi.mocked(getPresetPaper).mockResolvedValue(
      makeDetail({
        replaced_count: 2,
        completed: true,
        latest_score: {
          correct_count: 3,
          item_count: 5,
          correct_rate: 0.6,
          submitted_at: "2026-12-23T10:00:00Z",
        },
      }),
    );
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find('[role="status"]').text()).toContain(
      "本卷已更新 2 道题。",
    );
    expect(wrapper.text()).toContain("已完成 · 最近成绩 3/5（60%）");
  });

  it("进行中的练习显示提示与继续作答入口", async () => {
    vi.mocked(getPresetPaper).mockResolvedValue(
      makeDetail({ active_exercise_id: "exercise-live" }),
    );
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.text()).toContain("你有一次进行中的练习。");
    expect(
      wrapper.find('a[data-to="/exercises/exercise-live"]').text(),
    ).toContain("继续作答");
  });

  it("追加薄弱题默认勾选 5 题，取消后按 0 题提交", async () => {
    const wrapper = mountView();
    await flushPromises();

    const checkbox = wrapper.find('input[name="append_weak"]');
    expect((checkbox.element as HTMLInputElement).checked).toBe(true);
    const countInput = wrapper.find("#preset-append-count");
    expect((countInput.element as HTMLInputElement).value).toBe("5");
    expect(startButton(wrapper).text()).toBe("开始练习（预置 + 5 道薄弱题）");

    await checkbox.setValue(false);
    expect(wrapper.find("#preset-append-count").exists()).toBe(false);
    expect(startButton(wrapper).text()).toBe("开始练习");

    await startButton(wrapper).trigger("click");
    await flushPromises();
    expect(startPresetPaper).toHaveBeenLastCalledWith(
      "paper-1",
      0,
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
    expect(pushMock).toHaveBeenCalledWith("/exercises/exercise-new");
  });

  it("追加题量越界或非整数时提示并禁用开始按钮", async () => {
    const wrapper = mountView();
    await flushPromises();

    await wrapper.find("#preset-append-count").setValue("0");
    expect(startButton(wrapper).text()).toBe("开始练习");
    expect(wrapper.find(".field-error").exists()).toBe(false);

    for (const invalid of ["11", "-1", "3.5", ""]) {
      await wrapper.find("#preset-append-count").setValue(invalid);
      expect(wrapper.find(".field-error").text()).toContain(
        "追加题量须为 0 到 10 的整数。",
      );
      expect(startButton(wrapper).attributes("disabled")).toBeDefined();
    }

    await wrapper.find("#preset-append-count").setValue("10");
    expect(wrapper.find(".field-error").exists()).toBe(false);
    expect(startButton(wrapper).text()).toBe("开始练习（预置 + 10 道薄弱题）");
    expect(startButton(wrapper).attributes("disabled")).toBeUndefined();
  });

  it("开练失败复用同一幂等键，条件变化后换新键", async () => {
    vi.mocked(startPresetPaper)
      .mockRejectedValueOnce(new ApiError(409, "IDEMPOTENCY_KEY_CONFLICT", "请求与首次不一致"))
      .mockResolvedValueOnce(startResult)
      .mockResolvedValueOnce(startResult);
    const wrapper = mountView();
    await flushPromises();

    await startButton(wrapper).trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("请求与首次不一致");
    expect(pushMock).not.toHaveBeenCalled();

    await startButton(wrapper).trigger("click");
    await flushPromises();
    const firstKey = vi.mocked(startPresetPaper).mock.calls[0]?.[2];
    const secondKey = vi.mocked(startPresetPaper).mock.calls[1]?.[2];
    expect(secondKey).toBe(firstKey);

    await wrapper.find("#preset-append-count").setValue("2");
    await startButton(wrapper).trigger("click");
    await flushPromises();
    const thirdKey = vi.mocked(startPresetPaper).mock.calls[2]?.[2];
    expect(thirdKey).not.toBe(firstKey);

    expect(startPresetPaper).toHaveBeenLastCalledWith("paper-1", 2, thirdKey);
    expect(pushMock).toHaveBeenCalledWith("/exercises/exercise-new");
  });

  it("PRESET_PAPER_UNAVAILABLE 时清空幂等键并重新加载详情", async () => {
    vi.mocked(startPresetPaper)
      .mockRejectedValueOnce(
        new ApiError(
          409,
          "PRESET_PAPER_UNAVAILABLE",
          "该预置卷存在无法替换的失效题，已自动下架待维护。",
        ),
      )
      .mockResolvedValueOnce(startResult);
    vi.mocked(getPresetPaper)
      .mockResolvedValueOnce(makeDetail())
      .mockResolvedValueOnce(makeDetail({ replaced_count: 1 }));
    const wrapper = mountView();
    await flushPromises();
    expect(getPresetPaper).toHaveBeenCalledTimes(1);

    await startButton(wrapper).trigger("click");
    await flushPromises();

    expect(getPresetPaper).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain("本卷已更新 1 道题。");
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "该预置卷存在无法替换的失效题，已自动下架待维护。",
    );

    await startButton(wrapper).trigger("click");
    await flushPromises();
    const firstKey = vi.mocked(startPresetPaper).mock.calls[0]?.[2];
    const secondKey = vi.mocked(startPresetPaper).mock.calls[1]?.[2];
    expect(secondKey).not.toBe(firstKey);
  });

  it("详情加载失败展示错误信息并支持重试", async () => {
    vi.mocked(getPresetPaper)
      .mockRejectedValueOnce(
        new ApiError(404, "PRESET_PAPER_NOT_FOUND", "预置练习卷不存在或未上架"),
      )
      .mockResolvedValueOnce(makeDetail());
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain(
      "预置练习卷不存在或未上架",
    );
    expect(wrapper.find('a[data-to="/preset-papers"]').exists()).toBe(true);

    const retry = wrapper.findAll("button").find((button) => button.text() === "重试")!;
    await retry.trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.text()).toContain("循环结构专项");
  });

  it("空卷显示空态并禁用开始按钮", async () => {
    vi.mocked(getPresetPaper).mockResolvedValue(makeDetail({ items: [] }));
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.text()).toContain("本卷暂无题目。");
    expect(wrapper.find('ol[aria-label="预置卷题目列表"]').exists()).toBe(false);
    const button = wrapper
      .findAll("button")
      .find((item) => item.text().startsWith("开始练习"))!;
    expect(button.attributes("disabled")).toBeDefined();
  });

  it("提交中按钮禁用并显示正在创建", async () => {
    let resolveStart: (value: PresetPaperStartResult) => void = () => {};
    vi.mocked(startPresetPaper).mockReturnValue(
      new Promise<PresetPaperStartResult>((resolve) => {
        resolveStart = resolve;
      }),
    );
    const wrapper = mountView();
    await flushPromises();

    await startButton(wrapper).trigger("click");
    const pending = wrapper
      .findAll("button")
      .find((item) => item.text() === "正在创建…")!;
    expect(pending.attributes("disabled")).toBeDefined();
    expect(startPresetPaper).toHaveBeenCalledTimes(1);

    await startButton(wrapper).trigger("click");
    expect(startPresetPaper).toHaveBeenCalledTimes(1);

    resolveStart(startResult);
    await flushPromises();
    expect(pushMock).toHaveBeenCalledWith("/exercises/exercise-new");
  });

  it("默认仅勾选 PDF 并校验至少选择一种导出格式", async () => {
    const wrapper = mountView();
    await flushPromises();
    const word = wrapper.find('input[name="export_docx"]');
    const pdf = wrapper.find('input[name="export_pdf"]');
    const markdown = wrapper.find('input[name="export_markdown"]');
    expect((word.element as HTMLInputElement).checked).toBe(false);
    expect((pdf.element as HTMLInputElement).checked).toBe(true);
    expect((markdown.element as HTMLInputElement).checked).toBe(false);
    const findExport = () =>
      wrapper.findAll("button").find((item) => item.text().startsWith("导出练习册"))!;
    expect(findExport().attributes("disabled")).toBeUndefined();

    await pdf.setValue(false);
    expect(wrapper.text()).toContain("请至少选择一种导出格式。");
    expect(findExport().attributes("disabled")).toBeDefined();

    await word.setValue(true);
    await markdown.setValue(true);
    expect(wrapper.text()).not.toContain("请至少选择一种导出格式。");
    expect(findExport().attributes("disabled")).toBeUndefined();
  });

  it("提交导出请求后跳转导出记录，失败重试复用幂等键且格式变化换新键", async () => {
    vi.mocked(exportPresetPaper)
      .mockRejectedValueOnce(new ApiError(500, "INTERNAL_ERROR", "服务暂时不可用"))
      .mockResolvedValueOnce({ workbook_id: "workbook-1", task_id: "task-1" })
      .mockResolvedValueOnce({ workbook_id: "workbook-2", task_id: "task-2" });
    const wrapper = mountView();
    await flushPromises();
    const findExport = () =>
      wrapper.findAll("button").find((item) => item.text().startsWith("导出练习册"))!;

    await findExport().trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain("服务暂时不可用");
    expect(pushMock).not.toHaveBeenCalled();

    await findExport().trigger("click");
    await flushPromises();
    expect(pushMock).toHaveBeenCalledWith("/workbooks");
    const firstKey = vi.mocked(exportPresetPaper).mock.calls[0]?.[2];
    const secondKey = vi.mocked(exportPresetPaper).mock.calls[1]?.[2];
    expect(firstKey).toMatch(/^[A-Za-z0-9_-]{16,64}$/);
    expect(secondKey).toBe(firstKey);
    expect(vi.mocked(exportPresetPaper).mock.calls[1]?.[1]).toEqual(["pdf"]);

    await wrapper.find('input[name="export_pdf"]').setValue(false);
    await wrapper.find('input[name="export_docx"]').setValue(true);
    await wrapper.find('input[name="export_markdown"]').setValue(true);
    await findExport().trigger("click");
    await flushPromises();
    const thirdKey = vi.mocked(exportPresetPaper).mock.calls[2]?.[2];
    expect(thirdKey).not.toBe(firstKey);
    expect(vi.mocked(exportPresetPaper).mock.calls[2]?.[1]).toEqual([
      "docx",
      "markdown",
    ]);
  });

  it("PRESET_PAPER_UNAVAILABLE 时清空导出幂等键并重新加载详情", async () => {
    vi.mocked(exportPresetPaper)
      .mockRejectedValueOnce(
        new ApiError(409, "PRESET_PAPER_UNAVAILABLE", "预置卷已下架待维护"),
      )
      .mockResolvedValueOnce({ workbook_id: "workbook-1", task_id: "task-1" });
    vi.mocked(getPresetPaper)
      .mockResolvedValueOnce(makeDetail())
      .mockResolvedValueOnce(makeDetail({ replaced_count: 1 }));
    const wrapper = mountView();
    await flushPromises();
    const findExport = () =>
      wrapper.findAll("button").find((item) => item.text().startsWith("导出练习册"))!;

    await findExport().trigger("click");
    await flushPromises();
    expect(getPresetPaper).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[role="alert"]').text()).toContain("预置卷已下架待维护");
    expect(wrapper.text()).toContain("本卷已更新 1 道题。");

    await findExport().trigger("click");
    await flushPromises();
    const firstKey = vi.mocked(exportPresetPaper).mock.calls[0]?.[2];
    const secondKey = vi.mocked(exportPresetPaper).mock.calls[1]?.[2];
    expect(secondKey).not.toBe(firstKey);
    expect(pushMock).toHaveBeenCalledWith("/workbooks");
  });

  it("导出遇预置卷不可用且详情重新加载失败时保留原始提示", async () => {
    vi.mocked(exportPresetPaper).mockRejectedValueOnce(
      new ApiError(409, "PRESET_PAPER_UNAVAILABLE", "预置卷已下架待维护"),
    );
    vi.mocked(getPresetPaper)
      .mockResolvedValueOnce(makeDetail())
      .mockRejectedValueOnce(
        new ApiError(404, "PRESET_PAPER_NOT_FOUND", "预置练习卷不存在或未上架"),
      );
    const wrapper = mountView();
    await flushPromises();
    const findExport = () =>
      wrapper.findAll("button").find((item) => item.text().startsWith("导出练习册"))!;

    await findExport().trigger("click");
    await flushPromises();

    expect(getPresetPaper).toHaveBeenCalledTimes(2);
    const alert = wrapper.find('[role="alert"]');
    expect(alert.text()).toContain("预置卷已下架待维护");
    expect(alert.text()).toContain("请返回预置书架刷新。");
    expect(wrapper.text()).toContain("返回预置书架");
  });

  it("开练遇预置卷不可用且详情重新加载失败时保留原始提示", async () => {
    vi.mocked(startPresetPaper).mockRejectedValueOnce(
      new ApiError(
        409,
        "PRESET_PAPER_UNAVAILABLE",
        "该预置卷存在无法替换的失效题，已自动下架待维护。",
      ),
    );
    vi.mocked(getPresetPaper)
      .mockResolvedValueOnce(makeDetail())
      .mockRejectedValueOnce(
        new ApiError(404, "PRESET_PAPER_NOT_FOUND", "预置练习卷不存在或未上架"),
      );
    const wrapper = mountView();
    await flushPromises();

    await startButton(wrapper).trigger("click");
    await flushPromises();

    expect(getPresetPaper).toHaveBeenCalledTimes(2);
    const alert = wrapper.find('[role="alert"]');
    expect(alert.text()).toContain("该预置卷存在无法替换的失效题，已自动下架待维护。");
    expect(alert.text()).toContain("请返回预置书架刷新。");
  });
});


describe("预置卷详情导出默认格式不受用户偏好影响", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    setActivePinia(createPinia());
    vi.mocked(getPresetPaper).mockResolvedValue(makeDetail());
    vi.mocked(startPresetPaper).mockResolvedValue(startResult);
    vi.mocked(exportPresetPaper).mockResolvedValue({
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
    const wrapper = mountView();
    await flushPromises();
    const word = wrapper.find('input[name="export_docx"]');
    const pdf = wrapper.find('input[name="export_pdf"]');
    const markdown = wrapper.find('input[name="export_markdown"]');
    expect((word.element as HTMLInputElement).checked).toBe(false);
    expect((pdf.element as HTMLInputElement).checked).toBe(true);
    expect((markdown.element as HTMLInputElement).checked).toBe(false);
    const button = wrapper
      .findAll("button")
      .find((item) => item.text().startsWith("导出练习册"))!;
    await button.trigger("click");
    await flushPromises();
    expect(exportPresetPaper).toHaveBeenCalledWith(
      "paper-1",
      ["pdf"],
      expect.stringMatching(/^[A-Za-z0-9_-]{16,64}$/),
    );
    wrapper.unmount();
  });
});
