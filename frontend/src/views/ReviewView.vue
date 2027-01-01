<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute } from "vue-router";

import { listTree } from "@/api/knowledge";
import type { KnowledgePoint, KnowledgeTree } from "@/api/knowledge";
import type { ReviewAction, ReviewPatch, ReviewQueueKind } from "@/api/review";
import ConfirmDialog from "@/components/ConfirmDialog.vue";
import KnowledgeEditDialog from "@/components/review/KnowledgeEditDialog.vue";
import ReviewDetailDrawer from "@/components/review/ReviewDetailDrawer.vue";
import ReviewEditDialog from "@/components/review/ReviewEditDialog.vue";
import ReviewQueueTable from "@/components/review/ReviewQueueTable.vue";
import { adjacentIndex, shortcutAllowed } from "@/components/review/reviewKeyboard";
import { useReviewStore } from "@/stores/review";

const UUID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const store = useReviewStore();
const route = useRoute();
const tree = ref<KnowledgeTree>({ subjects: [], relations: [] });
const treeError = ref("");
const editing = ref(false);
const editingKnowledge = ref<{ id: string; note: string } | null>(null);
const feedbackEdit = ref<{ id: string; note: string } | null>(null);
const editError = ref("");
const moreFiltersOpen = ref(false);
interface PendingConfirm {
  title: string;
  message: string;
  confirmText: string;
  danger?: boolean;
  run: () => void | Promise<void>;
}
const pendingConfirm = ref<PendingConfirm | null>(null);
const confirmBusy = ref(false);

function askConfirm(config: PendingConfirm): void {
  pendingConfirm.value = config;
}

async function runConfirm(): Promise<void> {
  const target = pendingConfirm.value;
  if (!target || confirmBusy.value) return;
  confirmBusy.value = true;
  try {
    await target.run();
  } finally {
    confirmBusy.value = false;
    pendingConfirm.value = null;
  }
}

function cancelConfirm(): void {
  if (!confirmBusy.value) {
    pendingConfirm.value = null;
  }
}
const pointKeyword = ref("");
const selectedSubjectId = computed({
  get: () => store.filters.subject_id ?? "",
  set: (value: string) => {
    store.filters.subject_id = value;
    store.filters.knowledge_point_id = "";
    pointKeyword.value = "";
  },
});
const points = computed(() =>
  tree.value.subjects
    .find((subject) => subject.id === selectedSubjectId.value)
    ?.chapters?.flatMap((chapter) => chapter.knowledge_points ?? []) ?? [],
);
/** 考点按章节分组，并支持输入关键词即时过滤，避免 60 个考点的长下拉难以定位。 */
const pointGroups = computed(() => {
  const subject = tree.value.subjects.find(
    (item) => item.id === selectedSubjectId.value,
  );
  const keyword = pointKeyword.value.trim().toLowerCase();
  return (subject?.chapters ?? [])
    .map((chapter) => ({
      id: chapter.id,
      name: chapter.name,
      points: (chapter.knowledge_points ?? []).filter(
        (point) =>
          !keyword ||
          point.name.toLowerCase().includes(keyword) ||
          point.code.toLowerCase().includes(keyword),
      ),
    }))
    .filter((group) => group.points.length > 0);
});
const questionPoints = computed<KnowledgePoint[]>(() => {
  const subject = tree.value.subjects.find(
    (item) => item.id === store.current?.subject.id,
  );
  return subject?.chapters?.flatMap((chapter) => chapter.knowledge_points ?? []) ?? [];
});
const questionTypeLabels: Record<string, string> = {
  single_choice: "单选题",
  multiple_choice: "多选题",
  judge: "判断题",
  fill_blank: "填空题",
  code_fill: "代码填空题",
  short_answer: "简答题",
  coding: "代码编写题",
};
const activeFilterTags = computed(() => {
  const tags: Array<{ key: string; label: string }> = [];
  if (store.filters.subject_id) {
    const subject = tree.value.subjects.find(
      (item) => item.id === store.filters.subject_id,
    );
    if (subject) {
      tags.push({ key: "subject", label: subject.name });
    }
  }
  if (store.filters.knowledge_point_id) {
    const point = points.value.find(
      (item) => item.id === store.filters.knowledge_point_id,
    );
    if (point) {
      tags.push({ key: "point", label: point.name });
    }
  }
  if (store.filters.question_type) {
    tags.push({
      key: "type",
      label:
        questionTypeLabels[store.filters.question_type] ??
        store.filters.question_type,
    });
  }
  if (store.filters.model) {
    tags.push({ key: "model", label: `模型 ${store.filters.model}` });
  }
  if (store.filters.task_id) {
    tags.push({ key: "task", label: `批次 ${store.filters.task_id}` });
  }
  return tags;
});

