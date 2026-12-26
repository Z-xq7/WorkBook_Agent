<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";

import type {
  Chapter,
  KnowledgePoint,
  Subject,
} from "@/api/knowledge";
import AuditActivity from "@/components/knowledge/AuditActivity.vue";
import ImportKnowledgeDialog from "@/components/knowledge/ImportKnowledgeDialog.vue";
import KnowledgeEditor from "@/components/knowledge/KnowledgeEditor.vue";
import type {
  EditorPayload,
  EditorValue,
} from "@/components/knowledge/KnowledgeEditor.vue";
import KnowledgeTree from "@/components/knowledge/KnowledgeTree.vue";
import RelationEditor from "@/components/knowledge/RelationEditor.vue";
import { useKnowledgeStore } from "@/stores/knowledge";

const knowledge = useKnowledgeStore();
const editor = ref<EditorValue | null>(null);
const importOpen = ref(false);

const allPoints = computed<KnowledgePoint[]>(() =>
  (knowledge.currentSubject?.chapters ?? []).flatMap(
    (chapter) => chapter.knowledge_points ?? [],
  ),
);
const selectedChapterId = ref<string | null>(null);
const selectedChapter = computed<Chapter | null>(() =>
  (knowledge.currentSubject?.chapters ?? []).find(
    (chapter) => chapter.id === selectedChapterId.value,
  ) ?? null,
);
const selectedPoints = computed<KnowledgePoint[]>(() =>
  selectedChapter.value?.knowledge_points ?? [],
);

watch(
  () => [
    knowledge.currentSubject?.id,
    (knowledge.currentSubject?.chapters ?? []).map((chapter) => chapter.id).join(","),
  ],
  () => {
    const chapters = knowledge.currentSubject?.chapters ?? [];
    if (selectedChapterId.value && chapters.some((chapter) => chapter.id === selectedChapterId.value)) {
      return;
    }
    selectedChapterId.value = chapters[0]?.id ?? null;
  },
  { immediate: true },
);

onMounted(() => knowledge.load());

function editSubject(): void {
  if (knowledge.currentSubject) {
    editor.value = { kind: "subject", record: knowledge.currentSubject };
  }
}

function editChapter(chapter: Chapter): void {
  editor.value = { kind: "chapter", record: chapter };
}

function addChapter(): void {
  if (knowledge.currentSubjectId) {
    editor.value = {
      kind: "chapter",
      record: null,
      parentId: knowledge.currentSubjectId,
    };
  }
}

function selectChapter(id: string): void {
  selectedChapterId.value = id;
}

function editPoint(id: string): void {
  knowledge.selectPoint(id);
  if (knowledge.selectedPoint) {
    editor.value = { kind: "point", record: knowledge.selectedPoint };
  }
}

function addPoint(chapterId: string): void {
  editor.value = { kind: "point", record: null, parentId: chapterId };
}

async function saveEditor(payload: EditorPayload): Promise<void> {
  const current = editor.value;
  if (!current) {
    return;
  }
  if (current.kind === "subject") {
    const existing = current.record as Subject | null;
    const result = existing
      ? await knowledge.updateSubject(existing.id, payload)
      : await knowledge.createSubject(payload);
    if (result) {
      editor.value = null;
    }
  } else if (current.kind === "chapter") {
    const existing = current.record as Chapter | null;
    const result = existing
      ? await knowledge.updateChapter(existing.id, payload)
      : await knowledge.createChapter({
          subject_id: current.parentId ?? "",
          ...payload,
        });
    if (result) {
      editor.value = null;
    }
  } else {
    const existing = current.record as KnowledgePoint | null;
    const pointPayload = {
      ...payload,
      reference_difficulty: payload.reference_difficulty ?? "basic",
      bloom_levels: payload.bloom_levels ?? ["remember"],
    };
    const result = existing
      ? await knowledge.updateKnowledgePoint(existing.id, pointPayload)
      : await knowledge.createKnowledgePoint({
          subject_id: knowledge.currentSubjectId ?? "",
          chapter_id: current.parentId ?? "",
          ...pointPayload,
        });
    if (result) {
      knowledge.selectPoint(result.id);
      editor.value = null;
    }
  }
}

async function toggleEditorRecord(): Promise<void> {
  const record = editor.value?.record;
  if (!record) {
    return;
  }
  const active = !record.is_active;
  if (editor.value?.kind === "subject") {
    await knowledge.updateSubject(record.id, { is_active: active });
  } else if (editor.value?.kind === "chapter") {
    await knowledge.updateChapter(record.id, { is_active: active });
  } else if (editor.value?.kind === "point") {
    await knowledge.updateKnowledgePoint(record.id, { is_active: active });
  }
  editor.value = null;
}

async function addRelation(payload: {
  prerequisite_id: string;
  knowledge_point_id: string;
  strength: string;
}): Promise<void> {
  if (knowledge.currentSubjectId) {
    await knowledge.createRelation({
      subject_id: knowledge.currentSubjectId,
      ...payload,
    });
  }
}

async function imported(result: { subject_id: string }): Promise<void> {
  importOpen.value = false;
  knowledge.currentSubjectId = result.subject_id;
  knowledge.selectedPointId = null;
  selectedChapterId.value = null;
  await knowledge.load();
}
</script>

