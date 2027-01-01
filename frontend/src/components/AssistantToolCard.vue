<script setup lang="ts">
import { computed } from "vue";

import type { AssistantCardData, AssistantToolCallRecord } from "@/api/assistant";

const props = withDefaults(
  defineProps<{
    record: AssistantToolCallRecord;
    busy?: boolean;
    activeAction?: "" | "confirm" | "cancel";
    disabled?: boolean;
  }>(),
  { busy: false, activeAction: "", disabled: false },
);

const emit = defineEmits<{
  (event: "confirm", toolCallId: string): void;
  (event: "cancel", toolCallId: string): void;
  (event: "explain", questionId: string): void;
}>();

const card = computed<AssistantCardData>(() => props.record.card ?? {});
const isConfirm = computed(
  () => card.value.type === "confirm" && props.record.status === "awaiting_confirm",
);
const resultStatus = computed(() => card.value.status || props.record.status);

const masteryItems = computed(() =>
  Array.isArray(card.value.mastery) ? card.value.mastery : [],
);
const explanationMastery = computed(() =>
  typeof card.value.mastery === "number" ? card.value.mastery : null,
);
const wrongItems = computed(() => (card.value.wrong ?? []).slice(0, 3));
const todayItems = computed(() => card.value.today?.items ?? []);

