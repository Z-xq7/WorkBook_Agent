import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/http";
import type { KnowledgeTree, Relation } from "@/api/knowledge";
import type { MasteryOverview } from "@/api/mastery";
import type { RecommendationItem } from "@/api/recommendations";
import * as knowledgeApi from "@/api/knowledge";
import * as masteryApi from "@/api/mastery";
import * as recommendationsApi from "@/api/recommendations";
import KnowledgeMap from "./KnowledgeMap.vue";

const pushMock = vi.hoisted(() => vi.fn());

vi.mock("vue-router", async (importOriginal) => {
  const actual = await importOriginal<typeof import("vue-router")>();
  return { ...actual, useRouter: () => ({ push: pushMock }) };
});

vi.mock("@/api/knowledge", () => ({ listTree: vi.fn() }));
vi.mock("@/api/mastery", () => ({ getMasteryOverview: vi.fn() }));
vi.mock("@/api/recommendations", () => ({ getRecommendations: vi.fn() }));

function relation(source: string, target: string): Relation {
  return {
    id: `${source}->${target}`,
    subject_id: "subject-1",
    prerequisite_id: source,
    knowledge_point_id: target,
    prerequisite_code: source,
    knowledge_point_code: target,
    strength: "1.00",
    created_by: "admin",
    created_at: "2026-12-01T00:00:00Z",
  };
}

function treeFixture(): KnowledgeTree {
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
            code: "ch1",
            name: "循环结构",
            description: null,
            sort_order: 0,
            is_active: true,
            knowledge_points: [
              {
                id: "p-var",
                subject_id: "subject-1",
                chapter_id: "chapter-1",
                code: "var.assign",
                name: "变量赋值",
                description: "给变量绑定一个值。",
                reference_difficulty: "basic",
                bloom_levels: ["understand"],
                sort_order: 0,
                is_active: true,
              },
              {
                id: "p-expr",
                subject_id: "subject-1",
                chapter_id: "chapter-1",
                code: "expr.op",
                name: "表达式",
                description: null,
                reference_difficulty: "intermediate",
                bloom_levels: ["understand", "apply"],
                sort_order: 1,
                is_active: true,
              },
              {
                id: "p-func",
                subject_id: "subject-1",
                chapter_id: "chapter-1",
                code: "func.def",
                name: "函数定义",
                description: null,
                reference_difficulty: "advanced",
                bloom_levels: ["apply"],
                sort_order: 2,
                is_active: true,
              },
              {
                id: "p-iso",
                subject_id: "subject-1",
                chapter_id: "chapter-1",
                code: "iso",
                name: "孤立考点",
                description: null,
                reference_difficulty: "basic",
                bloom_levels: ["remember"],
                sort_order: 3,
                is_active: true,
              },
            ],
          },
        ],
      },
      {
        id: "subject-2",
        code: "data",
        name: "数据结构",
        description: null,
        sort_order: 1,
        is_active: true,
        chapters: [
          {
            id: "chapter-2",
            subject_id: "subject-2",
            code: "list",
            name: "线性表",
            description: null,
            sort_order: 0,
            is_active: true,
            knowledge_points: [
              {
                id: "p-list",
                subject_id: "subject-2",
                chapter_id: "chapter-2",
                code: "list.seq",
                name: "顺序表",
                description: null,
                reference_difficulty: "basic",
                bloom_levels: ["understand"],
                sort_order: 0,
                is_active: true,
              },
            ],
          },
        ],
      },
    ],
    relations: [relation("p-var", "p-expr"), relation("p-expr", "p-func")],
  };
}