<template>
  <section class="knowledge-workspace" aria-labelledby="knowledge-title">
    <div class="workspace-title-row">
      <div>
        <p class="section-label">知识体系</p>
        <h1 id="knowledge-title">管理课程知识图谱</h1>
        <p class="workspace-lead">
          维护课程、章节、考点和先学后练关系。所有结构修改都会留下审计记录。
        </p>
      </div>
      <div class="title-actions">
        <button class="secondary-action" type="button" @click="importOpen = true">导入课程</button>
        <button
          class="primary-action"
          type="button"
          @click="editor = { kind: 'subject', record: null }"
        >
          新建课程
        </button>
      </div>
    </div>

    <div class="course-toolbar">
      <label class="knowledge-field">
        <span>当前课程</span>
        <select
          :value="knowledge.currentSubjectId ?? ''"
          :disabled="knowledge.tree.subjects.length === 0"
          @change="knowledge.selectSubject(($event.target as HTMLSelectElement).value)"
        >
          <option v-if="knowledge.tree.subjects.length === 0" value="">暂无课程</option>
          <option v-for="subject in knowledge.tree.subjects" :key="subject.id" :value="subject.id">
            {{ subject.name }}（{{ subject.code }}）
          </option>
        </select>
      </label>
      <label class="toolbar-check">
        <input
          v-model="knowledge.includeInactive"
          type="checkbox"
          @change="knowledge.load()"
        />
        <span>显示停用结构</span>
      </label>
      <button
        v-if="knowledge.currentSubject"
        class="quiet-button"
        type="button"
        @click="editSubject"
      >
        编辑当前课程
      </button>
      <button
        v-if="knowledge.currentSubject"
        class="secondary-action"
        type="button"
        @click="addChapter"
      >
        新建章节
      </button>
    </div>

    <p v-if="knowledge.error" class="form-notice" role="alert">{{ knowledge.error }}</p>
    <p v-if="knowledge.loading" class="loading-line" aria-live="polite">正在加载知识体系…</p>

    <div class="knowledge-grid">
      <KnowledgeTree
        :subject="knowledge.currentSubject"
        :selected-point-id="knowledge.selectedPointId"
        :selected-chapter-id="selectedChapterId"
        @select-chapter="selectChapter"
        @edit-chapter="editChapter"
      />

      <div class="knowledge-work-column">
        <section class="kb-card knowledge-points-panel" aria-labelledby="knowledge-points-title">
          <header class="workspace-section-heading">
            <div>
              <p class="section-label">考点管理</p>
              <h2 id="knowledge-points-title">{{ selectedChapter ? selectedChapter.name : "考点列表" }}</h2>
              <p v-if="selectedChapter" class="helper-copy">
                共 {{ selectedPoints.length }} 个考点<template v-if="!selectedChapter.is_active"> · 章节已停用</template>
              </p>
            </div>
            <button
              v-if="selectedChapter"
              class="primary-action"
              type="button"
              @click="addPoint(selectedChapter.id)"
            >
              添加考点
            </button>
          </header>
          <p v-if="!selectedChapter" class="helper-copy">请先选择或新建章节。</p>
          <p v-else-if="selectedPoints.length === 0" class="helper-copy">该章节暂无考点。</p>
          <div v-else class="knowledge-point-table-wrap">
            <table class="knowledge-point-table">
              <thead>
                <tr>
                  <th scope="col">考点名称</th>
                  <th scope="col">编码</th>
                  <th scope="col">状态</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="point in selectedPoints"
                  :key="point.id"
                  :class="{ 'knowledge-point-row--selected': point.id === knowledge.selectedPointId }"
                >
                  <td data-label="考点名称">
                    <button
                      class="point-button point-button--table"
                      :class="{ 'point-button--selected': point.id === knowledge.selectedPointId }"
                      type="button"
                      :aria-pressed="point.id === knowledge.selectedPointId"
                      @click="editPoint(point.id)"
                    >
                      {{ point.name }}
                    </button>
                  </td>
                  <td data-label="编码"><span class="point-code">{{ point.code }}</span></td>
                  <td data-label="状态">
                    <span class="tag" :class="point.is_active ? 'green' : ''">
                      {{ point.is_active ? "启用" : "停用" }}
                    </span>
                  </td>
                  <td data-label="操作">
                    <button class="quiet-button" type="button" @click="editPoint(point.id)">编辑</button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
        <KnowledgeEditor
          v-if="editor"
          :value="editor"
          :submitting="knowledge.mutating"
          @save="saveEditor"
          @toggle="toggleEditorRecord"
          @cancel="editor = null"
        />
        <section v-else class="selection-placeholder">
          <p class="section-label">编辑区</p>
          <h2>{{ knowledge.selectedPoint ? knowledge.selectedPoint.name : "选择一个考点" }}</h2>
          <p class="helper-copy">
            从左侧选择考点可编辑认知层次和前置关系，也可以选择章节或课程进行维护。
          </p>
        </section>

        <RelationEditor
          v-if="knowledge.selectedPoint && knowledge.currentSubject"
          :point="knowledge.selectedPoint"
          :points="allPoints"
          :relations="knowledge.tree.relations"
          :submitting="knowledge.mutating"
          @create="addRelation"
          @update="(id, strength) => knowledge.updateRelation(id, strength)"
          @remove="(id) => knowledge.deleteRelation(id)"
        />
      </div>
    </div>

    <AuditActivity :items="knowledge.audit" />

    <ImportKnowledgeDialog
      :open="importOpen"
      :preview-api="knowledge.previewImport"
      :commit-api="knowledge.commitImport"
      @close="importOpen = false"
      @imported="imported"
    />
  </section>
</template>
