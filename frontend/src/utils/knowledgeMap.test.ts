import { describe, expect, it } from "vitest";

import type { KnowledgePoint, KnowledgeTree, Relation, Subject } from "@/api/knowledge";
import type { MasteryOverview } from "@/api/mastery";
import type { RecommendationItem } from "@/api/recommendations";
import {
  buildKnowledgeMapGraph,
  deriveLearningRoute,
  highlightedRouteEdgeIds,
  layoutKnowledgeMap,
  pickMapSubject,
  selectCompactGraph,
} from "./knowledgeMap";

function point(overrides: Partial<KnowledgePoint> & { id: string }): KnowledgePoint {
  return {
    subject_id: "subject-1",
    chapter_id: "chapter-1",
    code: overrides.id,
    name: overrides.id,
    description: null,
    reference_difficulty: "basic",
    bloom_levels: ["understand"],
    sort_order: 0,
    is_active: true,
    ...overrides,
  };
}

function relation(source: string, target: string, strength = "1.00"): Relation {
  return {
    id: `${source}->${target}`,
    subject_id: "subject-1",
    prerequisite_id: source,
    knowledge_point_id: target,
    prerequisite_code: source,
    knowledge_point_code: target,
    strength,
    created_by: "admin",
    created_at: "2026-12-01T00:00:00Z",
  };
}

function treeFixture(): KnowledgeTree {
  const subjects: Subject[] = [
    {
      id: "subject-1",
      code: "python",
      name: "Python 程序设计",
      description: null,
      sort_order: 0,
      is_active: true,
      chapters: [
        {
          id: "chapter-2",
          subject_id: "subject-1",
          code: "ch2",
          name: "函数",
          description: null,
          sort_order: 2,
          is_active: true,
          knowledge_points: [
            point({ id: "p-func", chapter_id: "chapter-2", code: "func.def", name: "函数定义", sort_order: 2 }),
            point({ id: "p-arg", chapter_id: "chapter-2", code: "func.arg", name: "函数参数", sort_order: 1 }),
          ],
        },
        {
          id: "chapter-1",
          subject_id: "subject-1",
          code: "ch1",
          name: "变量与表达式",
          description: null,
          sort_order: 1,
          is_active: true,
          knowledge_points: [
            point({ id: "p-var", chapter_id: "chapter-1", code: "var.assign", name: "变量赋值", sort_order: 2 }),
            point({ id: "p-expr", chapter_id: "chapter-1", code: "expr.op", name: "表达式", sort_order: 1 }),
            point({ id: "p-inactive", chapter_id: "chapter-1", code: "old", name: "已停用考点", sort_order: 0, is_active: false }),
            point({ id: "p-iso", chapter_id: "chapter-1", code: "iso", name: "孤立考点", sort_order: 9 }),
          ],
        },
        {
          id: "chapter-inactive",
          subject_id: "subject-1",
          code: "old",
          name: "已停用章节",
          description: null,
          sort_order: 3,
          is_active: false,
          knowledge_points: [point({ id: "p-hidden", chapter_id: "chapter-inactive" })],
        },
      ],
    },
    {
      id: "subject-2",
      code: "ds",
      name: "数据结构",
      description: null,
      sort_order: 1,
      is_active: true,
      chapters: [
        {
          id: "chapter-3",
          subject_id: "subject-2",
          code: "list",
          name: "线性表",
          description: null,
          sort_order: 0,
          is_active: true,
          knowledge_points: [point({ id: "p-list", subject_id: "subject-2", chapter_id: "chapter-3", name: "顺序表" })],
        },
      ],
    },
  ];
  return {
    subjects,
    relations: [
      relation("p-var", "p-expr"),
      relation("p-var", "p-expr", "0.50"),
      relation("p-expr", "p-func"),
      relation("p-var", "p-hidden"),
      relation("p-arg", "p-func"),
      relation("p-list", "p-var"),
    ],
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
            chapter_id: "chapter-1",
            chapter_code: "ch1",
            chapter_name: "变量与表达式",
            chapter_sort_order: 1,
            overall: 0.82,
            answered_count: 5,
            is_recommendation_candidate: false,
            levels: [
              {
                bloom_level: "understand",
                value: 0.82,
                window_rate: 0.9,
                version: 2,
                answered_count: 5,
                is_saturated: true,
                is_recommendation_candidate: false,
                is_attribution_candidate: false,
                updated_at: "2026-12-20T08:00:00Z",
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
            overall: 0.6,
            answered_count: 3,
            is_recommendation_candidate: false,
            levels: [],
          },
          {
            id: "p-arg",
            code: "func.arg",
            name: "函数参数",
            overall: 0.35,
            answered_count: 0,
            is_recommendation_candidate: false,
            levels: [],
          },
        ],
      },
    ],
  };
}

