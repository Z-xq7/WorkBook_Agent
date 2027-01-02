import type { Difficulty, KnowledgeTree, Subject } from "@/api/knowledge";
import type { MasteryOverview } from "@/api/mastery";
import type { RecommendationItem, RecommendationPath } from "@/api/recommendations";

export type MapNodeStatus = "mastered" | "weak" | "unlearned";

export interface KnowledgeMapLevel {
  bloomLevel: string;
  value: number;
  answeredCount: number;
}

export interface KnowledgeMapNode {
  id: string;
  code: string;
  name: string;
  chapterId: string;
  chapterName: string;
  chapterSortOrder: number;
  sortOrder: number;
  description: string | null;
  difficulty: Difficulty;
  bloomLevels: string[];
  overall: number;
  answeredCount: number;
  status: MapNodeStatus;
  levels: KnowledgeMapLevel[];
  prerequisiteIds: string[];
  dependentIds: string[];
}

export interface KnowledgeMapEdge {
  id: string;
  source: string;
  target: string;
  strength: number;
}

export interface KnowledgeMapGraph {
  subjectId: string;
  subjectName: string;
  nodes: KnowledgeMapNode[];
  edges: KnowledgeMapEdge[];
}

export interface LearningRouteStep {
  kpId: string;
  kpName: string;
  path: RecommendationPath;
  label: string;
  reason: string;
  order: number;
}

export interface LayoutOptions {
  nodeWidth: number;
  nodeHeight: number;
  columnGap: number;
  rowGap: number;
  padding: number;
  gridMaxColumns: number;
}

export interface MapLayout {
  width: number;
  height: number;
  positions: Record<string, { x: number; y: number }>;
}

export const PATH_LABELS: Record<RecommendationPath, string> = {
  prerequisite: "补前驱",
  current: "攻当前",
  consolidate: "巩固",
};

export const MASTERY_MASTERED_THRESHOLD = 0.6;
export const MAX_ROUTE_STEPS = 4;

type MasteryPointRecord =
  MasteryOverview["subjects"][number]["knowledge_points"][number];

function activeChapters(subject: Subject) {
  return [...(subject.chapters ?? [])]
    .filter((chapter) => chapter.is_active !== false)
    .sort(
      (a, b) =>
        a.sort_order - b.sort_order || a.code.localeCompare(b.code),
    );
}

function activePoints(chapter: NonNullable<Subject["chapters"]>[number]) {
  return [...(chapter.knowledge_points ?? [])]
    .filter((point) => point.is_active !== false)
    .sort(
      (a, b) =>
        a.sort_order - b.sort_order || a.code.localeCompare(b.code),
    );
}

function activePointCount(subject: Subject): number {
  return activeChapters(subject).reduce(
    (total, chapter) => total + activePoints(chapter).length,
    0,
  );
}

/**
 * 选择知识地图展示的单门课程：指定课程优先；否则取推荐第一名所属课程；
 * 再否则取第一门有启用考点的课程。
 */
export function pickMapSubject(
  tree: KnowledgeTree,
  _mastery: MasteryOverview | null,
  requestedId: string | null | undefined,
  recommendations: readonly RecommendationItem[],
): string | null {
  const subjects = tree.subjects ?? [];
  const byId = new Map(subjects.map((subject) => [subject.id, subject]));
  if (requestedId) {
    return byId.has(requestedId) ? requestedId : null;
  }
  for (const item of recommendations) {
    const subject = byId.get(item.subject_id);
    if (subject && activePointCount(subject) > 0) return subject.id;
  }
  const first = subjects.find((subject) => activePointCount(subject) > 0);
  return first?.id ?? null;
}

function nodeStatus(answeredCount: number, overall: number): MapNodeStatus {
  if (answeredCount <= 0) return "unlearned";
  return overall < MASTERY_MASTERED_THRESHOLD ? "weak" : "mastered";
}

interface RawRelation {
  source: string;
  target: string;
  strength: number;
}