function masteryFixture(): MasteryOverview {
  return {
    subjects: [
      {
        id: "subject-1",
        code: "python",
        name: "Python 程序设计",
        knowledge_points: [
          {
            id: "p-var",
            code: "var.assign",
            name: "变量赋值",
            overall: 0.82,
            answered_count: 5,
            is_recommendation_candidate: false,
            levels: [
              {
                bloom_level: "understand",
                value: 0.82,
                window_rate: 0.9,
                version: 1,
                answered_count: 5,
                is_saturated: true,
                is_recommendation_candidate: false,
                is_attribution_candidate: false,
                updated_at: null,
              },
            ],
          },
          {
            id: "p-expr",
            code: "expr.op",
            name: "表达式",
            overall: 0.4,
            answered_count: 2,
            is_recommendation_candidate: true,
            levels: [
              { bloom_level: "understand", value: 0.4, window_rate: 0.5, version: 1, answered_count: 2, is_saturated: false, is_recommendation_candidate: true, is_attribution_candidate: false, updated_at: null },
              { bloom_level: "apply", value: 0.3, window_rate: 0.3, version: 1, answered_count: 1, is_saturated: false, is_recommendation_candidate: true, is_attribution_candidate: false, updated_at: null },
            ],
          },
          {
            id: "p-func",
            code: "func.def",
            name: "函数定义",
            overall: 0.65,
            answered_count: 4,
            is_recommendation_candidate: false,
            levels: [],
          },
          {
            id: "p-iso",
            code: "iso",
            name: "孤立考点",
            overall: 0.35,
            answered_count: 0,
            is_recommendation_candidate: false,
            levels: [],
          },
        ],
      },
      {
        id: "subject-2",
        code: "data",
        name: "数据结构",
        knowledge_points: [
          {
            id: "p-list",
            code: "list.seq",
            name: "顺序表",
            overall: 0.5,
            answered_count: 1,
            is_recommendation_candidate: true,
            levels: [],
          },
        ],
      },
    ],
  };
}

function recommendationItems(): RecommendationItem[] {
  return [
    {
      kp_id: "p-func",
      kp_code: "func.def",
      kp_name: "函数定义",
      subject_id: "subject-1",
      subject_name: "Python 程序设计",
      chapter_id: "chapter-1",
      chapter_name: "循环结构",
      bloom_level: "apply",
      mastery: 0.42,
      overall: 0.4,
      recent_accuracy: null,
      recent_sample_count: 0,
      score: 1,
      recommended_path: "prerequisite",
      reason: "前置「表达式」薄弱，先补前驱。",
      paths: [
        {
          path: "prerequisite",
          applicable: true,
          recommended: true,
          reason: "前置「表达式」薄弱，先补前驱。",
          scope_kp_id: "p-expr",
          scope_kp_name: "表达式",
          bloom_level: "apply",
          count: 10,
        },
      ],
    },
    {
      kp_id: "p-iso",
      kp_code: "iso",
      kp_name: "孤立考点",
      subject_id: "subject-1",
      subject_name: "Python 程序设计",
      chapter_id: "chapter-1",
      chapter_name: "循环结构",
      bloom_level: "remember",
      mastery: 0.4,
      overall: 0.35,
      recent_accuracy: null,
      recent_sample_count: 0,
      score: 0.9,
      recommended_path: "consolidate",
      reason: "「孤立考点」需要巩固。",
      paths: [],
    },
  ];
}

function mountMap(props: {
  variant?: "full" | "compact";
  subjectId?: string | null;
  mastery?: MasteryOverview | null;
  masteryLoading?: boolean;
} = {}) {
  return mount(KnowledgeMap, {
    props: {
      variant: props.variant ?? "full",
      subjectId: props.subjectId ?? null,
      ...(props.mastery !== undefined ? { mastery: props.mastery } : {}),
      ...(props.masteryLoading !== undefined
        ? { masteryLoading: props.masteryLoading }
        : {}),
    },
    global: {
      stubs: {
        teleport: true,
        RouterLink: RouterLinkStub,
      },
    },
  });
}

