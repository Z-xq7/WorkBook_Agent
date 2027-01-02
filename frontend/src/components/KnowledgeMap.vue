<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { ApiError } from "@/api/http";
import { listTree, type KnowledgeTree } from "@/api/knowledge";
import { getMasteryOverview, type MasteryOverview } from "@/api/mastery";
import {
  getRecommendations,
  type RecommendationItem,
} from "@/api/recommendations";
import { bloomLabel } from "@/utils/displayLabels";
import {
  buildKnowledgeMapGraph,
  deriveLearningRoute,
  highlightedRouteEdgeIds,
  layoutKnowledgeMap,
  pickMapSubject,
  selectCompactGraph,
  type KnowledgeMapEdge,
  type KnowledgeMapGraph,
  type KnowledgeMapNode,
  type LayoutOptions,
  type MapNodeStatus,
} from "@/utils/knowledgeMap";

const FULL_LAYOUT: LayoutOptions = {
  nodeWidth: 124,
  nodeHeight: 46,
  columnGap: 38,
  rowGap: 14,
  padding: 8,
  gridMaxColumns: 4,
};
const COMPACT_LAYOUT: LayoutOptions = {
  nodeWidth: 96,
  nodeHeight: 40,
  columnGap: 20,
  rowGap: 12,
  padding: 4,
  gridMaxColumns: 3,
};
const COMPACT_NODE_LIMIT = 6;
const STATUS_LABELS: Record<MapNodeStatus, string> = {
  mastered: "已掌握",
  weak: "待加强",
  unlearned: "未学习",
};
const DIFFICULTY_LABELS: Record<string, string> = {
  basic: "基础",
  intermediate: "提高",
  advanced: "进阶",
};

let markerSeed = 0;

const props = withDefaults(
  defineProps<{
    variant?: "full" | "compact";
    subjectId?: string | null;
    mastery?: MasteryOverview | null;
    masteryLoading?: boolean;
  }>(),
  { variant: "full", subjectId: null, masteryLoading: false },
);

const router = useRouter();
const instanceSeed = ++markerSeed;
const arrowId = `knowledge-map-arrow-${instanceSeed}`;
const arrowActiveId = `knowledge-map-arrow-active-${instanceSeed}`;

const rootRef = ref<HTMLElement | null>(null);
const drawerCloseRef = ref<HTMLButtonElement | null>(null);
const tree = ref<KnowledgeTree | null>(null);
const localMastery = ref<MasteryOverview | null>(null);
const recommendations = ref<RecommendationItem[]>([]);
const loading = ref(true);
const error = ref("");
const routeError = ref("");
const activeNodeId = ref<string | null>(null);
const hoveredNodeId = ref<string | null>(null);
const returnFocusId = ref<string | null>(null);
let loadSerial = 0;
let recSerial = 0;

const externalMastery = computed(() => props.mastery !== undefined);
const effectiveMastery = computed<MasteryOverview | null>(() =>
  externalMastery.value ? (props.mastery ?? null) : localMastery.value,
);
const layoutOptions = computed(() =>
  props.variant === "compact" ? COMPACT_LAYOUT : FULL_LAYOUT,
);

const graph = computed<KnowledgeMapGraph | null>(() => {
  if (!tree.value) return null;
  const subjectId = pickMapSubject(
    tree.value,
    effectiveMastery.value,
    props.subjectId ?? null,
    recommendations.value,
  );
  if (!subjectId) return null;
  return buildKnowledgeMapGraph(tree.value, effectiveMastery.value, subjectId);
});
const route = computed(() =>
  graph.value ? deriveLearningRoute(graph.value.nodes, recommendations.value) : [],
);
const activeGraph = computed<KnowledgeMapGraph | null>(() => {
  const current = graph.value;
  if (!current) return null;
  return props.variant === "compact"
    ? selectCompactGraph(current, route.value, COMPACT_NODE_LIMIT)
    : current;
});
const stateKind = computed<
  "loading" | "error" | "mastery-unavailable" | "empty" | "compact-empty" | "ready"