function formatRate(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${Math.round(value * 1000) / 10}%`;
}

function widthOf(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "0%";
  }
  return `${Math.max(0, Math.min(100, Math.round(value * 100)))}%`;
}

const resultTitle = computed(() => {
  if (resultStatus.value === "rejected") return "已取消";
  if (resultStatus.value === "refused") return "已拒绝";
  if (resultStatus.value === "failed") return "操作失败";
  if (resultStatus.value === "succeeded") return "已完成";
  return "提示";
});

function resultTone(): string {
  if (resultStatus.value === "failed") return "red";
  if (resultStatus.value === "refused") return "amber";
  if (resultStatus.value === "succeeded") return "green";
  return "";
}

function taskStatusLabel(value: string | undefined): string {
  const labels: Record<string, string> = {
    pending: "排队中",
    running: "生成中",
    succeeded: "已完成",
    partially_succeeded: "部分完成",
    failed: "失败",
    cancelled: "已取消",
  };
  return value ? (labels[value] ?? value) : "处理中";
}

function modelLabel(source: string | undefined, model: string | undefined): string {
  const name = model || "未指定";
  if (source === "custom") return `自定义模型 ${name}`;
  if (source === "none") return "组卷与导出不调用模型";
  return `平台默认模型 ${name}`;
}

function confirm(): void {
  if (props.busy || props.disabled) return;
  emit("confirm", props.record.tool_call_id);
}

function cancel(): void {
  if (props.busy || props.disabled) return;
  emit("cancel", props.record.tool_call_id);
}

function askExplain(questionId: string): void {
  if (props.disabled) return;
  emit("explain", questionId);
}
</script>

<template>
  <div v-if="card.type === 'question_list'" class="assistant-card assistant-card--questions">
    <header class="assistant-card__head">
      <span class="tag indigo">题目检索</span>
      <span class="assistant-card__count">共 {{ card.total ?? card.items?.length ?? 0 }} 条</span>
    </header>
    <p v-if="!card.items?.length" class="assistant-card__empty">
      {{ card.empty_message || "没有找到匹配的题目，可以调整关键词或课程内容。" }}
    </p>
    <ul v-else class="assistant-question-list">
      <li
        v-for="item in (card.items ?? [])"
        :key="item.question_id"
        class="assistant-question-item"
      >
        <p class="assistant-question-stem">{{ item.stem_preview }}</p>
        <p class="assistant-question-meta">
          <span class="tag">{{ item.type_label }}</span>
          <span class="tag">{{ item.difficulty_label }}</span>
          <span v-if="item.primary_knowledge_point_name" class="assistant-question-kp">
            {{ item.primary_knowledge_point_name }}（{{ item.primary_knowledge_point_code }}）
          </span>
          <span v-if="item.subject_name">{{ item.subject_name }}</span>
        </p>
        <button
          class="text-button assistant-explain-btn"
          type="button"
          :disabled="disabled"
          @click="askExplain(item.question_id)"
        >
          让助手讲解
        </button>
      </li>
    </ul>
    <p class="assistant-card__foot">仅展示题干预览与考点，不展示答案与解析。</p>
  </div>

  <div
    v-else-if="card.type === 'explanation'"
    class="assistant-card assistant-card--explanation"
  >
    <header class="assistant-card__head">
      <span class="tag" :class="card.mode === 'hint' ? 'amber' : 'green'">
        {{ card.mode_label || (card.mode === "hint" ? "方向提示" : "完整讲解") }}
      </span>
      <span v-if="card.cached" class="tag sky">缓存</span>
      <span v-if="card.type_label" class="tag">{{ card.type_label }}</span>
      <span v-if="card.difficulty_label" class="tag">{{ card.difficulty_label }}</span>
    </header>
    <p class="assistant-explanation-stem">{{ card.stem_preview }}</p>
    <p v-if="explanationMastery !== null" class="assistant-card__meta">
      当前掌握度 {{ Math.round(explanationMastery * 100) }}%
    </p>
    <p v-if="card.notice" class="assistant-card__notice">{{ card.notice }}</p>
    <details v-if="card.evidence?.length" class="assistant-evidence">
      <summary>参考资料（{{ card.evidence.length }}）</summary>
      <ul>
        <li v-for="(item, index) in (card.evidence ?? [])" :key="index">
          <strong>《{{ item.document_title }}》</strong>
          <span v-if="item.page !== null && item.page !== undefined">第 {{ item.page }} 页</span>
          <p>{{ item.snippet }}</p>
        </li>
      </ul>
    </details>
    <p class="assistant-card__foot">
      {{ card.ai_notice || "内容由 AI 生成，仅用于学习参考。" }}
    </p>
  </div>

  <div
    v-else-if="card.type === 'learning_state'"
    class="assistant-card assistant-card--learning"
  >
    <header class="assistant-card__head">
      <span class="tag indigo">学情摘要</span>
    </header>
    <div
      v-if="
        card.sections?.includes('today') ||
        card.sections?.includes('report') ||
        card.sections?.includes('statistics')
      "
      class="assistant-learning-tiles"
    >
      <section v-if="card.sections?.includes('today')" class="assistant-stat assistant-stat--due">
        <span class="assistant-stat__label">今日待复习</span>
        <strong class="assistant-stat__value">
          {{ card.today?.due_count ?? 0 }}<small> 项</small>
        </strong>
      </section>
      <template v-if="card.sections?.includes('report')">
        <section class="assistant-stat">
          <span class="assistant-stat__label">今日已练</span>
          <strong class="assistant-stat__value">
            {{ card.report?.today_answered ?? 0 }}<small> 题</small>
          </strong>
        </section>
        <section class="assistant-stat">
          <span class="assistant-stat__label">连续打卡</span>
          <strong class="assistant-stat__value">
            {{ card.report?.streak_days ?? 0 }}<small> 天</small>
          </strong>
        </section>
        <section class="assistant-stat">
          <span class="assistant-stat__label">近 7 天正确率</span>
          <strong class="assistant-stat__value">
            {{ formatRate(card.report?.window_correct_rate) }}
          </strong>
          <span class="assistant-stat__bar" aria-hidden="true">
            <i :style="{ width: widthOf(card.report?.window_correct_rate) }"></i>
          </span>
        </section>
        <section class="assistant-stat">
          <span class="assistant-stat__label">累计正确率</span>
          <strong class="assistant-stat__value">
            {{ formatRate(card.report?.overall_correct_rate) }}
          </strong>
          <span class="assistant-stat__bar" aria-hidden="true">
            <i :style="{ width: widthOf(card.report?.overall_correct_rate) }"></i>
          </span>
        </section>
      </template>
      <template v-if="card.sections?.includes('statistics')">
        <section class="assistant-stat">
          <span class="assistant-stat__label">已提交练习</span>
          <strong class="assistant-stat__value">
            {{ card.statistics?.submitted_exercise_count ?? 0 }}<small> 次</small>
          </strong>
        </section>
        <section class="assistant-stat">
          <span class="assistant-stat__label">累计作答</span>
          <strong class="assistant-stat__value">
            {{ card.statistics?.answered_count ?? 0 }}<small> 题</small>
          </strong>
        </section>
        <section class="assistant-stat">
          <span class="assistant-stat__label">正确率</span>
          <strong class="assistant-stat__value">
            {{ formatRate(card.statistics?.correct_rate ?? 0) }}
          </strong>
          <span class="assistant-stat__bar" aria-hidden="true">
            <i :style="{ width: widthOf(card.statistics?.correct_rate ?? 0) }"></i>
          </span>
        </section>
        <section class="assistant-stat">
          <span class="assistant-stat__label">活跃错题</span>
          <strong class="assistant-stat__value">
            {{ card.statistics?.active_wrong_count ?? 0 }}<small> 道</small>
          </strong>
        </section>
      </template>
    </div>
    <section v-if="card.sections?.includes('mastery')" class="assistant-learning-block">
      <header class="assistant-learning-block__head">
        <h4>薄弱考点</h4>
      </header>
      <p v-if="!masteryItems.length" class="field-hint">暂无已作答记录</p>
      <ul v-else class="assistant-mastery-list">
        <li v-for="item in masteryItems.slice(0, 5)" :key="item.code">
          <span class="assistant-mastery-list__name" :title="item.name">{{ item.name }}</span>
          <span class="assistant-mastery-list__bar" aria-hidden="true">
            <i :style="{ width: widthOf(item.overall) }"></i>
          </span>
          <strong>{{ Math.round(item.overall * 100) }}%</strong>
        </li>
      </ul>
    </section>
    <section v-if="card.sections?.includes('wrong')" class="assistant-learning-block">
      <header class="assistant-learning-block__head">
        <h4>最近错题</h4>
      </header>
      <p v-if="!card.wrong?.length" class="field-hint">暂无活跃错题</p>
      <ul v-else class="assistant-wrong-chips">
        <li v-for="item in wrongItems" :key="item.wrong_id">
          <span class="assistant-wrong-chips__stem" :title="item.stem_preview">{{ item.stem_preview }}</span>
          <span class="tag">{{ item.error_cause_label }}</span>
        </li>
      </ul>
    </section>
    <section v-if="todayItems.length" class="assistant-learning-block">
      <header class="assistant-learning-block__head">
        <h4>今日待复习题目</h4>
      </header>
      <ul class="assistant-wrong-chips">
        <li v-for="item in todayItems.slice(0, 5)" :key="item.plan_id">
          <span class="assistant-wrong-chips__stem" :title="item.stem_preview">{{ item.stem_preview }}</span>
          <span class="tag">第 {{ item.round }} 轮</span>
        </li>
      </ul>
    </section>
    <div class="assistant-learning-links">
      <RouterLink
        v-if="card.sections?.includes('mastery') || card.sections?.includes('report')"
        class="assistant-inline-link"
        to="/mastery"
      >
        查看学情报告
      </RouterLink>
      <RouterLink
        v-if="card.sections?.includes('wrong') || card.sections?.includes('today')"
        class="assistant-inline-link"
        to="/wrong"
      >
        错题本
      </RouterLink>
      <RouterLink class="assistant-inline-link" to="/recommendations">
        查看薄弱点推荐
      </RouterLink>
    </div>
  </div>

  <div
    v-else-if="card.type === 'learning_plan'"
    class="assistant-card assistant-card--plan"
  >
    <header class="assistant-card__head">
      <span class="tag indigo">学习计划</span>
      <span class="assistant-card__count">
        {{ card.scope }} · {{ card.days?.length ?? 0 }} 天
      </span>
    </header>
    <ol class="assistant-plan-days">
      <li
        v-for="day in card.days ?? []"
        :key="day.day"
        class="assistant-plan-day"
      >
        <div class="assistant-plan-day__head">
          <strong>{{ day.label }}</strong>
          <span>{{ day.date }}</span>
          <span v-if="day.path_label" class="tag">{{ day.path_label }}</span>
          <span
            v-if="day.mastery !== null && day.mastery !== undefined"
            class="assistant-plan-day__mastery"
          >
            掌握度 {{ Math.round(day.mastery * 100) }}%
          </span>
        </div>
        <p class="assistant-plan-day__focus">{{ day.focus }}</p>
        <ul>
          <li v-for="(task, index) in day.tasks" :key="index">{{ task }}</li>
        </ul>
      </li>
    </ol>
    <div class="assistant-learning-links">
      <RouterLink class="assistant-inline-link" to="/recommendations">
        去薄弱点推荐
      </RouterLink>
    </div>
  </div>

  <div
    v-else-if="card.type === 'preset_paper_list'"
    class="assistant-card assistant-card--preset"
  >
    <header class="assistant-card__head">
      <span class="tag indigo">预置练习册</span>
      <span class="assistant-card__count">
        共 {{ card.total ?? card.preset_papers?.length ?? 0 }} 套
      </span>
    </header>
    <p v-if="!card.preset_papers?.length" class="assistant-card__empty">
      {{ card.empty_message || "当前没有可用的预置练习册。" }}
    </p>
    <ul v-else class="assistant-preset-list">
      <li
        v-for="item in card.preset_papers ?? []"
        :key="item.preset_paper_id"
        class="assistant-preset-item"
      >
        <div>
          <p class="assistant-question-stem">{{ item.title }}</p>
          <p class="assistant-question-meta">
            <span class="tag">{{ item.subject_name }}</span>
            <span class="tag">{{ item.target_count }} 题</span>
            <span class="tag">{{ item.difficulty_label }}</span>
            <span v-if="item.completed">
              已完成 · 正确率 {{ formatRate(item.latest_correct_rate) }}
            </span>
            <span v-else>未完成 · 练习 {{ item.attempt_count }} 次</span>
          </p>
        </div>
        <RouterLink
          class="secondary-action"
          :to="`/preset-papers/${item.preset_paper_id}`"
        >
          去练习
        </RouterLink>
      </li>
    </ul>
  </div>

  <div
    v-else-if="card.type === 'wrong_list'"
    class="assistant-card assistant-card--wrong"
  >
    <header class="assistant-card__head">
      <span class="tag indigo">错题筛选</span>
      <span class="assistant-card__count">
        共 {{ card.total ?? card.wrong_items?.length ?? 0 }} 条
      </span>
    </header>
    <p v-if="!card.wrong_items?.length" class="assistant-card__empty">
      {{ card.empty_message || "没有符合条件的错题。" }}
    </p>
    <ul v-else class="assistant-wrong-list">
      <li
        v-for="item in card.wrong_items ?? []"
        :key="item.wrong_id"
        class="assistant-wrong-item"
      >
        <p class="assistant-question-stem">{{ item.stem_preview }}</p>
        <p class="assistant-question-meta">
          <span class="tag">{{ item.type_label }}</span>
          <span class="tag">{{ item.error_cause_label }}</span>
          <span>错 {{ item.wrong_count }} 次</span>
        </p>
      </li>
    </ul>
    <div class="assistant-learning-links">
      <RouterLink class="assistant-inline-link" to="/wrong">去错题本</RouterLink>
    </div>
    <p class="assistant-card__foot">仅展示错题摘要与错因，不展示标准答案。</p>
  </div>

  <div
    v-else-if="isConfirm"
    class="assistant-card assistant-card--confirm"
  >
    <header class="assistant-card__head">
      <span class="tag amber">等待确认</span>
      <span class="assistant-card__title">{{ card.title || "写操作确认" }}</span>
    </header>
    <ul v-if="card.detail?.length" class="assistant-confirm-detail">
      <li v-for="(line, index) in (card.detail ?? [])" :key="index">{{ line }}</li>
    </ul>
    <p v-if="card.estimate?.duration" class="assistant-card__meta">
      预估耗时：{{ card.estimate.duration }}
    </p>
    <p v-if="card.estimate?.model_label" class="assistant-card__meta">
      {{ card.estimate.model_label }}
    </p>
    <p class="assistant-card__notice">确认后系统才会执行；取消不会创建任务。</p>
    <div class="assistant-confirm-actions">
      <button
        class="primary-action assistant-confirm-btn"
        type="button"
        :disabled="busy || disabled"
        @click="confirm"
      >
        {{ activeAction === "confirm" ? "正在执行…" : "确认执行" }}
      </button>
      <button
        class="secondary-action assistant-cancel-btn"
        type="button"
        :disabled="busy || disabled"
        @click="cancel"
      >
        {{ activeAction === "cancel" ? "正在取消…" : "取消" }}
      </button>
    </div>
  </div>

  <div
    v-else-if="card.type === 'generation_task'"
    class="assistant-card assistant-card--task"
  >
    <header class="assistant-card__head">
      <span class="tag green">已创建生成任务</span>
    </header>
    <p>
      共 {{ card.item_count ?? 0 }} 题，任务状态：{{ taskStatusLabel(card.task_status) }}
    </p>
    <p class="assistant-card__meta">
      当前生效模型：{{ modelLabel(card.model_source, card.model) }}
    </p>
    <div class="assistant-card__links">
      <RouterLink
        v-if="card.progress_url"
        class="primary-action"
        :to="card.progress_url"
      >
        查看生成进度
      </RouterLink>
      <RouterLink
        v-if="card.exercise_url"
        class="secondary-action"
        :to="card.exercise_url"
      >
        进入练习
      </RouterLink>
    </div>
  </div>

  <div
    v-else-if="card.type === 'workbook_export'"
    class="assistant-card assistant-card--task"
  >
    <header class="assistant-card__head">
      <span class="tag green">已组卷并创建导出任务</span>
    </header>
    <p>
      实际组卷 {{ card.item_count ?? 0 }} 题，目标 {{ card.target_count ?? card.item_count ?? 0 }} 题
    </p>
    <p v-if="(card.shortfall ?? 0) > 0" class="assistant-card__notice">
      当前范围题量不足，缺口 {{ card.shortfall }} 题。
    </p>
    <p v-if="card.formats?.length" class="assistant-card__meta">
      导出格式：{{ (card.formats ?? []).join(" + ") }}
    </p>
    <div class="assistant-card__links">
      <RouterLink
        v-if="card.exercise_url"
        class="primary-action"
        :to="card.exercise_url"
      >
        进入练习
      </RouterLink>
      <RouterLink
        v-if="card.export_url"
        class="secondary-action"
        :to="card.export_url"
      >
        查看导出记录
      </RouterLink>
    </div>
  </div>

  <div
    v-else-if="card.type === 'variant_task'"
    class="assistant-card assistant-card--task"
  >
    <header class="assistant-card__head">
      <span class="tag green">已创建错因变式任务</span>
    </header>
    <p>
      共 {{ card.count ?? 0 }} 题，错因：{{ card.error_cause_label || "未标注" }}，任务状态：{{
        taskStatusLabel(card.task_status)
      }}
    </p>
    <div class="assistant-card__links">
      <RouterLink
        v-if="card.progress_url"
        class="primary-action"
        :to="card.progress_url"
      >
        查看生成进度
      </RouterLink>
      <RouterLink
        v-if="card.exercise_url"
        class="secondary-action"
        :to="card.exercise_url"
      >
        进入练习
      </RouterLink>
    </div>
  </div>

  <div
    v-else
    class="assistant-card assistant-card--result"
  >
    <header class="assistant-card__head">
      <span class="tag" :class="resultTone()">{{ resultTitle }}</span>
    </header>
    <p>
      {{
        card.message ||
        record.error_message ||
        (resultStatus === "succeeded" ? "操作已完成。" : "操作未能完成，请稍后重试。")
      }}
    </p>
    <div v-if="card.exercise_url" class="assistant-card__links">
      <RouterLink class="secondary-action" :to="card.exercise_url">
        进入练习
      </RouterLink>
    </div>
    <div v-if="card.alternatives?.length" class="assistant-alternatives">
      <RouterLink
        v-for="item in (card.alternatives ?? [])"
        :key="item.path"
        class="secondary-action"
        :to="item.path"
      >
        {{ item.label }}
      </RouterLink>
    </div>
  </div>
</template>