/** 从一个启用课程构建画图所需的节点、边与掌握状态。 */
export function buildKnowledgeMapGraph(
  tree: KnowledgeTree,
  mastery: MasteryOverview | null,
  subjectId: string,
): KnowledgeMapGraph | null {
  const subject = (tree.subjects ?? []).find((item) => item.id === subjectId);
  if (!subject) return null;

  const masteryPoints = new Map<string, MasteryPointRecord>();
  for (const entry of mastery?.subjects ?? []) {
    for (const point of entry.knowledge_points) {
      masteryPoints.set(point.id, point);
    }
  }

  const nodes: KnowledgeMapNode[] = [];
  const fallbackRelations: RawRelation[] = [];
  for (const chapter of activeChapters(subject)) {
    const points = activePoints(chapter);
    for (const point of points) {
      const record = masteryPoints.get(point.id);
      const answeredCount = record?.answered_count ?? 0;
      const overall = record?.overall ?? 0;
      nodes.push({
        id: point.id,
        code: point.code,
        name: point.name,
        chapterId: chapter.id,
        chapterName: chapter.name,
        chapterSortOrder: chapter.sort_order,
        sortOrder: point.sort_order,
        description: point.description ?? null,
        difficulty: point.reference_difficulty,
        bloomLevels: [...(point.bloom_levels ?? [])],
        overall,
        answeredCount,
        status: nodeStatus(answeredCount, overall),
        levels: (record?.levels ?? []).map((level) => ({
          bloomLevel: level.bloom_level,
          value: level.value,
          answeredCount: level.answered_count,
        })),
        prerequisiteIds: [],
        dependentIds: [],
      });
      for (const relation of point.prerequisites ?? []) {
        fallbackRelations.push({
          source: relation.prerequisite_id,
          target: relation.knowledge_point_id,
          strength: Number(relation.strength) || 0,
        });
      }
    }
  }

  const nodeIds = new Set(nodes.map((node) => node.id));
  const relations: RawRelation[] = (tree.relations ?? []).map((relation) => ({
    source: relation.prerequisite_id,
    target: relation.knowledge_point_id,
    strength: Number(relation.strength) || 0,
  }));
  const rawRelations = relations.length > 0 ? relations : fallbackRelations;

  const edges: KnowledgeMapEdge[] = [];
  const seen = new Set<string>();
  const prerequisites = new Map<string, string[]>();
  const dependents = new Map<string, string[]>();
  for (const relation of rawRelations) {
    if (
      !nodeIds.has(relation.source) ||
      !nodeIds.has(relation.target) ||
      relation.source === relation.target
    ) {
      continue;
    }
    const key = `${relation.source}->${relation.target}`;
    if (seen.has(key)) continue;
    seen.add(key);
    edges.push({
      id: key,
      source: relation.source,
      target: relation.target,
      strength: relation.strength,
    });
    prerequisites.set(relation.target, [
      ...(prerequisites.get(relation.target) ?? []),
      relation.source,
    ]);
    dependents.set(relation.source, [
      ...(dependents.get(relation.source) ?? []),
      relation.target,
    ]);
  }
  for (const node of nodes) {
    node.prerequisiteIds = prerequisites.get(node.id) ?? [];
    node.dependentIds = dependents.get(node.id) ?? [];
  }
  return { subjectId: subject.id, subjectName: subject.name, nodes, edges };
}

/** 由推荐 Top3 派生 2—4 步学习路线；补前驱项展开为「前置 → 当前」。 */
export function deriveLearningRoute(
  nodes: readonly KnowledgeMapNode[],
  items: readonly RecommendationItem[],
): LearningRouteStep[] {
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const steps: LearningRouteStep[] = [];
  const seen = new Set<string>();
  const push = (
    kpId: string,
    path: RecommendationPath,
    reason: string,
    kpName?: string,
  ): void => {
    const node = byId.get(kpId);
    if (!node || seen.has(kpId)) return;
    seen.add(kpId);
    steps.push({
      kpId,
      kpName: kpName ?? node.name,
      path,
      label: PATH_LABELS[path],
      reason,
      order: steps.length + 1,
    });
  };

  for (const item of items) {
    if (!byId.has(item.kp_id)) continue;
    if (item.recommended_path === "prerequisite") {
      const option = (item.paths ?? []).find(
        (entry) => entry.path === "prerequisite",
      );
      const scopeId = option?.scope_kp_id ?? null;
      if (scopeId && byId.has(scopeId) && scopeId !== item.kp_id) {
        push(scopeId, "prerequisite", option?.reason ?? item.reason);
        push(
          item.kp_id,
          "current",
          `补强前置考点后，继续练习「${byId.get(item.kp_id)?.name ?? item.kp_name}」。`,
          item.kp_name,
        );
      } else {
        push(item.kp_id, "current", item.reason, item.kp_name);
      }
    } else {
      push(item.kp_id, item.recommended_path, item.reason, item.kp_name);
    }
    if (steps.length >= MAX_ROUTE_STEPS) break;
  }
  return steps.slice(0, MAX_ROUTE_STEPS);
}