>(() => {
  const masteryValue = externalMastery.value ? (props.mastery ?? null) : null;
  if (loading.value || (externalMastery.value && masteryValue === null && props.masteryLoading)) {
    return "loading";
  }
  if (error.value) return "error";
  if (externalMastery.value && masteryValue === null) return "mastery-unavailable";
  if (!graph.value || graph.value.nodes.length === 0) return "empty";
  if (props.variant === "compact" && route.value.length === 0) return "compact-empty";
  return "ready";
});

const layout = computed(() => {
  const current = activeGraph.value;
  if (!current) return null;
  return layoutKnowledgeMap(current.nodes, current.edges, layoutOptions.value);
});
const routeOrder = computed(
  () => new Map(route.value.map((step, index) => [step.kpId, index + 1])),
);
const placedNodes = computed(() => {
  const current = activeGraph.value;
  const currentLayout = layout.value;
  if (!current || !currentLayout) return [];
  return current.nodes.flatMap((node) => {
    const position = currentLayout.positions[node.id];
    if (!position) return [];
    return [
      {
        node,
        x: position.x,
        y: position.y,
        routeOrder: routeOrder.value.get(node.id) ?? 0,
      },
    ];
  });
});

function edgePath(
  source: { x: number; y: number },
  target: { x: number; y: number },
  options: LayoutOptions,
): string {
  const sx = source.x + options.nodeWidth;
  const sy = source.y + options.nodeHeight / 2;
  const tx = target.x;
  const ty = target.y + options.nodeHeight / 2;
  if (tx > sx) {
    const mid = (sx + tx) / 2;
    return `M ${sx} ${sy} C ${mid} ${sy}, ${mid} ${ty}, ${tx} ${ty}`;
  }
  const offset = Math.max(sx, tx + options.nodeWidth) + 26;
  return `M ${sx} ${sy} C ${offset} ${sy}, ${offset} ${ty}, ${tx + options.nodeWidth} ${ty}`;
}

const placedEdges = computed(() => {
  const current = activeGraph.value;
  const currentLayout = layout.value;
  if (!current || !currentLayout) return [];
  const highlighted = highlightedRouteEdgeIds(route.value, current.edges);
  return current.edges.flatMap((edge: KnowledgeMapEdge) => {
    const source = currentLayout.positions[edge.source];
    const target = currentLayout.positions[edge.target];
    if (!source || !target) return [];
    return [
      {
        ...edge,
        highlighted: highlighted.has(edge.id),
        d: edgePath(source, target, layoutOptions.value),
      },
    ];
  });
});

const canvasStyle = computed(() => {
  const currentLayout = layout.value;
  return currentLayout
    ? { width: `${currentLayout.width}px`, height: `${currentLayout.height}px` }
    : {};
});

interface TooltipState {
  name: string;
  detail: string;
  left: number;
  top: number;
  placement: "above" | "below";
}

const tooltip = computed<TooltipState | null>(() => {
  const id = hoveredNodeId.value;
  const current = activeGraph.value;
  const currentLayout = layout.value;
  if (!id || !current || !currentLayout) return null;
  const node = current.nodes.find((item) => item.id === id);
  const position = currentLayout.positions[id];
  if (!node || !position) return null;
  const options = layoutOptions.value;
  const above = position.y > 54;
  const left = Math.max(
    74,
    Math.min(currentLayout.width - 74, position.x + options.nodeWidth / 2),
  );
  return {
    name: node.name,
    detail:
      node.answeredCount > 0
        ? `${STATUS_LABELS[node.status]} · 掌握度 ${percent(node.overall)} · 已作答 ${node.answeredCount} 题`
        : `${STATUS_LABELS[node.status]} · 尚未作答`,
    left,
    top: above ? position.y - 8 : position.y + options.nodeHeight + 8,
    placement: above ? "above" : "below",
  };
});

