<script setup lang="ts">
import type { ReviewQuestion, ReviewQueueKind } from "@/api/review";

const props = defineProps<{
  items: ReviewQuestion[];
  queue: ReviewQueueKind;
  selected: { id: string; version: number }[];
  loading: boolean;
  total: number;
  page: number;
  size: number;
}>();

const emit = defineEmits<{
  select: [item: ReviewQuestion];
  toggle: [item: ReviewQuestion];
  "page-change": [page: number];
}>();

const statusLabel = {
  auto_passed: "待公共化",
  active: "公共可用",
  suspended: "已停用",
  discarded: "已废弃",
} as const;

const questionTypeLabels: Record<string, string> = {
  single_choice: "单选",
  multiple_choice: "多选",
  judge: "判断",
  fill_blank: "填空",
  code_fill: "代码填空",
  short_answer: "简答",
  coding: "代码编写",
};
const difficultyLabels: Record<string, string> = {
  basic: "基础",
  intermediate: "提高",
  advanced: "进阶",
};

const totalPages = () => Math.max(1, Math.ceil(props.total / props.size));

/** 待公共化队列的默认状态即“待公共化”，行内只突出停用、公共可用等异常状态。 */
function showStatusTag(item: ReviewQuestion): boolean {
  return !(props.queue === "pending" && item.status === "auto_passed");
}
</script>

<template>
  <div class="review-table-wrap" :class="{ 'review-table-wrap--loading': loading }">
    <table class="review-table" :class="`review-table--${queue}`">
      <caption class="visually-hidden">
        {{ queue === "pending" ? "待公共化题目队列" : "复核池题目队列" }}
      </caption>
      <thead>
        <tr>
          <th v-if="queue === 'pending'" scope="col">
            <span class="visually-hidden">选择题目</span>
          </th>
          <th scope="col">质量分</th>
          <th scope="col">题目</th>
          <th scope="col">主考点</th>
          <th scope="col">状态</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="item in items"
          :key="item.id"
          :class="{ 'review-row--selected': selected.some((value) => value.id === item.id) }"
          @click="emit('select', item)"
        >
          <td v-if="queue === 'pending'" data-label="选择">
            <input
              type="checkbox"
              :aria-label="`选择题目：${item.stem}`"
              :checked="selected.some((value) => value.id === item.id)"
              @click.stop
              @change="emit('toggle', item)"
            />
          </td>
          <td data-label="质量分">
            <strong
              class="review-score"
              :class="{ 'review-score--low': (item.quality_score ?? 5) < 4 }"
              :title="
                (item.quality_score ?? 5) < 4
                  ? '质量分（满分 5 分，低于 4 分为低分）'
                  : '质量分（满分 5 分）'
              "
            >
              {{ item.quality_score?.toFixed(2) ?? "—" }}
            </strong>
          </td>
          <td data-label="题目">
            <div class="review-question-cell">
              <span class="review-inline-tags">
                <span class="review-meta">{{ questionTypeLabels[item.type] ?? item.type }}</span>
                <span class="review-meta">{{ difficultyLabels[item.difficulty] ?? item.difficulty }}</span>
              </span>
              <span class="review-stem" :title="item.stem">{{ item.stem }}</span>
              <span
                v-if="item.feedback_count > 0"
                class="review-feedback-count"
              >
                <i aria-hidden="true"></i>待处理反馈 {{ item.feedback_count }}
              </span>
            </div>
          </td>
          <td data-label="主考点">
            {{
              item.knowledge_points.find((point) => point.is_primary)?.name ??
              "未标注"
            }}
          </td>
          <td data-label="状态">
            <span
              v-if="showStatusTag(item)"
              class="review-status"
              :class="{
                'review-status--suspended': item.status === 'suspended',
                'review-status--active': item.status === 'active',
                'review-status--discarded': item.status === 'discarded',
              }"
            >
              <i aria-hidden="true"></i>{{ statusLabel[item.status] }}
            </span>
            <span v-else class="visually-hidden">{{ statusLabel[item.status] }}</span>
            <span class="review-row-open" aria-hidden="true">›</span>
          </td>
        </tr>
        <tr v-if="!loading && items.length === 0">
          <td :colspan="queue === 'pending' ? 5 : 4" class="table-empty">
            <strong>当前队列没有题目</strong>
            <span>新的生成题或停用题会自动进入对应工作区。</span>
          </td>
        </tr>
      </tbody>
    </table>
    <footer v-if="total > size" class="pagination">
      <span>第 {{ page }} / {{ totalPages() }} 页 · 共 {{ total }} 题</span>
      <div class="inline-actions">
        <button class="secondary-action" type="button" :disabled="page <= 1" @click="emit('page-change', page - 1)">
          上一页
        </button>
        <button class="secondary-action" type="button" :disabled="page >= totalPages()" @click="emit('page-change', page + 1)">
          下一页
        </button>
      </div>
    </footer>
  </div>
</template>
