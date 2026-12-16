<script setup lang="ts">
import type { Chapter, KnowledgePoint, Subject } from "@/api/knowledge";

defineProps<{
  subject: Subject | null;
  selectedPointId: string | null;
}>();

const emit = defineEmits<{
  selectPoint: [id: string];
  editChapter: [chapter: Chapter];
  addPoint: [chapterId: string];
}>();

function statusLabel(point: KnowledgePoint): string {
  return point.is_active ? "启用" : "停用";
}
</script>

<template>
  <section class="knowledge-tree-panel" aria-labelledby="knowledge-tree-title">
    <div class="workspace-section-heading">
      <div>
        <p class="section-label">课程结构</p>
        <h2 id="knowledge-tree-title">{{ subject?.name ?? "尚未选择课程" }}</h2>
      </div>
    </div>

    <p v-if="!subject" class="empty-copy">新建或导入课程后，章节和考点会显示在这里。</p>
    <div v-else class="knowledge-tree">
      <article
        v-for="chapter in subject.chapters ?? []"
        :key="chapter.id"
        class="tree-chapter"
      >
        <div class="tree-chapter__head">
          <div>
            <span class="tree-code">{{ chapter.code }}</span>
            <h3>{{ chapter.name }}</h3>
          </div>
          <div class="inline-actions">
            <button
              class="quiet-button"
              type="button"
              @click="emit('editChapter', chapter)"
            >
              编辑章节
            </button>
            <button
              class="quiet-button"
              type="button"
              @click="emit('addPoint', chapter.id)"
            >
              添加考点
            </button>
          </div>
        </div>
        <p v-if="!chapter.is_active" class="status-note">章节已停用</p>
        <ul class="point-list">
          <li v-for="point in chapter.knowledge_points ?? []" :key="point.id">
            <button
              class="point-button"
              :class="{ 'point-button--selected': point.id === selectedPointId }"
              type="button"
              :aria-pressed="point.id === selectedPointId"
              @click="emit('selectPoint', point.id)"
            >
              <span>
                <strong>{{ point.name }}</strong>
                <small>{{ point.code }}</small>
              </span>
              <span class="point-state">{{ statusLabel(point) }}</span>
            </button>
          </li>
        </ul>
      </article>
    </div>
  </section>
</template>