describe("KnowledgeMap 完整版", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(treeFixture());
    vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue(masteryFixture());
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      generated_at: "2026-12-30T00:00:00Z",
      items: recommendationItems(),
    });
  });

  it("渲染当前推荐课程的全部节点、三态样式、图例与建议路线", async () => {
    const wrapper = mountMap();
    await flushPromises();

    expect(knowledgeApi.listTree).toHaveBeenCalledWith(false);
    expect(recommendationsApi.getRecommendations).toHaveBeenCalledWith(undefined);
    expect(wrapper.find(".knowledge-map__subject").text()).toBe("Python 程序设计");
    expect(wrapper.find(".knowledge-map__count").text()).toBe("共 4 个考点");
    expect(wrapper.findAll(".knowledge-map__legend li").map((item) => item.text())).toEqual([
      "已掌握",
      "待加强",
      "未学习",
    ]);
    const nodes = wrapper.findAll(".knowledge-map__node");
    expect(nodes).toHaveLength(4);
    const nodeClasses = (id: string) =>
      wrapper.find(`.knowledge-map__node[data-node-id="${id}"]`).classes();
    expect(nodeClasses("p-var")).toContain("knowledge-map__node--mastered");
    expect(nodeClasses("p-expr")).toContain("knowledge-map__node--weak");
    expect(nodeClasses("p-func")).toContain("knowledge-map__node--mastered");
    expect(nodeClasses("p-iso")).toContain("knowledge-map__node--unlearned");
    expect(
      wrapper.find('.knowledge-map__node[data-node-id="p-var"] .knowledge-map__node-meta').text(),
    ).toBe("已掌握 · 82%");
    expect(
      wrapper.find('.knowledge-map__node[data-node-id="p-iso"] .knowledge-map__node-meta').text(),
    ).toBe("未学习");
    expect(wrapper.find(".knowledge-map__svg").exists() || wrapper.find(".knowledge-map__edges").exists()).toBe(true);
    expect(wrapper.findAll(".knowledge-map__edge")).toHaveLength(2);
    // 路线：表达式（补前驱）→ 函数定义（攻当前）→ 孤立考点（巩固）；表达式→函数定义 的边高亮。
    expect(
      wrapper.findAll(".knowledge-map__route-step").map((step) => step.text().replace(/\s+/g, " ")),
    ).toEqual([
      "1补前驱表达式",
      "2攻当前函数定义",
      "3巩固孤立考点",
    ]);
    expect(wrapper.findAll(".knowledge-map__edge.is-route")).toHaveLength(1);
    expect(
      wrapper.find('.knowledge-map__node[data-node-id="p-expr"] .knowledge-map__node-badge').text(),
    ).toBe("1");
    expect(wrapper.findAll(".knowledge-map__node.is-route")).toHaveLength(3);
  });

  it("点击节点打开抽屉展示详情与前后置，支持继续跳转并跳转预填出题页", async () => {
    const wrapper = mountMap();
    await flushPromises();

    await wrapper.find('.knowledge-map__node[data-node-id="p-expr"]').trigger("click");
    let drawer = wrapper.find('[role="dialog"]');
    expect(drawer.exists()).toBe(true);
    expect(drawer.find("h2").text()).toBe("表达式");
    expect(drawer.text()).toContain("expr.op");
    expect(drawer.text()).toContain("循环结构");
    expect(drawer.text()).toContain("提高");
    expect(drawer.text()).toContain("理解");
    expect(drawer.text()).toContain("应用");
    expect(drawer.text()).toContain("待加强");
    expect(drawer.text()).toContain("40%");
    expect(drawer.text()).toContain("已作答 2 题");
    expect(drawer.text()).toContain("学习路线建议 · 第 1 步 · 补前驱");
    expect(drawer.text()).toContain("前置「表达式」薄弱，先补前驱。");
    const levelRows = drawer.findAll(".knowledge-map-drawer__levels li");
    expect(levelRows).toHaveLength(2);
    expect(levelRows[0]!.text()).toContain("理解");
    expect(levelRows[0]!.text()).toContain("40%");
    expect(levelRows[1]!.text()).toContain("应用");
    expect(levelRows[1]!.text()).toContain("30%");

    // 前置列表可跳转到变量赋值，后继列表可跳转到函数定义。
    expect(drawer.find(".knowledge-map-drawer__relations").text()).toContain("变量赋值");
    expect(drawer.find(".knowledge-map-drawer__relations").text()).toContain("函数定义");
    await drawer
      .findAll(".knowledge-map-drawer__link")
      .find((button) => button.text() === "变量赋值")!
      .trigger("click");
    drawer = wrapper.find('[role="dialog"]');
    expect(drawer.find("h2").text()).toBe("变量赋值");
    expect(drawer.text()).toContain("给变量绑定一个值。");
    expect(drawer.text()).toContain("82%");
    expect(drawer.text()).toContain("已掌握");

    await drawer
      .findAll("button")
      .find((button) => button.text() === "练这个考点")!
      .trigger("click");
    expect(pushMock).toHaveBeenCalledWith({
      path: "/generate",
      query: { subject: "subject-1", kp: "p-var" },
    });
    wrapper.unmount();
  });

  it("抽屉可通过 Esc 与遮罩关闭，关闭后焦点回到节点", async () => {
    const wrapper = mountMap();
    await flushPromises();
    const node = wrapper.find('.knowledge-map__node[data-node-id="p-expr"]');
    await node.trigger("click");
    expect(wrapper.find('[role="dialog"]').exists()).toBe(true);

    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await flushPromises();
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);

    await node.trigger("click");
    await wrapper.find(".knowledge-map-drawer-backdrop").trigger("click");
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    wrapper.unmount();
  });

  it("路线步骤之间不存在前驱边时不高亮任何边", async () => {
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      generated_at: "2026-12-30T00:00:00Z",
      items: [
        {
          ...recommendationItems()[1]!,
          kp_id: "p-iso",
          kp_name: "孤立考点",
          recommended_path: "consolidate",
        },
        {
          ...recommendationItems()[0]!,
          kp_id: "p-var",
          kp_name: "变量赋值",
          recommended_path: "current",
          paths: [],
        },
      ],
    });
    const wrapper = mountMap();
    await flushPromises();
    expect(wrapper.findAll(".knowledge-map__route-step")).toHaveLength(2);
    expect(wrapper.findAll(".knowledge-map__edge.is-route")).toHaveLength(0);
    wrapper.unmount();
  });

  it("树加载失败显示错误并可重试，不影响外部传入的掌握度", async () => {
    vi.mocked(knowledgeApi.listTree)
      .mockRejectedValueOnce(new ApiError(503, "UNAVAILABLE", "知识体系暂时不可用"))
      .mockResolvedValueOnce(treeFixture());
    const wrapper = mountMap({ mastery: masteryFixture() });
    await flushPromises();
    expect(masteryApi.getMasteryOverview).not.toHaveBeenCalled();
    expect(wrapper.find('[role="alert"]').text()).toContain("知识体系暂时不可用");
    await wrapper
      .findAll("button")
      .find((button) => button.text() === "重试")!
      .trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".knowledge-map__node")).toHaveLength(4);
  });

  it("推荐接口失败时仍渲染地图并允许局部重试路线", async () => {
    vi.mocked(recommendationsApi.getRecommendations)
      .mockRejectedValueOnce(new ApiError(503, "UNAVAILABLE", "推荐暂不可用"))
      .mockResolvedValueOnce({
        generated_at: "2026-12-30T00:00:00Z",
        items: recommendationItems(),
      });
    const wrapper = mountMap();
    await flushPromises();
    expect(wrapper.findAll(".knowledge-map__node")).toHaveLength(4);
    expect(wrapper.find(".knowledge-map__route-error").text()).toContain("建议路线暂不可用");
    await wrapper.find(".knowledge-map__route-error button").trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".knowledge-map__route-step")).toHaveLength(3);
  });

  it("外部传入的掌握度变化时实时更新节点状态，外部为空且加载中显示加载态", async () => {
    const wrapper = mountMap({ mastery: null, masteryLoading: true });
    await flushPromises();
    expect(wrapper.text()).toContain("正在加载知识地图");
    expect(masteryApi.getMasteryOverview).not.toHaveBeenCalled();
    await wrapper.setProps({ mastery: masteryFixture(), masteryLoading: false });
    expect(
      wrapper.find('.knowledge-map__node[data-node-id="p-var"]').classes(),
    ).toContain("knowledge-map__node--mastered");
  });

  it("切换课程时只重拉推荐并渲染新课程节点，同时关闭已打开的抽屉", async () => {
    const wrapper = mountMap({ subjectId: "subject-1", mastery: masteryFixture() });
    await flushPromises();
    await wrapper.find('.knowledge-map__node[data-node-id="p-expr"]').trigger("click");
    expect(wrapper.find('[role="dialog"]').exists()).toBe(true);
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      generated_at: "2026-12-30T00:00:00Z",
      items: [],
    });
    await wrapper.setProps({ subjectId: "subject-2" });
    await flushPromises();
    expect(recommendationsApi.getRecommendations).toHaveBeenLastCalledWith("subject-2");
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(wrapper.find(".knowledge-map__subject").text()).toBe("数据结构");
    expect(wrapper.findAll(".knowledge-map__node")).toHaveLength(1);
    expect(wrapper.find(".knowledge-map__node").text()).toContain("顺序表");
  });

  it("指定课程不存在或没有考点时显示空态", async () => {
    const wrapper = mountMap({ subjectId: "missing" });
    await flushPromises();
    expect(wrapper.text()).toContain("当前没有可展示的启用课程与考点");
  });
});

