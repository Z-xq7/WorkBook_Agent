<script setup lang="ts">
import { computed } from "vue";
import type { Chapter, Subject } from "@/api/knowledge";

const props = defineProps<{
  subject: Subject | null;
  selectedPointId: string | null;
  selectedChapterId?: string | null;
}>();

const emit = defineEmits<{
  selectChapter: [id: string];
  editChapter: [chapter: Chapter];
}>();

const pointCount = computed(() =>
  (props.subject?.chapters ?? []).reduce(
    (total, chapter) => total + (chapter.knowledge_points?.length ?? 0),
    0,
  ),
);
</script>

<template>
  <section class="knowledge-tree-panel" aria-labelledby="knowledge-tree-title">
    <div class="workspace-section-heading">
      <div>
        <p class="section-label">课程与章节</p>
        <h2 id="knowledge-tree-title">{{ subject?.name ?? "尚未选择课程" }}</h2>
        <p v-if="subject" class="helper-copy">
          {{ subject.chapters?.length ?? 0 }} 个章节 · {{ pointCount }} 个考点
        </p>
      </div>
    </div>

    <p v-if="!subject" class="empty-copy">新建或导入课程后，章节和考点会显示在这里。</p>
    <div v-else class="knowledge-tree">
      <p v-if="(subject.chapters ?? []).length === 0" class="empty-copy">
        还没有章节，点击上方“新建章节”开始维护。
      </p>
      <article
        v-for="(chapter, index) in subject.chapters ?? []"
        :key="chapter.id"
        class="tree-chapter"
        :class="{
          'tree-chapter--selected': chapter.id === selectedChapterId,
          'tree-chapter--inactive': !chapter.is_active,
        }"
      >
        <button
          class="tree-chapter__select"
          type="button"
          :aria-pressed="chapter.id === selectedChapterId"
          @click="emit('selectChapter', chapter.id)"
        >
          <span class="tree-chapter__icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 5.2A2.2 2.2 0 0 1 7.2 3H19v18H7.2A2.2 2.2 0 0 1 5 18.8z" /><path d="M5 18.8A2.2 2.2 0 0 1 7.2 16.6H19" /><path d="M9 7.2h6" /></svg>
          </span>
          <span class="tree-chapter__copy">
            <span class="tree-code">第 {{ index + 1 }} 章 · {{ chapter.code }}</span>
            <h3>{{ chapter.name }}</h3>
            <small>{{ chapter.knowledge_points?.length ?? 0 }} 个考点</small>
          </span>
          <span v-if="!chapter.is_active" class="tag">已停用</span>
        </button>
        <div class="tree-chapter__actions">
          <button
            class="quiet-button"
            type="button"
            @click="emit('editChapter', chapter)"
          >
            编辑章节
          </button>
        </div>
      </article>
    </div>
  </section>
</template>