function recommendation(
  overrides: Partial<RecommendationItem> & { kp_id: string; kp_name: string },
): RecommendationItem {
  return {
    kp_code: overrides.kp_id,
    subject_id: "subject-1",
    subject_name: "Python 程序设计",
    chapter_id: "chapter-2",
    chapter_name: "函数",
    bloom_level: "apply",
    mastery: 0.42,
    overall: 0.4,
    recent_accuracy: null,
    recent_sample_count: 0,
    score: 1,
    recommended_path: "current",
    reason: "掌握度低于阈值",
    paths: [],
    ...overrides,
  };
}

describe("buildKnowledgeMapGraph", () => {
  it("只保留启用章节与考点，按章节与考点排序并计算三档状态", () => {
    const graph = buildKnowledgeMapGraph(treeFixture(), masteryFixture(), "subject-1");
    expect(graph).not.toBeNull();
    expect(graph!.subjectName).toBe("Python 程序设计");
    expect(graph!.nodes.map((node) => node.id)).toEqual([
      "p-expr",
      "p-var",
      "p-iso",
      "p-arg",
      "p-func",
    ]);
    const status = new Map(graph!.nodes.map((node) => [node.id, node.status]));
    expect(status.get("p-var")).toBe("mastered");
    expect(status.get("p-expr")).toBe("weak");
    // 已作答但 overall 恰为 0.6 属于已掌握；未作答即使有 overall 也属于未学习。
    expect(status.get("p-func")).toBe("mastered");
    expect(status.get("p-arg")).toBe("unlearned");
    expect(status.get("p-iso")).toBe("unlearned");
    const arg = graph!.nodes.find((node) => node.id === "p-arg")!;
    expect(arg.overall).toBe(0.35);
    expect(arg.answeredCount).toBe(0);
    const func = graph!.nodes.find((node) => node.id === "p-func")!;
    expect(func.chapterName).toBe("函数");
    expect(func.chapterSortOrder).toBe(2);
  });

  it("只保留同课程两端都在图中的关系，去重并忽略自环", () => {
    const graph = buildKnowledgeMapGraph(treeFixture(), masteryFixture(), "subject-1")!;
    expect(graph.edges.map((edge) => edge.id)).toEqual([
      "p-var->p-expr",
      "p-expr->p-func",
      "p-arg->p-func",
    ]);
    const expr = graph.nodes.find((node) => node.id === "p-expr")!;
    expect(expr.prerequisiteIds).toEqual(["p-var"]);
    expect(expr.dependentIds).toEqual(["p-func"]);
    const func = graph.nodes.find((node) => node.id === "p-func")!;
    expect(func.prerequisiteIds).toEqual(["p-expr", "p-arg"]);
  });

  it("保留认知层次与难度等详情字段，未知课程返回 null", () => {
    const graph = buildKnowledgeMapGraph(treeFixture(), masteryFixture(), "subject-1")!;
    const expr = graph.nodes.find((node) => node.id === "p-expr")!;
    expect(expr.levels.map((level) => level.bloomLevel)).toEqual(["understand", "apply"]);
    expect(expr.levels[1]!.value).toBe(0.3);
    expect(expr.difficulty).toBe("basic");
    expect(expr.bloomLevels).toEqual(["understand"]);
    expect(buildKnowledgeMapGraph(treeFixture(), masteryFixture(), "missing")).toBeNull();
  });

  it("没有掌握度总览时全部按未学习展示", () => {
    const graph = buildKnowledgeMapGraph(treeFixture(), null, "subject-2")!;
    expect(graph.nodes).toHaveLength(1);
    expect(graph.nodes[0]!.status).toBe("unlearned");
    expect(graph.edges).toEqual([]);
  });
});