function removeActiveFilter(key: string): void {
  if (key === "subject") {
    store.filters.subject_id = "";
    store.filters.knowledge_point_id = "";
  } else if (key === "point") {
    store.filters.knowledge_point_id = "";
  } else if (key === "type") {
    store.filters.question_type = "";
  } else if (key === "model") {
    store.filters.model = "";
  } else if (key === "task") {
    store.filters.task_id = "";
  }
  void store.load(1);
}

async function changeQueue(queue: ReviewQueueKind): Promise<void> {
  if (queue !== store.queue) {
    await store.switchQueue(queue);
  }
}

async function loadTree(): Promise<void> {
  treeError.value = "";
  try {
    tree.value = await listTree(true);
  } catch {
    tree.value = { subjects: [], relations: [] };
    treeError.value = "课程考点加载失败，请稍后重试";
  }
}

function closeDetail(): void {
  store.current = null;
  editing.value = false;
  feedbackEdit.value = null;
  editingKnowledge.value = null;
}

function startEdit(): void {
  feedbackEdit.value = null;
  editError.value = "";
  editing.value = true;
}

function adoptEdit(feedbackId: string, note: string): void {
  feedbackEdit.value = { id: feedbackId, note };
  editError.value = "";
  editing.value = true;
}

function adoptKnowledge(feedbackId: string, note: string): void {
  editError.value = "";
  editingKnowledge.value = { id: feedbackId, note };
}

async function submitRejectFeedback(
  feedbackId: string,
  note: string,
): Promise<void> {
  editError.value = "";
  await store.resolveFeedback(feedbackId, {
    action: "reject",
    ...(note ? { note } : {}),
  });
}

function rejectFeedback(feedbackId: string, note: string): Promise<void> {
  askConfirm({
    title: "确定不采纳这条反馈吗？",
    message: "不采纳后该反馈标记为未采纳，题目保持当前状态。",
    confirmText: "不采纳",
    danger: true,
    run: () => submitRejectFeedback(feedbackId, note),
  });
  return Promise.resolve();
}

function retryFeedbacks(): void {
  if (store.current) {
    void store.loadFeedbacks(store.current.id);
  }
}

async function resolveCurrent(action: ReviewAction): Promise<void> {
  editError.value = "";
  await store.resolve(action);
}

async function runAction(action: ReviewAction): Promise<void> {
  if (!store.current) {
    return;
  }
  if (action === "reject" || action === "discard") {
    askConfirm({
      title:
        action === "reject" ? "确定驳回这道题吗？" : "确定废弃这道题吗？",
      message:
        action === "reject"
          ? "驳回后不能恢复为公共题。"
          : "废弃后该题不再进入审核队列，且不可恢复。",
      confirmText: action === "reject" ? "驳回" : "废弃",
      danger: true,
      run: () => resolveCurrent(action),
    });
    return;
  }
  await resolveCurrent(action);
}

async function suspendCurrent(): Promise<void> {
  if (!store.current) {
    return;
  }
  askConfirm({
    title: "确定停用这道题并送入复核池吗？",
    message: "停用后进入复核池，学生端不再可见，需复核后重新公共化。",
    confirmText: "停用并送入复核池",
    danger: true,
    run: () => store.suspend("管理员主动停用"),
  });
}