const activeNode = computed<KnowledgeMapNode | null>(() => {
  const id = activeNodeId.value;
  if (!id || !graph.value) return null;
  return graph.value.nodes.find((node) => node.id === id) ?? null;
});
const activeRouteStep = computed(
  () => route.value.find((step) => step.kpId === activeNodeId.value) ?? null,
);
const activePrerequisites = computed(() =>
  relatedNodes(activeNode.value?.prerequisiteIds),
);
const activeDependents = computed(() =>
  relatedNodes(activeNode.value?.dependentIds),
);

function relatedNodes(ids: string[] | undefined): KnowledgeMapNode[] {
  if (!ids || !graph.value) return [];
  const nodes = graph.value.nodes;
  return ids.flatMap((id) => {
    const node = nodes.find((item) => item.id === id);
    return node ? [node] : [];
  });
}

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function difficultyLabel(value: string): string {
  return DIFFICULTY_LABELS[value] ?? value;
}

function nodeMetaText(node: KnowledgeMapNode): string {
  if (node.status === "unlearned") return STATUS_LABELS.unlearned;
  return `${STATUS_LABELS[node.status]} · ${percent(node.overall)}`;
}

function nodeAriaLabel(node: KnowledgeMapNode, order: number): string {
  const masteryText =
    node.answeredCount > 0
      ? `掌握度 ${percent(node.overall)}，已作答 ${node.answeredCount} 题`
      : "尚未作答";
  const routeText = order > 0 ? `，建议路线第 ${order} 步` : "";
  return `${node.name}，${STATUS_LABELS[node.status]}，${masteryText}${routeText}`;
}

async function load(): Promise<void> {
  const serial = ++loadSerial;
  const recToken = ++recSerial;
  loading.value = true;
  error.value = "";
  const [treeResult, masteryResult, recResult] = await Promise.allSettled([
    listTree(false),
    externalMastery.value ? Promise.resolve(null) : getMasteryOverview(),
    getRecommendations(props.subjectId || undefined),
  ]);
  if (serial !== loadSerial) return;
  try {
    if (treeResult.status === "rejected") throw treeResult.reason;
    if (!externalMastery.value && masteryResult.status === "rejected") {
      throw masteryResult.reason;
    }
    tree.value = treeResult.value;
    if (!externalMastery.value && masteryResult.status === "fulfilled") {
      localMastery.value = masteryResult.value;
    }
    if (recToken === recSerial) {
      if (recResult.status === "fulfilled") {
        recommendations.value = recResult.value.items ?? [];
        routeError.value = "";
      } else {
        recommendations.value = [];
        routeError.value = "建议路线暂不可用，稍后重试";
      }
    }
  } catch (reason) {
    if (serial !== loadSerial) return;
    error.value =
      reason instanceof ApiError && reason.message
        ? reason.message
        : "知识地图加载失败，请稍后重试";
  } finally {
    if (serial === loadSerial) loading.value = false;
  }
}

async function reloadRecommendations(): Promise<void> {
  const recToken = ++recSerial;
  recommendations.value = [];
  routeError.value = "";
  try {
    const result = await getRecommendations(props.subjectId || undefined);
    if (recToken !== recSerial) return;
    recommendations.value = result.items ?? [];
  } catch {
    if (recToken !== recSerial) return;
    recommendations.value = [];
    routeError.value = "建议路线暂不可用，稍后重试";
  }
}

async function openNode(id: string): Promise<void> {
  const currentNode = graph.value?.nodes.find((node) => node.id === id);
  if (!currentNode) return;
  returnFocusId.value = activeNodeId.value ?? id;
  activeNodeId.value = id;
  hoveredNodeId.value = null;
  await nextTick();
  drawerCloseRef.value?.focus();
}