describe("pickMapSubject", () => {
  it("指定课程存在时直接使用，即使该课程暂无考点", () => {
    expect(
      pickMapSubject(treeFixture(), masteryFixture(), "subject-2", []),
    ).toBe("subject-2");
    expect(
      pickMapSubject(treeFixture(), masteryFixture(), "missing", []),
    ).toBeNull();
  });

  it("未指定课程时优先取推荐第一名所属且有考点的课程", () => {
    const items = [
      recommendation({ kp_id: "p-expr", kp_name: "表达式" }),
      recommendation({ kp_id: "p-list", kp_name: "顺序表", subject_id: "subject-2" }),
    ];
    expect(pickMapSubject(treeFixture(), masteryFixture(), null, [items[0]!])).toBe(
      "subject-1",
    );
    expect(
      pickMapSubject(treeFixture(), masteryFixture(), "", [
        recommendation({ kp_id: "gone", kp_name: "不存在", subject_id: "missing" }),
        items[1]!,
      ]),
    ).toBe("subject-2");
  });

  it("没有推荐时取第一个有启用考点的课程，没有任何考点时返回 null", () => {
    expect(pickMapSubject(treeFixture(), masteryFixture(), null, [])).toBe("subject-1");
    const empty: KnowledgeTree = {
      subjects: [
        {
          ...treeFixture().subjects[1]!,
          chapters: [{ ...treeFixture().subjects[1]!.chapters![0]!, knowledge_points: [] }],
        },
      ],
      relations: [],
    };
    expect(pickMapSubject(empty, masteryFixture(), null, [])).toBeNull();
  });
});

describe("deriveLearningRoute", () => {
  const nodes = buildKnowledgeMapGraph(treeFixture(), masteryFixture(), "subject-1")!.nodes;

  it("按 Top3 派生路线，补前驱排在前置考点与当前考点之前并去重截断到 4 步", () => {
    const items = [
      recommendation({
        kp_id: "p-func",
        kp_name: "函数定义",
        recommended_path: "prerequisite",
        reason: "前置「表达式」薄弱",
        paths: [
          {
            path: "prerequisite",
            applicable: true,
            recommended: true,
            reason: "前置「表达式」薄弱",
            scope_kp_id: "p-expr",
            scope_kp_name: "表达式",
            bloom_level: "apply",
            count: 10,
          },
        ],
      }),
      recommendation({ kp_id: "p-expr", kp_name: "表达式", recommended_path: "current", reason: "当前薄弱" }),
      recommendation({ kp_id: "p-iso", kp_name: "孤立考点", recommended_path: "consolidate", reason: "需要巩固" }),
      recommendation({ kp_id: "p-arg", kp_name: "函数参数", recommended_path: "current", reason: "超出的第 5 步" }),
    ];
    const route = deriveLearningRoute(nodes, items);
    expect(route.map((step) => [step.kpId, step.label, step.order])).toEqual([
      ["p-expr", "补前驱", 1],
      ["p-func", "攻当前", 2],
      ["p-iso", "巩固", 3],
      ["p-arg", "攻当前", 4],
    ]);
    expect(route[0]!.reason).toBe("前置「表达式」薄弱");
    expect(route[1]!.reason).toContain("函数定义");
  });

  it("跳过不属于当前课程的推荐项并正确处理前置范围等于当前考点的情况", () => {
    const items = [
      recommendation({ kp_id: "p-list", kp_name: "顺序表", subject_id: "subject-2" }),
      recommendation({
        kp_id: "p-expr",
        kp_name: "表达式",
        recommended_path: "prerequisite",
        paths: [
          {
            path: "prerequisite",
            applicable: true,
            recommended: true,
            reason: "前置缺失",
            scope_kp_id: null,
            scope_kp_name: null,
            bloom_level: null,
            count: 10,
          },
        ],
      }),
    ];
    const route = deriveLearningRoute(nodes, items);
    expect(route.map((step) => [step.kpId, step.label])).toEqual([["p-expr", "攻当前"]]);
  });
});

describe("highlightedRouteEdgeIds", () => {
  const graph = buildKnowledgeMapGraph(treeFixture(), masteryFixture(), "subject-1")!;

  it("只高亮相邻两步之间真实存在的前驱边", () => {
    const route = deriveLearningRoute(graph.nodes, [
      recommendation({
        kp_id: "p-func",
        kp_name: "函数定义",
        recommended_path: "prerequisite",
        reason: "前置薄弱",
        paths: [
          {
            path: "prerequisite",
            applicable: true,
            recommended: true,
            reason: "前置薄弱",
            scope_kp_id: "p-expr",
            scope_kp_name: "表达式",
            bloom_level: "apply",
            count: 10,
          },
        ],
      }),
      recommendation({ kp_id: "p-iso", kp_name: "孤立考点", recommended_path: "consolidate" }),
    ]);
    const highlighted = highlightedRouteEdgeIds(route, graph.edges);
    expect([...highlighted]).toEqual(["p-expr->p-func"]);
  });
});