async function submitEdit(patch: ReviewPatch): Promise<void> {
  editError.value = "";
  const pendingFeedback = feedbackEdit.value;
  const current = store.current;
  if (pendingFeedback && current) {
    await store.resolveFeedback(pendingFeedback.id, {
      action: "adopt_edit",
      version: current.version,
      patch,
      ...(pendingFeedback.note ? { note: pendingFeedback.note } : {}),
    });
    if (!store.error) {
      editing.value = false;
      feedbackEdit.value = null;
    } else {
      editError.value = store.error;
    }
    return;
  }
  await store.resolve(
    store.queue === "pending" ? "edit_publish" : "edit_restore",
    patch,
  );
  if (!store.error) {
    editing.value = false;
  } else {
    editError.value = store.error;
  }
}

async function submitKnowledge(patch: {
  primary_knowledge_point_id: string;
  knowledge_point_ids: string[];
}): Promise<void> {
  const pendingFeedback = editingKnowledge.value;
  const current = store.current;
  if (!pendingFeedback || !current) return;
  editError.value = "";
  await store.resolveFeedback(pendingFeedback.id, {
    action: "adopt_knowledge",
    version: current.version,
    knowledge_patch: patch,
    ...(pendingFeedback.note ? { note: pendingFeedback.note } : {}),
  });
  if (!store.error) {
    editingKnowledge.value = null;
  } else {
    editError.value = store.error;
  }
}

async function runBatch(action: "publish" | "reject"): Promise<void> {
  await store.batch(action, action === "reject" ? "批量驳回" : "批量公共化");
}

async function batch(action: "publish" | "reject"): Promise<void> {
  if (action === "reject") {
    askConfirm({
      title: `确定驳回选中的 ${store.selected.length} 道题吗？`,
      message: "驳回后不能恢复为公共题，请确认已逐题查看。",
      confirmText: "批量驳回",
      danger: true,
      run: () => runBatch("reject"),
    });
    return;
  }
  await runBatch("publish");
}

function onKeydown(event: KeyboardEvent): void {
  if (
    event.ctrlKey || event.metaKey || event.altKey ||
    editing.value || editingKnowledge.value !== null ||
    !shortcutAllowed(event.target)
  ) {
    return;
  }
  const key = event.key.toLowerCase();
  const currentIndex = store.current
    ? store.items.findIndex((item) => item.id === store.current?.id)
    : -1;
  if (key === "j" || key === "k") {
    const index = adjacentIndex(currentIndex, key === "j" ? 1 : -1, store.items.length);
    if (index !== null) {
      store.select(store.items[index]!);
    }
  } else if (
    key === "e" &&
    store.current &&
    ["auto_passed", "suspended"].includes(store.current.status)
  ) {
    startEdit();
  } else if (
    key === "a" &&
    store.current &&
    ["auto_passed", "suspended"].includes(store.current.status)
  ) {
    void runAction(store.queue === "pending" ? "publish" : "restore");
  } else if (
    key === "x" &&
    store.current &&
    ["auto_passed", "suspended"].includes(store.current.status)
  ) {
    void runAction(store.queue === "pending" ? "reject" : "discard");
  }
}

onMounted(() => {
  void loadTree();
  const questionId = route.query.question_id;
  if (typeof questionId === "string" && UUID_PATTERN.test(questionId)) {
    void store.openQuestion(questionId);
  } else if (route.query.queue === "revision") {
    void store.switchQueue("revision");
  } else {
    void store.initialize();
  }
  window.addEventListener("keydown", onKeydown);
});
onBeforeUnmount(() => window.removeEventListener("keydown", onKeydown));
</script>