async function closeDrawer(): Promise<void> {
  const focusId = returnFocusId.value;
  activeNodeId.value = null;
  await nextTick();
  if (!focusId || !rootRef.value) return;
  const target = rootRef.value.querySelector<HTMLButtonElement>(
    `.knowledge-map__node[data-node-id="${focusId}"]`,
  );
  target?.focus();
}

function practiceActiveNode(): void {
  const node = activeNode.value;
  const current = graph.value;
  if (!node || !current) return;
  activeNodeId.value = null;
  void router.push({
    path: "/generate",
    query: { subject: current.subjectId, kp: node.id },
  });
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape" && activeNodeId.value) {
    void closeDrawer();
  }
}

watch(
  () => props.subjectId,
  () => {
    activeNodeId.value = null;
    hoveredNodeId.value = null;
    void reloadRecommendations();
  },
);

onMounted(() => {
  window.addEventListener("keydown", onKeydown);
  void load();
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
  loadSerial += 1;
  recSerial += 1;
});
</script>

<template>
  <article
    ref="rootRef"
    class="kb-card knowledge-map"
    :class="[`knowledge-map--${variant}`]"
    :aria-busy="stateKind === 'loading'"
  >
    <header class="knowledge-map__head">
      <div class="knowledge-map__heading">
        <h2 v-if="variant === 'compact'" class="knowledge-map__title">知识地图</h2>
        <span v-if="graph" class="knowledge-map__subject">{{ graph.subjectName }}</span>
        <span v-if="graph" class="knowledge-map__count">共 {{ graph.nodes.length }} 个考点</span>
      </div>
      <ul v-if="graph" class="knowledge-map__legend" aria-label="图例">
        <li><i class="knowledge-map__legend-dot is-mastered" aria-hidden="true"></i>已掌握</li>
        <li><i class="knowledge-map__legend-dot is-weak" aria-hidden="true"></i>待加强</li>
        <li><i class="knowledge-map__legend-dot is-unlearned" aria-hidden="true"></i>未学习</li>
      </ul>
      <RouterLink
        v-if="variant === 'compact'"
        class="home-card__more knowledge-map__more"
        to="/mastery#knowledge-map"
      >
        查看完整地图 ›
      </RouterLink>
    </header>

    <div v-if="stateKind === 'loading'" class="knowledge-map__state">
      <p class="loading-line">正在加载知识地图…</p>
    </div>
    <div v-else-if="stateKind === 'error'" class="knowledge-map__state" role="alert">
      <p class="form-notice">{{ error }}</p>
      <button class="secondary-action" type="button" @click="load">重试</button>
    </div>
    <div v-else-if="stateKind === 'mastery-unavailable'" class="knowledge-map__state">
      <p class="helper-copy">掌握度数据暂不可用，无法绘制知识地图。</p>
    </div>
    <div v-else-if="stateKind === 'empty'" class="knowledge-map__state">
      <p class="helper-copy">当前没有可展示的启用课程与考点。</p>
    </div>
    <div v-else-if="stateKind === 'compact-empty'" class="knowledge-map__state">
      <p class="helper-copy">完成一组练习生成学习路线后，这里会标出建议路线。</p>
      <RouterLink class="quiet-link" to="/generate">去智能出题 ›</RouterLink>
    </div>

    <div v-else-if="graph && layout" class="knowledge-map__body">
      <aside
        v-if="route.length > 0 || routeError"
        class="knowledge-map__side"
        aria-label="建议路线"
      >
        <section v-if="route.length > 0" class="knowledge-map__route">
          <p class="knowledge-map__route-label">建议路线</p>
          <ol class="knowledge-map__route-list">
            <li v-for="(step, index) in route" :key="step.kpId">
              <button
                type="button"
                class="knowledge-map__route-step"
                :class="{ 'is-active': activeNodeId === step.kpId }"
                @click="openNode(step.kpId)"
              >
                <span class="knowledge-map__route-order" aria-hidden="true">{{ index + 1 }}</span>
                <span class="knowledge-map__route-tag">{{ step.label }}</span>
                <strong>{{ step.kpName }}</strong>
              </button>
              <span
                v-if="index < route.length - 1"
                class="knowledge-map__route-arrow"
                aria-hidden="true"
              >
                →
              </span>
            </li>
          </ol>
        </section>
        <p v-else class="helper-copy knowledge-map__route-error">
          {{ routeError }}
          <button class="text-button" type="button" @click="reloadRecommendations">
            重试
          </button>
        </p>
      </aside>

      <div class="knowledge-map__canvas-wrap">
        <div
          class="knowledge-map__canvas"
          :style="canvasStyle"
          role="group"
          :aria-label="`${graph.subjectName}知识地图：${graph.nodes.length} 个考点`"
        >
          <svg
            class="knowledge-map__edges"
            :width="layout.width"
            :height="layout.height"
            :viewBox="`0 0 ${layout.width} ${layout.height}`"
            aria-hidden="true"
          >
            <defs>
              <marker
                :id="arrowId"
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth="9"
                markerHeight="9"
                orient="auto"
                markerUnits="userSpaceOnUse"
              >
                <path d="M 0 0 L 10 5 L 0 10 z" class="knowledge-map__arrow" />
              </marker>
              <marker
                :id="arrowActiveId"
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth="10"
                markerHeight="10"
                orient="auto"
                markerUnits="userSpaceOnUse"
              >
                <path d="M 0 0 L 10 5 L 0 10 z" class="knowledge-map__arrow is-route" />
              </marker>
            </defs>
            <path
              v-for="edge in placedEdges"
              :key="edge.id"
              class="knowledge-map__edge"
              :class="{ 'is-route': edge.highlighted }"
              :d="edge.d"
              :marker-end="edge.highlighted ? `url(#${arrowActiveId})` : `url(#${arrowId})`"
            />
          </svg>

          <button
            v-for="item in placedNodes"
            :key="item.node.id"
            type="button"
            class="knowledge-map__node"
            :class="[
              `knowledge-map__node--${item.node.status}`,
              { 'is-route': item.routeOrder > 0 },
            ]"
            :style="{
              left: `${item.x}px`,
              top: `${item.y}px`,
              width: `${layoutOptions.nodeWidth}px`,
              height: `${layoutOptions.nodeHeight}px`,
            }"
            :data-node-id="item.node.id"
            :aria-label="nodeAriaLabel(item.node, item.routeOrder)"
            @click="openNode(item.node.id)"
            @mouseenter="hoveredNodeId = item.node.id"
            @mouseleave="hoveredNodeId = null"
            @focus="hoveredNodeId = item.node.id"
            @blur="hoveredNodeId = null"
          >
            <span
              v-if="item.routeOrder > 0"
              class="knowledge-map__node-badge"
              aria-hidden="true"
            >
              {{ item.routeOrder }}
            </span>
            <span class="knowledge-map__node-name">{{ item.node.name }}</span>
            <span class="knowledge-map__node-meta">{{ nodeMetaText(item.node) }}</span>
          </button>

          <div
            v-if="tooltip"
            class="knowledge-map__tooltip"
            :class="{ 'is-below': tooltip.placement === 'below' }"
            :style="{ left: `${tooltip.left}px`, top: `${tooltip.top}px` }"
            role="tooltip"
          >
            <strong>{{ tooltip.name }}</strong>
            <span>{{ tooltip.detail }}</span>
          </div>
        </div>
      </div>
      <p class="knowledge-map__scroll-hint">左右滑动查看完整地图</p>
    </div>

    <Teleport to="body">
      <div
        v-if="activeNode"
        class="knowledge-map-drawer-backdrop"
        @click.self="closeDrawer"
      >
        <aside
          class="knowledge-map-drawer"
          role="dialog"
          aria-modal="true"
          :aria-label="`考点详情：${activeNode.name}`"
        >
          <header class="knowledge-map-drawer__head">
            <div>
              <p class="knowledge-map-drawer__eyebrow">考点详情</p>
              <h2>{{ activeNode.name }}</h2>
            </div>
            <button
              ref="drawerCloseRef"
              class="knowledge-map-drawer__close"
              type="button"
              aria-label="关闭考点详情"
              @click="closeDrawer"
            >
              ×
            </button>
          </header>
          <div class="knowledge-map-drawer__body">
            <p class="knowledge-map-drawer__meta">
              <span>{{ activeNode.code }}</span>
              <span>{{ activeNode.chapterName }}</span>
              <span>{{ difficultyLabel(activeNode.difficulty) }}</span>
            </p>
            <ul class="knowledge-map-drawer__tags" aria-label="认知层次">
              <li v-for="level in activeNode.bloomLevels" :key="level" class="tag indigo">
                {{ bloomLabel(level) }}
              </li>
            </ul>
            <p class="knowledge-map-drawer__desc">
              {{ activeNode.description || "暂无考点说明。" }}
            </p>

            <section class="knowledge-map-drawer__section" aria-label="掌握情况">
              <div class="knowledge-map-drawer__status">
                <span
                  class="knowledge-map__status-pill"
                  :class="`knowledge-map__status-pill--${activeNode.status}`"
                >
                  {{ STATUS_LABELS[activeNode.status] }}
                </span>
                <strong v-if="activeNode.answeredCount > 0">
                  {{ percent(activeNode.overall) }}
                </strong>
                <span v-else class="knowledge-map-drawer__unanswered">尚未作答</span>
                <small>已作答 {{ activeNode.answeredCount }} 题</small>
              </div>
              <ul v-if="activeNode.levels.length > 0" class="knowledge-map-drawer__levels">
                <li v-for="level in activeNode.levels" :key="level.bloomLevel">
                  <span>{{ bloomLabel(level.bloomLevel) }}</span>
                  <i aria-hidden="true">
                    <b :style="{ width: percent(level.value) }"></b>
                  </i>
                  <em>{{ level.answeredCount > 0 ? percent(level.value) : "—" }}</em>
                </li>
              </ul>
            </section>

            <section v-if="activeRouteStep" class="knowledge-map-drawer__route">
              <p class="knowledge-map-drawer__route-title">
                学习路线建议 · 第 {{ activeRouteStep.order }} 步 · {{ activeRouteStep.label }}
              </p>
              <p>{{ activeRouteStep.reason }}</p>
            </section>

            <section class="knowledge-map-drawer__relations" aria-label="前后置关系">
              <div>
                <h3>前置考点</h3>
                <ul v-if="activePrerequisites.length > 0">
                  <li v-for="item in activePrerequisites" :key="item.id">
                    <button
                      type="button"
                      class="knowledge-map-drawer__link"
                      @click="openNode(item.id)"
                    >
                      {{ item.name }}
                    </button>
                  </li>
                </ul>
                <p v-else class="helper-copy">暂无前置考点</p>
              </div>
              <div>
                <h3>后继考点</h3>
                <ul v-if="activeDependents.length > 0">
                  <li v-for="item in activeDependents" :key="item.id">
                    <button
                      type="button"
                      class="knowledge-map-drawer__link"
                      @click="openNode(item.id)"
                    >
                      {{ item.name }}
                    </button>
                  </li>
                </ul>
                <p v-else class="helper-copy">暂无后继考点</p>
              </div>
            </section>
          </div>
          <footer class="knowledge-map-drawer__foot">
            <button class="primary-action" type="button" @click="practiceActiveNode">
              练这个考点
            </button>
          </footer>
        </aside>
      </div>
    </Teleport>
  </article>
</template>
