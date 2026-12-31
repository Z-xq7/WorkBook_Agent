import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import type {
  PresetPaperPage,
  PresetPaperSummary,
} from "@/api/presetPapers";

vi.mock("@/api/knowledge", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/knowledge")>();
  return { ...original, listTree: vi.fn() };
});

vi.mock("@/api/presetPapers", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/presetPapers")>();
  return { ...original, listPresetPapers: vi.fn() };
});

import { listTree } from "@/api/knowledge";
import { listPresetPapers } from "@/api/presetPapers";
import PresetShelfView from "./PresetShelfView.vue";

const RouterLinkStub = {
  props: ["to"],
  template:
    '<a :data-to="typeof to === \'string\' ? to : (to?.path ?? \'\')"><slot /></a>',
};

function makePaper(
  overrides: Partial<PresetPaperSummary> = {},
): PresetPaperSummary {
  return {
    id: "paper-1",
    subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
    title: "循环结构专项",
    kind: "kp_drill",
    intro: "覆盖循环基础",
    target_count: 5,
    est_minutes: 10,
    difficulty_ratio: { basic: 100, intermediate: 0, advanced: 0 },
    dominant_difficulty: "basic",
    sort_no: 0,
    attempt_count: 0,
    completed: false,
    latest_attempt: null,
    latest_score: null,
    active_exercise_id: null,
    ...overrides,
  };
}

function makePage(
  items: PresetPaperSummary[],
  overrides: Partial<PresetPaperPage> = {},
): PresetPaperPage {
  return { items, total: items.length, page: 1, size: 12, ...overrides };
}

function mountView() {
  return mount(PresetShelfView, {
    global: { stubs: { RouterLink: RouterLinkStub } },
  });
}

