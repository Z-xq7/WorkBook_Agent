import { flushPromises, mount } from "@vue/test-utils";
import type { DOMWrapper, VueWrapper } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import type {
  PresetPaperAdminDetail,
  PresetPaperAdminPage,
  PresetPaperAdminSummary,
} from "@/api/presetPapers";

const pushMock = vi.hoisted(() => vi.fn());
const routeState = vi.hoisted(() => ({ query: {} as Record<string, string> }));

vi.mock("vue-router", () => ({
  useRouter: () => ({ push: pushMock }),
  useRoute: () => ({ query: routeState.query }),
}));

vi.mock("@/api/knowledge", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/knowledge")>();
  return { ...original, listTree: vi.fn() };
});

vi.mock("@/api/presetPapers", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/presetPapers")>();
  return {
    ...original,
    listAdminPresetPapers: vi.fn(),
    copyAdminPresetPaper: vi.fn(),
    validateAdminPresetPaper: vi.fn(),
    publishAdminPresetPaper: vi.fn(),
    offlineAdminPresetPaper: vi.fn(),
    deleteAdminPresetPaper: vi.fn(),
  };
});

import { listTree } from "@/api/knowledge";
import {
  copyAdminPresetPaper,
  deleteAdminPresetPaper,
  listAdminPresetPapers,
  offlineAdminPresetPaper,
  publishAdminPresetPaper,
  validateAdminPresetPaper,
} from "@/api/presetPapers";
import PresetManagementView from "./PresetManagementView.vue";

const RouterLinkStub = {
  props: ["to"],
  template:
    '<a :data-to="typeof to === \'string\' ? to : (to?.path ?? \'\')"><slot /></a>',
};

function makePaper(
  overrides: Partial<PresetPaperAdminSummary> = {},
): PresetPaperAdminSummary {
  return {
    id: "paper-draft",
    subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
    title: "循环结构专项",
    kind: "kp_drill",
    question_type: null,
    target_count: 5,
    item_count: 5,
    difficulty_ratio: { basic: 100, intermediate: 0, advanced: 0 },
    status: "draft",
    version: 2,
    sort_no: 3,
    est_minutes: 10,
    last_validated_at: null,
    updated_at: "2026-12-23T08:00:00Z",
    ...overrides,
  };
}

function makePage(
  items: PresetPaperAdminSummary[],
  overrides: Partial<PresetPaperAdminPage> = {},
): PresetPaperAdminPage {
  return { items, total: items.length, page: 1, size: 20, ...overrides };
}

const publishedPaper = makePaper({
  id: "paper-pub",
  title: "期末模拟卷",
  kind: "mock",
  status: "published",
  version: 4,
  target_count: 30,
  item_count: 30,
  est_minutes: 60,
  difficulty_ratio: { basic: 50, intermediate: 35, advanced: 15 },
  last_validated_at: "2026-12-23T09:30:00Z",
});

function makeDetail(
  overrides: Partial<PresetPaperAdminDetail> = {},
): PresetPaperAdminDetail {
  return {
    id: "paper-draft",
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
    intro: null,
    sort_no: 3,
    status: "draft",
    version: 2,
    last_validated_at: null,
    created_at: "2026-12-23T08:00:00Z",
    updated_at: "2026-12-23T08:00:00Z",
    items: [],
    validation: { passed: true, issues: [], checks: {} },
    validity: { replaced_count: 0, invalid_count: 0 },
    replaced_count: 0,
    invalid_count: 0,
    ...overrides,
  };
}

function mountView() {
  return mount(PresetManagementView, {
    global: { stubs: { RouterLink: RouterLinkStub } },
  });
}

function cardByTitle(
  wrapper: ReturnType<typeof mount>,
  title: string,
) {
  return wrapper
    .findAll(".preset-admin-card")
    .find((card) => card.find("h2").text() === title)!;
}

function buttonByText(
  container: VueWrapper | DOMWrapper<Element>,
  text: string,
): DOMWrapper<HTMLButtonElement> {
  const button = container
    .findAll("button")
    .find((item) => item.text() === text);
  if (!button) {
    throw new Error(`未找到按钮：${text}`);
  }
  return button as DOMWrapper<HTMLButtonElement>;
}

