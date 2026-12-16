<script setup lang="ts">
import type { AuditItem } from "@/api/knowledge";

defineProps<{ items: AuditItem[] }>();

const actionLabels: Record<string, string> = {
  create: "新建",
  update: "修改",
  delete: "删除",
  knowledge_import: "导入课程",
};

const targetLabels: Record<string, string> = {
  subject: "课程",
  chapter: "章节",
  knowledge_point: "考点",
  relation: "前置关系",
};
</script>

<template>
  <section class="audit-panel" aria-labelledby="audit-title">
    <p class="section-label">最近变更</p>
    <h2 id="audit-title">结构操作记录</h2>
    <ol v-if="items.length" class="audit-list">
      <li v-for="item in items.slice(0, 8)" :key="item.id">
        <span>{{ actionLabels[item.action] ?? item.action }}</span>
        <strong>{{ targetLabels[item.target_type] ?? "知识体系" }}</strong>
        <time :datetime="item.created_at">
          {{ new Date(item.created_at).toLocaleString("zh-CN") }}
        </time>
      </li>
    </ol>
    <p v-else class="empty-copy">当前课程还没有变更记录。</p>
  </section>
</template>
