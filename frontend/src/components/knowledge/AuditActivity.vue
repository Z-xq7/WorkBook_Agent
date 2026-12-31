<script setup lang="ts">
import type { AuditItem } from "@/api/knowledge";

defineProps<{ items: AuditItem[] }>();

const actionLabels: Record<string, string> = {
  create: "新建",
  update: "修改",
  delete: "删除",
  knowledge_import: "导入课程",
  publish: "公共化题目",
  edit_publish: "修改并公共化题目",
  reject: "驳回题目",
  suspend: "停用题目",
  restore: "恢复题目",
  edit_restore: "修改并恢复题目",
  discard: "废弃题目",
  feedback_edit: "按反馈修改题目",
  feedback_suspend: "因反馈停用题目",
  knowledge_edit: "调整题目考点",
  "feedback.reject": "不采纳题目反馈",
  "feedback.adopt_knowledge": "采纳反馈并调整考点",
  "workbook_supplement_created": "创建补题任务",
  "auto_replace": "自动替换预置卷题目",
  copy: "复制预置卷",
  offline: "下架预置卷",
  validate: "校验预置卷",
  document_upload: "上传知识库文档",
  document_updated: "更新知识库文档",
  document_reprocess_requested: "重新解析知识库文档",
  document_processed: "完成知识库文档解析",
};

const targetLabels: Record<string, string> = {
  subject: "课程",
  chapter: "章节",
  knowledge_point: "考点",
  relation: "前置关系",
  question: "题目",
  feedback: "题目反馈",
  preset_paper: "预置卷",
  document: "知识库文档",
  generation_task: "生成任务",
};

/** 审计日志含多模块事件代码，这里统一转换为可读动作与对象名称，不直接显示原始事件码。 */
function actionLabel(action: string): string {
  const direct = actionLabels[action];
  if (direct) return direct;
  if (action.startsWith("question.")) {
    return actionLabels[action.slice("question.".length)] ?? "题目审核操作";
  }
  return "更新记录";
}

function targetLabel(targetType: string): string {
  return targetLabels[targetType] ?? "知识体系";
}
</script>

<template>
  <section class="audit-panel" aria-labelledby="audit-title">
    <p class="section-label">最近变更</p>
    <h2 id="audit-title">结构操作记录</h2>
    <ol v-if="items.length" class="audit-list">
      <li v-for="item in items.slice(0, 8)" :key="item.id">
        <span>{{ actionLabel(item.action) }}</span>
        <strong>{{ targetLabel(item.target_type) }}</strong>
        <time :datetime="item.created_at">
          {{ new Date(item.created_at).toLocaleString("zh-CN") }}
        </time>
      </li>
    </ol>
    <p v-else class="empty-copy">当前课程还没有变更记录。</p>
  </section>
</template>