/** 相邻两步在图中存在直接前驱边时才高亮该边，不伪造连线。 */
export function highlightedRouteEdgeIds(
  route: readonly LearningRouteStep[],
  edges: readonly KnowledgeMapEdge[],
): Set<string> {
  const edgeIds = new Set(edges.map((edge) => edge.id));
  const highlighted = new Set<string>();
  for (let index = 0; index < route.length - 1; index += 1) {
    const current = route[index]!;
    const next = route[index + 1]!;
    const edgeId = `${current.kpId}->${next.kpId}`;
    if (edgeIds.has(edgeId)) highlighted.add(edgeId);
  }
  return highlighted;
}

/** 精简版只保留路线节点与它们的一跳邻接点，最多 limit 个节点。 */
export function selectCompactGraph(
  graph: KnowledgeMapGraph,
  route: readonly LearningRouteStep[],
  limit = 8,
): KnowledgeMapGraph {
  const nodeIds = new Set(graph.nodes.map((node) => node.id));
  const selected = new Set<string>();
  for (const step of route) {
    if (nodeIds.has(step.kpId)) selected.add(step.kpId);
  }
  if (selected.size === 0) {
    return { ...graph, nodes: [], edges: [] };
  }
  const max = Math.max(limit, selected.size);
  for (const edge of graph.edges) {
    if (selected.size >= max) break;
    if (selected.has(edge.source) && !selected.has(edge.target)) {
      selected.add(edge.target);
    }
    if (selected.size >= max) break;
    if (selected.has(edge.target) && !selected.has(edge.source)) {
      selected.add(edge.source);
    }
  }
  const nodes = graph.nodes.filter((node) => selected.has(node.id));
  const edges = graph.edges.filter(
    (edge) => selected.has(edge.source) && selected.has(edge.target),
  );
  return { ...graph, nodes, edges };
}

function layoutGrid(
  ids: readonly string[],
  options: LayoutOptions,
): { positions: Map<string, { x: number; y: number }>; width: number; height: number; columns: number; rows: number } {
  const { nodeWidth: W, nodeHeight: H, columnGap: gapX, rowGap: gapY, gridMaxColumns } = options;
  const columns =
    ids.length === 0
      ? 0
      : Math.max(
          1,
          Math.min(gridMaxColumns, Math.ceil(Math.sqrt(ids.length * 1.4))),
        );
  const rows = columns > 0 ? Math.ceil(ids.length / columns) : 0;
  const width = columns > 0 ? columns * W + (columns - 1) * gapX : 0;
  const height = rows > 0 ? rows * H + (rows - 1) * gapY : 0;
  const positions = new Map<string, { x: number; y: number }>();
  ids.forEach((id, index) => {
    const column = Math.floor(index / rows);
    const row = index % rows;
    positions.set(id, {
      x: column * (W + gapX),
      y: row * (H + gapY),
    });
  });
  return { positions, width, height, columns, rows };
}

