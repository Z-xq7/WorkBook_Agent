import { flushPromises, mount } from "@vue/test-utils";
import { nextTick } from "vue";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { GenerationTaskCreated } from "@/api/generation";
import { ApiError } from "@/api/http";
import type {
  RecommendationItem,
  RecommendationOverview,
} from "@/api/recommendations";
import RecommendationView from "./RecommendationView.vue";

const pushMock = vi.hoisted(() => vi.fn());

vi.mock("vue-router", () => ({
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("@/api/recommendations", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/recommendations")>();
  return {
    ...original,
    getRecommendations: vi.fn(),
    startRecommendation: vi.fn(),
  };
});

import {
  getRecommendations,
  startRecommendation,
} from "@/api/recommendations";

function makeItem(
  overrides: Partial<RecommendationItem> = {},
): RecommendationItem {
  const kpId = overrides.kp_id ?? "kp-1";
  const kpName = overrides.kp_name ?? "for 循环";
  const prerequisiteReason =
    "当前考点掌握度为 28%，前驱「循环基础」仅 25%，建议先补前驱。";
  return {
    kp_id: kpId,
    kp_code: "loops.for",
    kp_name: kpName,
    subject_id: "subject-1",
    subject_name: "Python 程序设计",
    chapter_id: "chapter-1",
    chapter_name: "循环结构",
    bloom_level: "understand",
    mastery: 0.28,
    overall: 0.31,
    recent_accuracy: 0.4,
    recent_sample_count: 5,
    score: 0.612,
    recommended_path: "prerequisite",
    reason: prerequisiteReason,
    paths: [
      {
        path: "prerequisite",
        applicable: true,
        recommended: true,
        reason: prerequisiteReason,
        scope_kp_id: "kp-prereq",
        scope_kp_name: "循环基础",
        bloom_level: "understand",
        count: 10,
      },
      {
        path: "current",
        applicable: true,
        recommended: false,
        reason:
          "「for 循环」理解层掌握度 0.28，低于 0.60 干预阈值，建议集中攻当前考点。",
        scope_kp_id: kpId,
        scope_kp_name: kpName,
        bloom_level: "understand",
        count: 10,
      },
      {
        path: "consolidate",
        applicable: false,
        recommended: false,
        reason: "「for 循环」理解层掌握度 0.28 低于 0.60，应先补强再巩固。",
        scope_kp_id: kpId,
        scope_kp_name: kpName,
        bloom_level: "understand",
        count: 10,
      },
    ],
    ...overrides,
  };
}

const overview: RecommendationOverview = {
  generated_at: "2026-12-23T04:00:00+00:00",
  items: [
    makeItem(),
    makeItem({
      kp_id: "kp-2",
      kp_code: "func.args",
      kp_name: "函数参数",
      chapter_name: "函数基础",
      overall: 0.45,
      mastery: 0.42,
      recent_accuracy: null,
      recent_sample_count: 0,
    }),
    makeItem({
      kp_id: "kp-3",
      kp_code: "list.comp",
      kp_name: "列表推导式",
      chapter_name: "列表与元组",
      overall: 0.55,
      mastery: 0.5,
      recommended_path: "current",
    }),
  ],
};

const created: GenerationTaskCreated = {
  task_id: "task-1",
  exercise_id: "exercise-1",
  status: "pending",
  queued: false,
  queue_position: null,
};

async function mountView() {
  const wrapper = mount(RecommendationView, {
    global: {
      stubs: {
        RouterLink: { template: "<a><slot /></a>" },
      },
    },
  });
  await flushPromises();
  return wrapper;
}

describe("薄弱点推荐页", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(getRecommendations).mockResolvedValue(overview);
  });

  it("加载中显示状态提示，完成后展示精简推荐卡与可用路径", async () => {
    let resolveOverview!: (value: RecommendationOverview) => void;
    vi.mocked(getRecommendations).mockReturnValue(
      new Promise<RecommendationOverview>((resolve) => {
        resolveOverview = resolve;
      }),
    );
    const wrapper = mount(RecommendationView, {
      global: {
        stubs: {
          RouterLink: { template: "<a><slot /></a>" },
        },
      },
    });
    await nextTick();

    expect(wrapper.find('[role="status"]').text()).toContain(
      "正在计算薄弱点推荐",
    );

    resolveOverview(overview);
    await flushPromises();

    expect(wrapper.find('[role="status"]').exists()).toBe(false);
    const cards = wrapper.findAll(".recommendation-card");
    expect(cards).toHaveLength(3);
    expect(cards[0]!.classes()).toContain("recommendation-card--feature");
    expect(cards[1]!.classes()).toContain("recommendation-card--compact");
    expect(cards[0]!.text()).toContain("#1");
    expect(cards[1]!.text()).toContain("#2");
    expect(cards[2]!.text()).toContain("#3");

    const first = cards[0]!;
    const text = first.text();
    expect(text).toContain("for 循环");
    expect(text).toContain("Python 程序设计 · 循环结构");
    expect(text).toContain("理解");
    expect(text).toContain("28%");
    expect(text).toContain("31%");
    expect(text).toContain("近 14 天正确率 40%");
    expect(text).not.toContain("0.60");
    expect(first.find(".recommendation-card__head").text()).toContain("优先推荐");
    expect(first.find(".primary-action").text()).toBe("生成专项练习");
    expect(first.find(".recommendation-alternative").text()).toBe("也可攻当前");
    expect(text).not.toContain("不适用");
    expect(text).toContain("本层次");
    expect(text).toContain("全层次汇总");
    expect(text).not.toContain("当前掌握度");
    expect(first.find(".recommendation-mastery-ring").text()).toContain("本层次");
    expect(cards[1]!.text()).toContain("42%");
    expect(cards[1]!.text()).toContain("前置考点「循环基础」");
    expect(cards[1]!.text()).toContain("先补前驱再攻本考点");
    expect(cards[1]!.find(".recommendation-compact__label").text()).toBe("本层次");
    expect(cards[1]!.find(".recommendation-card__head").text()).not.toContain("攻当前");

    const featureRing = cards[0]!.find(".recommendation-mastery-ring");
    expect(featureRing.classes()).toContain("mastery-tone--low");
    expect(cards[1]!.find(".recommendation-compact__mastery").classes()).toContain(
      "mastery-tone--mid",
    );
    wrapper.unmount();
  });

  it("缺少近期作答依据时只保留数据行，不渲染空泛理由", async () => {
    vi.mocked(getRecommendations).mockResolvedValue({
      generated_at: "2026-12-23T04:00:00+00:00",
      items: [
        makeItem({
          kp_id: "kp-bare",
          kp_name: "无记录考点",
          recommended_path: "current",
          recent_accuracy: null,
          recent_sample_count: 0,
        }),
      ],
    });
    const wrapper = await mountView();
    const card = wrapper.find(".recommendation-card--feature");
    expect(card.text()).toContain("无记录考点");
    expect(card.text()).toContain("暂无近期作答");
    expect(card.find(".recommendation-reason").exists()).toBe(false);
    wrapper.unmount();
  });

  it("无推荐考点时展示空态引导而不是伪造数据", async () => {
    vi.mocked(getRecommendations).mockResolvedValue({
      generated_at: "2026-12-23T04:00:00+00:00",
      items: [],
    });
    const wrapper = await mountView();

    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.findAll(".recommendation-card")).toHaveLength(0);
    const empty = wrapper.find(".recommendation-empty");
    expect(empty.text()).toContain("暂无推荐薄弱考点");
    expect(empty.text()).toContain("前往智能出题");
  });

  it("加载失败展示服务端消息并支持重试", async () => {
    vi.mocked(getRecommendations)
      .mockRejectedValueOnce(
        new ApiError(500, "INTERNAL_ERROR", "服务暂时不可用，请稍后重试"),
      )
      .mockResolvedValueOnce(overview);
    const wrapper = await mountView();

    expect(wrapper.find('[role="alert"]').text()).toContain(
      "服务暂时不可用，请稍后重试",
    );
    expect(wrapper.findAll(".recommendation-card")).toHaveLength(0);

    const retry = wrapper
      .findAll("button")
      .find((button) => button.text() === "重新加载");
    expect(retry).toBeDefined();
    await retry!.trigger("click");
    await flushPromises();

    expect(getRecommendations).toHaveBeenCalledTimes(2);
    expect(wrapper.findAll(".recommendation-card")).toHaveLength(3);
    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
  });

  it("提交中禁用按钮并显示正在创建，成功后跳转生成进度页", async () => {
    let resolveStart!: (value: GenerationTaskCreated) => void;
    vi.mocked(startRecommendation).mockReturnValue(
      new Promise<GenerationTaskCreated>((resolve) => {
        resolveStart = resolve;
      }),
    );
    const wrapper = await mountView();
    const button = wrapper.find(".recommendation-card .primary-action");

    await button.trigger("click");

    expect(button.attributes("disabled")).toBeDefined();
    expect(button.text()).toBe("正在创建…");
    expect(startRecommendation).toHaveBeenCalledTimes(1);
    const [kpId, path, key] = vi.mocked(startRecommendation).mock.calls[0]!;
    expect(kpId).toBe("kp-1");
    expect(path).toBe("prerequisite");
    expect(key).toMatch(/^[A-Za-z0-9_-]{16,64}$/);

    resolveStart(created);
    await flushPromises();

    expect(pushMock).toHaveBeenCalledWith({
      path: "/generate",
      query: { task: "task-1" },
    });
  });

  it("失败在卡片内展示服务端消息，同组合重试沿用原幂等键", async () => {
    const blocked = new ApiError(
      409,
      "RECOMMENDATION_PATH_UNAVAILABLE",
      "当前学情下该推荐路径不可用，请刷新推荐后重试",
    );
    vi.mocked(startRecommendation)
      .mockRejectedValueOnce(blocked)
      .mockResolvedValueOnce(created);
    const wrapper = await mountView();
    const button = wrapper.find(".recommendation-card .primary-action");

    await button.trigger("click");
    await flushPromises();

    const alerts = wrapper.findAll(".recommendation-card [role='alert']");
    expect(alerts).toHaveLength(1);
    expect(alerts[0]!.text()).toBe(
      "当前学情下该推荐路径不可用，请刷新推荐后重试",
    );
    expect(wrapper.findAll(".recommendation-card")).toHaveLength(3);
    expect(wrapper.find(".recommendation-card").text()).toContain("for 循环");
    expect(button.attributes("disabled")).toBeUndefined();
    expect(button.text()).toBe("生成专项练习");
    expect(pushMock).not.toHaveBeenCalled();

    await button.trigger("click");
    await flushPromises();

    const calls = vi.mocked(startRecommendation).mock.calls;
    expect(calls).toHaveLength(2);
    expect(calls[1]![2]).toBe(calls[0]![2]);
    expect(wrapper.find(".recommendation-card [role='alert']").exists()).toBe(
      false,
    );
    expect(pushMock).toHaveBeenCalledWith({
      path: "/generate",
      query: { task: "task-1" },
    });
  });

  it("切换到另一路径时使用新的幂等键", async () => {
    vi.mocked(startRecommendation).mockRejectedValue(
      new ApiError(
        409,
        "RECOMMENDATION_PATH_UNAVAILABLE",
        "当前学情下该推荐路径不可用，请刷新推荐后重试",
      ),
    );
    const wrapper = await mountView();

    await wrapper
      .find(".recommendation-card .primary-action")
      .trigger("click");
    await flushPromises();
    await wrapper
      .find(".recommendation-card .recommendation-alternative")
      .trigger("click");
    await flushPromises();

    const calls = vi.mocked(startRecommendation).mock.calls;
    expect(calls).toHaveLength(2);
    expect(calls[0]![1]).toBe("prerequisite");
    expect(calls[1]![1]).toBe("current");
    expect(calls[1]![2]).not.toBe(calls[0]![2]);
    expect(calls[1]![2]).toMatch(/^[A-Za-z0-9_-]{16,64}$/);
  });
});