<template>
  <section class="review-workspace" aria-labelledby="review-title">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">题目治理</p>
        <h1 id="review-title">题目审核</h1>
      </div>
      <span
        class="review-shortcuts"
        title="J/K 翻题 · A 通过/恢复 · X 驳回/废弃 · E 编辑"
      >快捷键 ?</span>
    </div>
    <div class="review-tabs" role="tablist" aria-label="审核工作区">
      <button type="button" role="tab" :aria-selected="store.queue === 'pending'" :class="{ active: store.queue === 'pending' }" @click="changeQueue('pending')">待公共化 <span>{{ store.counts.pending }}</span></button>
      <button type="button" role="tab" :aria-selected="store.queue === 'revision'" :class="{ active: store.queue === 'revision' }" @click="changeQueue('revision')">复核池 <span>{{ store.counts.revision }}</span></button>
    </div>
    <div v-if="store.pinnedQuestionId" class="review-pinned" role="status">
      <span>正在查看指定题目：来自题库统计的反馈热点</span>
      <button class="secondary-action" type="button" @click="store.clearPinned()">返回队列</button>
    </div>
    <p v-if="store.error" class="form-notice" role="alert">{{ store.error }}</p>
    <p v-if="store.notice" class="review-notice" role="status">{{ store.notice }}</p>
    <section class="kb-card review-filters-card">
      <form class="review-filters" @submit.prevent="store.load(1)">
        <label class="knowledge-field">
          <span>课程</span>
          <select v-model="selectedSubjectId" aria-label="课程筛选">
            <option value="">全部课程</option>
            <option v-for="subject in tree.subjects" :key="subject.id" :value="subject.id">{{ subject.name }}</option>
          </select>
        </label>
        <div class="knowledge-field review-point-filter">
          <span>考点</span>
          <div class="review-point-picker">
            <input
              v-model.trim="pointKeyword"
              type="search"
              aria-label="搜索考点"
              placeholder="搜索考点"
              autocomplete="off"
              :disabled="!selectedSubjectId"
            />
            <select
              v-model="store.filters.knowledge_point_id"
              aria-label="考点筛选"
              :disabled="!selectedSubjectId || points.length === 0"
            >
              <option value="">全部考点</option>
              <optgroup v-for="group in pointGroups" :key="group.id" :label="group.name">
                <option v-for="point in group.points" :key="point.id" :value="point.id">{{ point.name }}</option>
              </optgroup>
            </select>
          </div>
        </div>
        <label class="knowledge-field">
          <span>题型</span>
          <select v-model="store.filters.question_type" aria-label="题型筛选">
            <option value="">全部题型</option>
            <option value="single_choice">单选题</option>
            <option value="multiple_choice">多选题</option>
            <option value="judge">判断题</option>
            <option value="fill_blank">填空题</option>
            <option value="code_fill">代码填空题</option>
            <option value="short_answer">简答题</option>
            <option value="coding">代码编写题</option>
          </select>
        </label>
        <template v-if="moreFiltersOpen">
          <label class="knowledge-field"><span>模型</span><input v-model.trim="store.filters.model" placeholder="deepseek-flash" /></label>
          <label class="knowledge-field"><span>生成批次</span><input v-model.trim="store.filters.task_id" placeholder="任务 ID" /></label>
          <label class="knowledge-field"><span>排序</span><select v-model="store.filters.sort"><option value="quality_desc">质量分降序</option><option value="newest">最新优先</option><option value="oldest">最早优先</option></select></label>
        </template>
        <div class="review-filter-actions">
          <button class="primary-action" type="submit">筛选题目</button>
          <button class="secondary-action" type="button" :aria-expanded="moreFiltersOpen" @click="moreFiltersOpen = !moreFiltersOpen">{{ moreFiltersOpen ? "收起高级筛选" : "更多筛选" }}</button>
          <button class="secondary-action" type="button" @click="store.filters = { ...store.filters, subject_id: '', knowledge_point_id: '', question_type: '', model: '', task_id: '', page: 1 }; pointKeyword = ''; store.load(1)">重置条件</button>
        </div>
      </form>
      <div
        v-if="activeFilterTags.length > 0"
        class="review-active-filters"
        aria-label="当前生效筛选"
      >
        <span>已生效</span>
        <button
          v-for="tag in activeFilterTags"
          :key="tag.key"
          type="button"
          :aria-label="`移除筛选：${tag.label}`"
          @click="removeActiveFilter(tag.key)"
        >
          {{ tag.label }}
          <i aria-hidden="true">×</i>
        </button>
      </div>
    </section>
    <section class="review-layout" :class="{ 'review-layout--detail': store.current }">
      <div class="kb-card review-queue-card">
        <div class="workspace-section-heading">
          <div><p class="section-label">{{ store.pinnedQuestionId ? "指定题目" : store.queue === "pending" ? "首次公共化" : "停用复核" }}</p><h2>{{ store.pinnedQuestionId ? "指定题目" : store.queue === "pending" ? "待公共化题目" : "复核池" }}</h2></div>
          <span class="kb-count">共 {{ store.total }} 题</span>
        </div>
        <div v-if="store.queue === 'pending' && !store.pinnedQuestionId && store.selected.length > 0" class="review-batch-bar">
          <button class="secondary-action" type="button" @click="store.selectPage()">全选当前页</button>
          <button class="quiet-button" type="button" :disabled="store.selected.length === 0" @click="store.clearSelection()">清空选择</button>
          <span>已选 {{ store.selected.length }} 题</span>
          <button class="primary-action" type="button" :disabled="store.selected.length === 0 || store.mutating" @click="batch('publish')">批量公共化</button>
          <button class="secondary-action" type="button" :disabled="store.selected.length === 0 || store.mutating" @click="batch('reject')">批量驳回</button>
        </div>
        <div v-if="store.receipt" class="review-receipt" role="status">
          成功 {{ store.receipt.resolved.length }} · 冲突 {{ store.receipt.conflicts.length }} · 不可用 {{ store.receipt.unavailable.length }}
          <button v-if="store.receipt.conflicts.length" class="quiet-button" type="button" @click="store.refreshAfterConflict()">刷新冲突项</button>
        </div>
        <ReviewQueueTable :items="store.items" :queue="store.queue" :selected="store.selected" :loading="store.loading" :total="store.total" :page="store.filters.page" :size="store.filters.size" @select="store.select" @toggle="store.toggle" @page-change="store.load" />
      </div>
      <ReviewDetailDrawer
        v-if="store.current"
        :question="store.current"
        :queue="store.queue"
        :mutating="store.mutating"
        :error="store.error"
        :notice="store.notice"
        :feedbacks="store.feedbacks"
        :feedback-loading="store.feedbacksLoading"
        :feedback-error="store.feedbacksError"
        @close="closeDetail"
        @edit="startEdit"
        @suspend="suspendCurrent"
        @action="runAction"
        @retry-feedbacks="retryFeedbacks"
        @adopt-edit="adoptEdit"
        @adopt-knowledge="adoptKnowledge"
        @reject-feedback="rejectFeedback"
      />
    </section>
    <ReviewEditDialog
      v-if="store.current"
      :open="editing"
      :question="store.current"
      :mutating="store.mutating"
      :server-error="editError"
      :heading="feedbackEdit ? '按反馈修改题目' : '修改题目内容'"
      :submit-label="feedbackEdit ? '保存修改并采纳' : '保存并提交审核'"
      @close="editing = false; feedbackEdit = null"
      @submit="submitEdit"
    />
    <KnowledgeEditDialog
      v-if="store.current"
      :open="editingKnowledge !== null"
      :question="store.current"
      :points="questionPoints"
      :mutating="store.mutating"
      :server-error="editError"
      :points-error="treeError"
      @close="editingKnowledge = null"
      @retry-points="loadTree"
      @submit="submitKnowledge"
    />
    <ConfirmDialog
      :open="pendingConfirm !== null"
      :title="pendingConfirm?.title ?? ''"
      :confirm-text="pendingConfirm?.confirmText ?? '确定'"
      cancel-text="取消"
      :danger="pendingConfirm?.danger ?? false"
      :busy="confirmBusy"
      @confirm="runConfirm"
      @cancel="cancelConfirm"
    >
      <p>{{ pendingConfirm?.message }}</p>
    </ConfirmDialog>
  </section>
</template>