describe("layoutKnowledgeMap", () => {
  const options = {
    nodeWidth: 140,
    nodeHeight: 48,
    columnGap: 52,
    rowGap: 16,
    padding: 8,
    gridMaxColumns: 4,
  };

  it("按最长前驱路径分层，后继列在前驱列右侧，孤立考点单独成区且不重叠", () => {
    const graph = buildKnowledgeMapGraph(treeFixture(), masteryFixture(), "subject-1")!;
    const layout = layoutKnowledgeMap(graph.nodes, graph.edges, options);
    const pos = layout.positions;
    // 变量赋值、函数参数无前置在第一列；表达式在其后；函数定义在最右列。
    expect(pos["p-var"]!.x).toBe(8);
    expect(pos["p-arg"]!.x).toBe(8);
    expect(pos["p-expr"]!.x).toBe(8 + 140 + 52);
    expect(pos["p-func"]!.x).toBe(8 + (140 + 52) * 2);
    // 孤立考点在连通块右侧。
    expect(pos["p-iso"]!.x).toBeGreaterThan(pos["p-func"]!.x + 140);
    for (const a of Object.entries(pos)) {
      expect(a[1]!.x).toBeGreaterThanOrEqual(0);
      expect(a[1]!.y).toBeGreaterThanOrEqual(0);
      expect(a[1]!.x + 140).toBeLessThanOrEqual(layout.width);
      expect(a[1]!.y + 48).toBeLessThanOrEqual(layout.height);
      for (const b of Object.entries(pos)) {
        if (a[0] >= b[0]) continue;
        const overlapX = a[1]!.x < b[1]!.x + 140 && b[1]!.x < a[1]!.x + 140;
        const overlapY = a[1]!.y < b[1]!.y + 48 && b[1]!.y < a[1]!.y + 48;
        expect(overlapX && overlapY).toBe(false);
      }
    }
  });

  it("没有关系时按网格排布，所有节点都获得位置", () => {
    const nodes = Array.from({ length: 6 }, (_, index) => ({
      id: `n-${index}`,
      code: `n-${index}`,
      name: `节点 ${index}`,
      chapterId: "c",
      chapterName: "章",
      chapterSortOrder: 0,
      sortOrder: index,
      description: null,
      difficulty: "basic" as const,
      bloomLevels: [],
      overall: 0,
      answeredCount: 0,
      status: "unlearned" as const,
      levels: [],
      prerequisiteIds: [],
      dependentIds: [],
    }));
    const layout = layoutKnowledgeMap(nodes, [], options);
    expect(Object.keys(layout.positions)).toHaveLength(6);
    const xs = new Set(Object.values(layout.positions).map((p) => p.x));
    expect(xs.size).toBeGreaterThan(1);
    expect(layout.width).toBeLessThan(6 * 140 + 8 * 52);
  });

  it("遇到环路时仍能完成分层且所有节点都有位置", () => {
    const graph = buildKnowledgeMapGraph(treeFixture(), masteryFixture(), "subject-1")!;
    const edges = [
      ...graph.edges,
      { id: "p-expr->p-var", source: "p-expr", target: "p-var", strength: 1 },
      { id: "p-func->p-var", source: "p-func", target: "p-var", strength: 1 },
    ];
    const layout = layoutKnowledgeMap(graph.nodes, edges, options);
    expect(Object.keys(layout.positions)).toHaveLength(graph.nodes.length);
    expect(Number.isFinite(layout.width)).toBe(true);
    expect(Number.isFinite(layout.height)).toBe(true);
  });
});

describe("selectCompactGraph", () => {
  const graph = buildKnowledgeMapGraph(treeFixture(), masteryFixture(), "subject-1")!;

  it("只保留路线节点及 1 跳邻接点，最多 8 个，并保留两端都在子图中的边", () => {
    const route = deriveLearningRoute(graph.nodes, [
      recommendation({ kp_id: "p-func", kp_name: "函数定义", recommended_path: "current" }),
    ]);
    const compact = selectCompactGraph(graph, route, 8);
    expect(compact.nodes.map((node) => node.id)).toEqual([
      "p-expr",
      "p-arg",
      "p-func",
    ]);
    // 只保留路线节点的直接前驱 / 后继（p-arg、p-expr），两端都在子图中的边才保留；孤立考点不进入。
    expect(compact.edges.map((edge) => edge.id)).toEqual([
      "p-expr->p-func",
      "p-arg->p-func",
    ]);
  });

  it("没有路线时返回空节点与空边", () => {
    const compact = selectCompactGraph(graph, [], 8);
    expect(compact.nodes).toEqual([]);
    expect(compact.edges).toEqual([]);
  });
});