describe("预置练习册管理", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    routeState.query = {};
    vi.mocked(listTree).mockResolvedValue({
      subjects: [
        {
          id: "subject-1",
          code: "python",
          name: "Python 程序设计",
          description: null,
          sort_order: 0,
          is_active: true,
          chapters: [],
        },
      ],
      relations: [],
    });
    vi.mocked(listAdminPresetPapers).mockResolvedValue(
      makePage([makePaper(), publishedPaper]),
    );
    vi.mocked(copyAdminPresetPaper).mockResolvedValue(
      makeDetail({ id: "paper-copy", title: "循环结构专项（副本）" }),
    );
    vi.mocked(validateAdminPresetPaper).mockResolvedValue(makeDetail());
    vi.mocked(publishAdminPresetPaper).mockResolvedValue(
      makeDetail({ status: "published", version: 3 }),
    );
    vi.mocked(offlineAdminPresetPaper).mockResolvedValue(
      makeDetail({ id: "paper-pub", status: "offline", version: 5 }),
    );
    vi.mocked(deleteAdminPresetPaper).mockResolvedValue(undefined);
  });

  it("加载成功展示卡片元数据，并按状态显隐操作按钮", async () => {
    let resolvePage: (value: PresetPaperAdminPage) => void = () => {};
    vi.mocked(listAdminPresetPapers).mockReturnValue(
      new Promise<PresetPaperAdminPage>((resolve) => {
        resolvePage = resolve;
      }),
    );
    const wrapper = mountView();
    expect(wrapper.find('[role="status"]').text()).toContain(
      "正在加载预置卷…",
    );
    resolvePage(makePage([makePaper(), publishedPaper]));
    await flushPromises();

    expect(wrapper.find("h1").text()).toBe("预置卷管理");
    expect(wrapper.text()).not.toContain("预置练习册管理");
    expect(
      wrapper.find('a[data-to="/admin/preset-papers/new"]').exists(),
    ).toBe(true);

    const draft = cardByTitle(wrapper, "循环结构专项");
    const draftText = draft.text();
    expect(draftText).toContain("考点专项");
    expect(draftText).toContain("Python 程序设计");
    expect(draftText).toContain("草稿");
    expect(draftText).toContain("5 题（已选 5 题）");
    expect(draftText).toContain("10 分钟");
    expect(draftText).toContain("基础 100% / 提高 0% / 综合 0%");
    expect(draftText).toContain("v2");
    expect(draftText).toContain("排序");
    expect(draftText).toContain("尚未校验");
    expect(draft.find('a[data-to="/admin/preset-papers/paper-draft"]').exists()).toBe(
      true,
    );
    const draftButtons = draft.findAll("button").map((button) => button.text());
    expect(draftButtons).toEqual(["复制改卷", "校验", "上架", "删除"]);

    const published = cardByTitle(wrapper, "期末模拟卷");
    expect(published.text()).toContain("已上架");
    expect(published.text()).toContain("期末模拟");
    expect(published.find('a[data-to="/admin/preset-papers/paper-pub"]').exists()).toBe(
      false,
    );
    const publishedButtons = published
      .findAll("button")
      .map((button) => button.text());
    expect(publishedButtons).toEqual(["复制改卷", "校验", "下架"]);
  });

  it("加载失败展示错误并支持重新加载，空态提供新建入口", async () => {
    vi.mocked(listAdminPresetPapers)
      .mockRejectedValueOnce(new ApiError(500, "INTERNAL", "管理列表暂不可用"))
      .mockResolvedValueOnce(makePage([]));
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain("管理列表暂不可用");
    await buttonByText(wrapper, "重新加载").trigger("click");
    await flushPromises();

    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.text()).toContain("当前条件下暂无预置卷。");
    expect(
      wrapper.find('.preset-empty a[data-to="/admin/preset-papers/new"]').exists(),
    ).toBe(true);
  });

  it("筛选条件变化与搜索提交都会携带查询参数", async () => {
    const wrapper = mountView();
    await flushPromises();
    expect(listAdminPresetPapers).toHaveBeenCalledWith({
      subject_id: "",
      kind: "",
      status: "",
      search: "",
      page: 1,
      size: 20,
    });

    await wrapper.find("#preset-admin-subject").setValue("subject-1");
    await flushPromises();
    expect(listAdminPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({ subject_id: "subject-1", page: 1 }),
    );

    await wrapper.find("#preset-admin-kind").setValue("mock");
    await flushPromises();
    expect(listAdminPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({ kind: "mock", page: 1 }),
    );

    await wrapper.find("#preset-admin-status").setValue("published");
    await flushPromises();
    expect(listAdminPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({ status: "published", page: 1 }),
    );

    const callsBeforeTyping = vi.mocked(listAdminPresetPapers).mock.calls.length;
    await wrapper.find("#preset-admin-search").setValue("循环");
    await flushPromises();
    expect(listAdminPresetPapers).toHaveBeenCalledTimes(callsBeforeTyping);

    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(listAdminPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({
        subject_id: "subject-1",
        kind: "mock",
        status: "published",
        search: "循环",
        page: 1,
      }),
    );
  });

  it("校验按结果展示不同提示并刷新列表", async () => {
    vi.mocked(validateAdminPresetPaper)
      .mockResolvedValueOnce(
        makeDetail({
          status: "maintenance",
          validity: { replaced_count: 1, invalid_count: 2 },
          replaced_count: 1,
          invalid_count: 2,
          validation: {
            passed: false,
            issues: [
              { code: "question_unavailable", message: "第 2 题不可用：题目已删除。", question_ids: [] },
              { code: "question_unavailable", message: "第 3 题不可用：题目已删除。", question_ids: [] },
            ],
            checks: {},
          },
        }),
      )
      .mockResolvedValueOnce(makeDetail())
      .mockResolvedValueOnce(
        makeDetail({
          validation: {
            passed: false,
            issues: [
              { code: "count_mismatch", message: "题量不符：目标 5 题，当前 3 题。", question_ids: [] },
              { code: "difficulty_deviation", message: "难度配比偏差过大。", question_ids: [] },
            ],
            checks: {},
          },
        }),
      );
    const wrapper = mountView();
    await flushPromises();

    await buttonByText(cardByTitle(wrapper, "循环结构专项"), "校验").trigger("click");
    await flushPromises();
    expect(validateAdminPresetPaper).toHaveBeenLastCalledWith("paper-draft");
    expect(wrapper.find('[role="status"]').text()).toContain(
      "已更新 1 道题，仍有 2 道不可用题。",
    );
    expect(listAdminPresetPapers).toHaveBeenCalledTimes(2);

    await buttonByText(cardByTitle(wrapper, "循环结构专项"), "校验").trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="status"]').text()).toContain("校验完成，全部通过。");

    await buttonByText(cardByTitle(wrapper, "循环结构专项"), "校验").trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="status"]').text()).toContain(
      "校验完成，发现 2 个问题。",
    );
    expect(listAdminPresetPapers).toHaveBeenCalledTimes(4);
  });

  it("上架成功提示并刷新列表，提交中禁用按钮", async () => {
    let resolvePublish: (value: PresetPaperAdminDetail) => void = () => {};
    vi.mocked(publishAdminPresetPaper).mockReturnValue(
      new Promise<PresetPaperAdminDetail>((resolve) => {
        resolvePublish = resolve;
      }),
    );
    const wrapper = mountView();
    await flushPromises();

    const card = cardByTitle(wrapper, "循环结构专项");
    const publishButton = buttonByText(card, "上架");
    await publishButton.trigger("click");

    const pendingButton = buttonByText(card, "处理中…");
    expect(pendingButton.attributes("disabled")).toBeDefined();
    expect(wrapper.find('[role="status"]').exists()).toBe(false);
    await pendingButton.trigger("click");
    expect(publishAdminPresetPaper).toHaveBeenCalledTimes(1);
    expect(publishAdminPresetPaper).toHaveBeenCalledWith("paper-draft", 2);

    resolvePublish(makeDetail({ status: "published", version: 3 }));
    await flushPromises();
    expect(wrapper.find('[role="status"]').text()).toContain("已上架");
    expect(listAdminPresetPapers).toHaveBeenCalledTimes(2);
  });

  it("上架 422 展示问题列表，版本冲突提示并刷新列表", async () => {
    vi.mocked(publishAdminPresetPaper)
      .mockRejectedValueOnce(
        new ApiError(
          422,
          "PRESET_PAPER_INVALID",
          "预置卷未通过校验，请先处理问题",
          "",
          {
            issues: [
              {
                code: "count_mismatch",
                message: "题量不符：目标 5 题，当前 3 题。",
                question_ids: [],
                details: null,
              },
              {
                code: "difficulty_deviation",
                message: "难度配比偏差过大。",
                question_ids: [],
                details: null,
              },
            ],
          },
        ),
      )
      .mockRejectedValueOnce(
        new ApiError(
          409,
          "PRESET_PAPER_VERSION_CONFLICT",
          "预置卷版本已变化，请刷新后重试",
        ),
      );
    const wrapper = mountView();
    await flushPromises();

    await buttonByText(cardByTitle(wrapper, "循环结构专项"), "上架").trigger("click");
    await flushPromises();
    const alert = wrapper.find('[role="alert"]');
    expect(alert.text()).toContain("题量不符：目标 5 题，当前 3 题。");
    expect(alert.text()).toContain("难度配比偏差过大。");
    expect(listAdminPresetPapers).toHaveBeenCalledTimes(1);

    await buttonByText(cardByTitle(wrapper, "循环结构专项"), "上架").trigger("click");
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "预置卷版本已变化，请刷新后重试",
    );
    expect(listAdminPresetPapers).toHaveBeenCalledTimes(2);
  });

  it("下架携带版本提示已下架，复制后跳转新卷编辑页", async () => {
    const wrapper = mountView();
    await flushPromises();

    await buttonByText(cardByTitle(wrapper, "期末模拟卷"), "下架").trigger("click");
    await flushPromises();
    expect(offlineAdminPresetPaper).toHaveBeenCalledWith("paper-pub", 4);
    expect(wrapper.find('[role="status"]').text()).toContain("已下架");

    await buttonByText(cardByTitle(wrapper, "循环结构专项"), "复制改卷").trigger(
      "click",
    );
    await flushPromises();
    expect(copyAdminPresetPaper).toHaveBeenCalledWith("paper-draft");
    expect(pushMock).toHaveBeenCalledWith("/admin/preset-papers/paper-copy");
  });

  it("删除需站内确认，取消不请求，确认后删除刷新，占用时提示错误", async () => {
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    const dialog = () => document.body.querySelector<HTMLElement>(".confirm-dialog");
    const dialogButton = (name: string) =>
      Array.from(dialog()?.querySelectorAll<HTMLButtonElement>("button") ?? []).find(
        (button) => button.textContent?.trim() === name,
      );
    const wrapper = mountView();
    await flushPromises();

    await buttonByText(cardByTitle(wrapper, "循环结构专项"), "删除").trigger("click");
    await flushPromises();
    expect(dialog()?.textContent).toContain("确定删除这份预置卷吗？");
    expect(dialog()?.textContent).toContain("删除后不可恢复");
    expect(confirmSpy).not.toHaveBeenCalled();
    dialogButton("取消")?.click();
    await flushPromises();
    expect(dialog()).toBeNull();
    expect(deleteAdminPresetPaper).not.toHaveBeenCalled();

    await buttonByText(cardByTitle(wrapper, "循环结构专项"), "删除").trigger("click");
    await flushPromises();
    dialogButton("删除")?.click();
    await flushPromises();
    expect(dialog()).toBeNull();
    expect(deleteAdminPresetPaper).toHaveBeenCalledWith("paper-draft");
    expect(wrapper.find('[role="status"]').text()).toContain("已删除");
    expect(listAdminPresetPapers).toHaveBeenCalledTimes(2);

    vi.mocked(deleteAdminPresetPaper).mockRejectedValueOnce(
      new ApiError(
        409,
        "PRESET_PAPER_IN_USE",
        "已上架或已有练习记录的预置卷不能删除",
      ),
    );
    await buttonByText(cardByTitle(wrapper, "循环结构专项"), "删除").trigger("click");
    await flushPromises();
    dialogButton("删除")?.click();
    await flushPromises();
    expect(wrapper.find('[role="alert"]').text()).toContain(
      "已上架或已有练习记录的预置卷不能删除",
    );
    confirmSpy.mockRestore();
    wrapper.unmount();
  });

  it("分页按钮请求对应页码", async () => {
    vi.mocked(listAdminPresetPapers).mockImplementation(async (params = {}) =>
      makePage([makePaper()], {
        total: 45,
        page: params.page ?? 1,
        size: 20,
      }),
    );
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find(".pagination").text()).toContain("第 1 / 3 页 · 共 45 份");
    await buttonByText(wrapper.find(".pagination"), "下一页").trigger("click");
    await flushPromises();
    expect(listAdminPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({ page: 2 }),
    );
  });

  it("支持从地址栏 status=maintenance 进入并按维护中筛选", async () => {
    routeState.query = { status: "maintenance" };
    const wrapper = mountView();
    await flushPromises();

    expect(listAdminPresetPapers).toHaveBeenCalledWith({
      subject_id: "",
      kind: "",
      status: "maintenance",
      search: "",
      page: 1,
      size: 20,
    });
    const activeTab = wrapper
      .findAll(".preset-status-tabs [role='tab']")
      .find((tab) => tab.attributes("aria-selected") === "true");
    expect(activeTab?.text()).toContain("待维护");
    wrapper.unmount();
  });

  it("地址栏 status 非法时按全部处理", async () => {
    routeState.query = { status: "unknown" };
    const wrapper = mountView();
    await flushPromises();

    expect(listAdminPresetPapers).toHaveBeenCalledWith(
      expect.objectContaining({ status: "" }),
    );
    wrapper.unmount();
  });
});