describe("预置练习册书架", () => {
  beforeEach(() => {
    vi.resetAllMocks();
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
    });
  });

  it("加载中显示状态提示，完成后渲染卡片元数据与进度", async () => {
    let resolvePage: (value: PresetPaperPage) => void = () => {};
    vi.mocked(listPresetPapers).mockReturnValue(
      new Promise<PresetPaperPage>((resolve) => {
        resolvePage = resolve;
      }),
    );
    const wrapper = mountView();
    expect(wrapper.find('[role="status"]').text()).toContain(
      "正在加载预置练习册…",
    );

    resolvePage(
      makePage([
        makePaper({
          completed: true,
          attempt_count: 2,
          active_exercise_id: "exercise-live",
          latest_attempt: {
            exercise_id: "exercise-live",
            mode: "hybrid",
            exercise_status: "ongoing",
            correct_count: null,
            correct_rate: null,
            submitted_at: null,
            created_at: "2026-12-23T10:00:00Z",
          },
          latest_score: {
            correct_count: 4,
            item_count: 5,
            correct_rate: 0.8,
            submitted_at: "2026-12-23T10:30:00Z",
          },
        }),
        makePaper({
          id: "paper-done",
          title: "循环结构巩固卷",
          completed: true,
          attempt_count: 1,
          latest_score: {
            correct_count: 4,
            item_count: 5,
            correct_rate: 0.8,
            submitted_at: "2026-12-22T10:30:00Z",
          },
        }),
        makePaper({
          id: "paper-2",
          title: "期末模拟卷",
          kind: "mock",
          intro: null,
          target_count: 30,
          est_minutes: 60,
          difficulty_ratio: { basic: 50, intermediate: 35, advanced: 15 },
          dominant_difficulty: "basic",
        }),
      ]),
    );
    await flushPromises();

    expect(wrapper.find('[role="status"]').exists()).toBe(false);
    const cards = wrapper.findAll(".preset-card");
    expect(cards).toHaveLength(3);

    const first = cards[0]!.text();
    expect(first).toContain("考点专项");
    expect(first).toContain("循环结构专项");
    expect(first).toContain("Python 程序设计");
    expect(first).toContain("覆盖循环基础");
    expect(first).toContain("共 5 题 · 预计 10 分钟");
    expect(first).toContain("基础 100% / 提高 0% / 综合 0%");
    expect(first).toContain("进行中");
    expect(
      wrapper.find('.preset-card a[data-to="/exercises/exercise-live"]').exists(),
    ).toBe(true);
    expect(
      wrapper.find('.preset-card a[data-to="/preset-papers/paper-1"]').exists(),
    ).toBe(true);

    const second = cards[1]!.text();
    expect(second).toContain("已完成 · 最近成绩 4/5（80%）");
    expect(second).not.toContain("继续作答");

    const third = cards[2]!.text();
    expect(third).toContain("期末模拟");
    expect(third).toContain("尚未练习");
    expect(third).not.toContain("继续作答");
    expect(third).not.toContain("最近成绩");
  });

  it("最新练习已放弃且未完成时显示已放弃", async () => {
    vi.mocked(listPresetPapers).mockResolvedValue(
      makePage([
        makePaper({
          attempt_count: 1,
          completed: false,
          latest_attempt: {
            exercise_id: "exercise-abandoned",
            mode: "preset",
            exercise_status: "abandoned",
            correct_count: null,
            correct_rate: null,
            submitted_at: null,
            created_at: "2026-12-23T10:00:00Z",
          },
        }),
      ]),
    );
    const wrapper = mountView();
    await flushPromises();

    const card = wrapper.find(".preset-card").text();
    expect(card).toContain("已放弃");
    expect(card).not.toContain("尚未练习");
  });

  it("加载失败展示错误信息并支持重新加载", async () => {
    vi.mocked(listPresetPapers)
      .mockRejectedValueOnce(new ApiError(500, "INTERNAL", "书架暂时不可用"))
      .mockResolvedValueOnce(makePage([makePaper()]));
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find('[role="alert"]').text()).toContain("书架暂时不可用");
    const retry = wrapper
      .findAll("button")
      .find((button) => button.text() === "重新加载");
    expect(retry).toBeDefined();
    await retry!.trigger("click");
    await flushPromises();

    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.findAll(".preset-card")).toHaveLength(1);
  });

  it("空结果展示空态文案并提供自动组卷入口", async () => {
    vi.mocked(listPresetPapers).mockResolvedValue(makePage([]));
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.text()).toContain("当前条件下暂无可练预置卷。");
    expect(wrapper.find(".preset-filterbar").exists()).toBe(false);
    expect(wrapper.find('a[data-to="/workbook/new"]').exists()).toBe(true);
    expect(wrapper.get(".preset-empty").classes()).toContain("preset-empty");
    expect(wrapper.get(".preset-empty .secondary-action").text()).toBe("前往自动组卷");
  });

  it("筛选条件变化与搜索提交都会携带查询参数并回到第一页", async () => {
    vi.mocked(listPresetPapers).mockResolvedValue(makePage([makePaper()]));
    const wrapper = mountView();
    await flushPromises();
    expect(listPresetPapers).toHaveBeenCalledTimes(1);
    expect(listPresetPapers).toHaveBeenLastCalledWith({
      subject_id: "",
      kind: "",
      difficulty: "",
      search: "",
      page: 1,
      size: 12,
    });

    expect(wrapper.find(".preset-course-name").text()).toBe("Python 程序设计");
    expect(wrapper.find("#preset-filter-subject").exists()).toBe(false);

    await wrapper.find("#preset-filter-kind").setValue("mock");
    await flushPromises();
    expect(listPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({ kind: "mock", page: 1 }),
    );

    await wrapper.find("#preset-filter-difficulty").setValue("advanced");
    await flushPromises();
    expect(listPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({ difficulty: "advanced", page: 1 }),
    );

    // 输入即搜：300ms 防抖后自动发起请求，无需再点搜索按钮。
    const callsBeforeTyping = vi.mocked(listPresetPapers).mock.calls.length;
    expect(
      wrapper.findAll("button").some((button) => button.text() === "搜索"),
    ).toBe(false);
    await wrapper.find("#preset-search").setValue("循环");
    await flushPromises();
    expect(listPresetPapers).toHaveBeenCalledTimes(callsBeforeTyping);
    await new Promise((resolve) => setTimeout(resolve, 330));
    await flushPromises();
    expect(listPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({
        subject_id: "",
        kind: "mock",
        difficulty: "advanced",
        search: "循环",
        page: 1,
      }),
    );

    // 回车提交时立即生效并取消尚未触发的防抖计时。
    await wrapper.find("#preset-search").setValue("排序");
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(listPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({ search: "排序", page: 1 }),
    );
  });

  it("分页按钮请求对应页码并正确禁用边界", async () => {
    vi.mocked(listPresetPapers).mockImplementation(async (params = {}) =>
      makePage([makePaper()], {
        total: 30,
        page: params.page ?? 1,
        size: 12,
      }),
    );
    const wrapper = mountView();
    await flushPromises();

    expect(wrapper.find(".pagination").text()).toContain("第 1 / 3 页 · 共 30 份");
    const buttons = wrapper.findAll(".pagination button");
    const prev = buttons.find((button) => button.text() === "上一页")!;
    const next = buttons.find((button) => button.text() === "下一页")!;
    expect(prev.attributes("disabled")).toBeDefined();
    expect(next.attributes("disabled")).toBeUndefined();

    await next.trigger("click");
    await flushPromises();
    expect(listPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({ page: 2 }),
    );
    expect(wrapper.find(".pagination").text()).toContain("第 2 / 3 页");

    await wrapper
      .findAll(".pagination button")
      .find((button) => button.text() === "上一页")!
      .trigger("click");
    await flushPromises();
    expect(listPresetPapers).toHaveBeenLastCalledWith(
      expect.objectContaining({ page: 1 }),
    );
  });
});