/** 分层布局：最长前驱路径分列 + 重心排序；孤立节点放入单独网格区。 */
export function layoutKnowledgeMap(
  nodes: readonly KnowledgeMapNode[],
  edges: readonly KnowledgeMapEdge[],
  options: LayoutOptions,
): MapLayout {
  const { nodeWidth: W, nodeHeight: H, columnGap: gapX, rowGap: gapY, padding: pad } = options;
  if (nodes.length === 0) return { width: 0, height: 0, positions: {} };

  const ids = new Set(nodes.map((node) => node.id));
  const outgoing = new Map<string, string[]>();
  const incoming = new Map<string, string[]>();
  for (const id of ids) {
    outgoing.set(id, []);
    incoming.set(id, []);
  }
  for (const edge of edges) {
    if (!ids.has(edge.source) || !ids.has(edge.target) || edge.source === edge.target) {
      continue;
    }
    const targets = outgoing.get(edge.source)!;
    if (targets.includes(edge.target)) continue;
    targets.push(edge.target);
    incoming.get(edge.target)!.push(edge.source);
  }
  const connected = new Set<string>();
  for (const node of nodes) {
    if ((incoming.get(node.id)?.length ?? 0) > 0 || (outgoing.get(node.id)?.length ?? 0) > 0) {
      connected.add(node.id);
    }
  }

  const layerOf = new Map<string, number>();
  const visiting = new Set<string>();
  const computeLayer = (id: string): number => {
    const cached = layerOf.get(id);
    if (cached !== undefined) return cached;
    if (visiting.has(id)) return 0;
    visiting.add(id);
    let layer = 0;
    for (const pred of incoming.get(id) ?? []) {
      if (connected.has(pred)) layer = Math.max(layer, computeLayer(pred) + 1);
    }
    visiting.delete(id);
    layerOf.set(id, layer);
    return layer;
  };
  for (const node of nodes) {
    if (connected.has(node.id)) computeLayer(node.id);
  }

  const byLayer = new Map<number, string[]>();
  for (const node of nodes) {
    if (!connected.has(node.id)) continue;
    const layer = layerOf.get(node.id) ?? 0;
    const list = byLayer.get(layer) ?? [];
    list.push(node.id);
    byLayer.set(layer, list);
  }
  const columnNodes = [...byLayer.keys()]
    .sort((a, b) => a - b)
    .map((key) => byLayer.get(key)!);

  const orderIndex = new Map<string, number>();
  const refreshOrder = (): void => {
    for (const column of columnNodes) {
      column.forEach((id, index) => orderIndex.set(id, index));
    }
  };
  refreshOrder();
  for (let iteration = 0; iteration < 3; iteration += 1) {
    for (let columnIndex = 0; columnIndex < columnNodes.length; columnIndex += 1) {
      const column = columnNodes[columnIndex]!;
      const scored = column.map((id, index) => {
        const preds = (incoming.get(id) ?? []).filter(
          (pred) => connected.has(pred) && orderIndex.has(pred),
        );
        const score =
          preds.length > 0
            ? preds.reduce((sum, pred) => sum + (orderIndex.get(pred) ?? 0), 0) /
              preds.length
            : index;
        return { id, score, index };
      });
      scored.sort((a, b) => a.score - b.score || a.index - b.index);
      columnNodes[columnIndex] = scored.map((item) => item.id);
      refreshOrder();
    }
    for (let columnIndex = columnNodes.length - 1; columnIndex >= 0; columnIndex -= 1) {
      const column = columnNodes[columnIndex]!;
      const scored = column.map((id, index) => {
        const succs = (outgoing.get(id) ?? []).filter(
          (succ) => connected.has(succ) && orderIndex.has(succ),
        );
        const score =
          succs.length > 0
            ? succs.reduce((sum, succ) => sum + (orderIndex.get(succ) ?? 0), 0) /
              succs.length
            : index;
        return { id, score, index };
      });
      scored.sort((a, b) => a.score - b.score || a.index - b.index);
      columnNodes[columnIndex] = scored.map((item) => item.id);
      refreshOrder();
    }
  }

  const connectedRows = columnNodes.reduce((max, column) => Math.max(max, column.length), 0);
  const connectedCols = columnNodes.length;
  const connectedWidth =
    connectedCols > 0 ? connectedCols * W + (connectedCols - 1) * gapX : 0;
  const connectedHeight =
    connectedRows > 0 ? connectedRows * H + (connectedRows - 1) * gapY : 0;

  const isolated = nodes.filter((node) => !connected.has(node.id)).map((node) => node.id);
  const grid = layoutGrid(isolated, options);
  const blockGap = connectedCols > 0 && grid.columns > 0 ? Math.round(gapX * 1.5) : 0;
  const totalHeight = Math.max(connectedHeight, grid.height);
  const width = pad * 2 + connectedWidth + blockGap + grid.width;
  const height = pad * 2 + totalHeight;

  const positions: Record<string, { x: number; y: number }> = {};
  const connectedTop = pad + (totalHeight - connectedHeight) / 2;
  columnNodes.forEach((column, columnIndex) => {
    const columnHeight = column.length * H + (column.length - 1) * gapY;
    const top = connectedTop + (connectedHeight - columnHeight) / 2;
    column.forEach((id, row) => {
      positions[id] = {
        x: Math.round(pad + columnIndex * (W + gapX)),
        y: Math.round(top + row * (H + gapY)),
      };
    });
  });
  const gridLeft = pad + connectedWidth + blockGap;
  const gridTop = pad + (totalHeight - grid.height) / 2;
  for (const [id, position] of grid.positions) {
    positions[id] = {
      x: Math.round(gridLeft + position.x),
      y: Math.round(gridTop + position.y),
    };
  }
  return {
    width: Math.round(width),
    height: Math.round(height),
    positions,
  };
}