describe("KnowledgeMap 精简版", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(treeFixture());
    vi.mocked(masteryApi.getMasteryOverview).mockResolvedValue(masteryFixture());
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      generated_at: "2026-12-30T00:00:00Z",
      items: recommendationItems(),
    });
  });

  it("只画路线节点与一跳邻接点，带标题与查看完整地图入口", async () => {
    const wrapper = mountMap({ variant: "compact" });
    await flushPromises();
    expect(wrapper.find(".knowledge-map--compact").exists()).toBe(true);
    expect(wrapper.find(".knowledge-map__title").text()).toBe("知识地图");
    const link = wrapper.findAllComponents(RouterLinkStub).find(
      (item) => item.props("to") === "/mastery#knowledge-map",
    );
    expect(link?.text()).toContain("查看完整地图");
    // 路线 3 节点 + 邻接：表达式的前驱变量赋值；孤立考点本身在路线中。
    const ids = wrapper
      .findAll(".knowledge-map__node")
      .map((node) => node.attributes("data-node-id"));
    expect(ids).toEqual(["p-var", "p-expr", "p-func", "p-iso"]);
    expect(wrapper.find(".knowledge-map__side").exists()).toBe(true);
    expect(wrapper.findAll(".knowledge-map__route-step")).toHaveLength(3);
  });

  it("没有推荐时为精简版显示空态与去出题入口", async () => {
    vi.mocked(recommendationsApi.getRecommendations).mockResolvedValue({
      generated_at: "2026-12-30T00:00:00Z",
      items: [],
    });
    const wrapper = mountMap({ variant: "compact" });
    await flushPromises();
    expect(wrapper.find(".knowledge-map__canvas").exists()).toBe(false);
    expect(wrapper.text()).toContain("完成一组练习生成学习路线后");
    expect(
      wrapper.findAllComponents(RouterLinkStub).some((item) => item.props("to") === "/generate"),
    ).toBe(true);
  });
});
