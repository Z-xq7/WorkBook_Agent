<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

import {
  OBJECTIVE_QUESTION_TYPES,
  QUESTION_TYPE_LABELS,
} from "@/api/generation";
import { ApiError } from "@/api/http";
import {
  getPresetPaper,
  PRESET_APPEND_DEFAULT,
  PRESET_APPEND_MAX,
  PRESET_APPEND_MIN,
  PRESET_BLOOM_LABELS,
  PRESET_DIFFICULTY_LABELS,
  PRESET_DIFFICULTY_ORDER,
  PRESET_KIND_LABELS,
  startPresetPaper,
  type PresetPaperDetail,
} from "@/api/presetPapers";
import type { ExportFormat } from "@/api/workbookExports";
import { exportPresetPaper } from "@/api/workbookExports";
import { presetProgressText } from "@/utils/presetDisplay";
import QuestionStem from "@/components/QuestionStem.vue";
import PaperPreview from "@/components/workbook/PaperPreview.vue";

const route = useRoute();
const router = useRouter();

const loading = ref(true);
const loadError = ref("");
const detail = ref<PresetPaperDetail | null>(null);
const replacedCount = ref(0);

const appendWeak = ref(true);
const appendCountInput = ref(String(PRESET_APPEND_DEFAULT));
const starting = ref(false);
const startError = ref("");
const idempotencyKey = ref("");
const exportWord = ref(false);
const exportPdf = ref(true);
const exportMarkdown = ref(false);
const exporting = ref(false);
const exportError = ref("");
const exportIdempotencyKey = ref("");
const exportKeyFormats = ref("");
let loadSerial = 0;

const previewTypeBreakdown = computed(() =>
  OBJECTIVE_QUESTION_TYPES.map((type) => ({
    label: QUESTION_TYPE_LABELS[type] ?? type,
    count:
      detail.value?.items.filter((item) => item.type === type).length ?? 0,
  })),
);
const previewDifficultyBreakdown = computed(() =>
  PRESET_DIFFICULTY_ORDER.map((difficulty) => ({
    label: PRESET_DIFFICULTY_LABELS[difficulty],
    count:
      detail.value?.items.filter((item) => item.difficulty === difficulty)
        .length ?? 0,
  })),
);
const previewScopeLabel = computed(() => {
  const current = detail.value;
  if (!current) return "";
  const parts: string[] = [];
  if (current.scope.chapter) parts.push(current.scope.chapter.name);
  for (const point of current.scope.knowledge_points) {
    parts.push(`${point.name}（${point.code}）`);
  }
  return parts.length > 0 ? parts.join("、") : "全课程";
});

const appendCount = computed<number | null>(() => {
  if (!appendWeak.value) {
    return 0;
  }
  const raw = String(appendCountInput.value).trim();
  if (!/^\d+$/.test(raw)) {
    return null;
  }
  const value = Number(raw);
  if (value < PRESET_APPEND_MIN || value > PRESET_APPEND_MAX) {
    return null;
  }
  return value;
});

const canStart = computed(
  () =>
    Boolean(detail.value && detail.value.items.length > 0) &&
    appendCount.value !== null &&
    !starting.value,
);

const selectedFormats = computed<ExportFormat[]>(() => {
  const formats: ExportFormat[] = [];
  if (exportWord.value) formats.push("docx");
  if (exportPdf.value) formats.push("pdf");
  if (exportMarkdown.value) formats.push("markdown");
  return formats;
});

const canExport = computed(
  () => selectedFormats.value.length > 0 && !exporting.value,
);

const startButtonText = computed(() => {
  if (starting.value) {
    return "正在创建…";
  }
  const count = appendCount.value;
  if (count !== null && count > 0) {
    return `开始练习（预置 + ${count} 道薄弱题）`;
  }
  return "开始练习";
});

function freshIdempotencyKey(): string {
  const uuid = globalThis.crypto?.randomUUID?.();
  if (uuid) {
    return uuid.replaceAll("-", "");
  }
  const suffix = Math.random()
    .toString(36)
    .slice(2)
    .padEnd(16, "0")
    .slice(0, 16);
  return `${Date.now().toString(36)}${suffix}`.slice(0, 64);
}

async function loadDetail(): Promise<void> {
  const current = ++loadSerial;
  loading.value = true;
  loadError.value = "";
  try {
    const result = await getPresetPaper(String(route.params.id));
    if (current !== loadSerial) {
      return;
    }
    detail.value = result;
    replacedCount.value = result.replaced_count;
  } catch (reason) {
    if (current !== loadSerial) {
      return;
    }
    detail.value = null;
    loadError.value =
      reason instanceof ApiError ? reason.message : "预置卷详情加载失败";
  } finally {
    if (current === loadSerial) {
      loading.value = false;
    }
  }
}

async function reloadAfterUnavailable(notice: string): Promise<void> {
  await loadDetail();
  if (loadError.value) {
    const trimmed = notice.trim() || "该预置卷已不可用";
    const base = trimmed.endsWith("。") ? trimmed : `${trimmed}。`;
    loadError.value = `${base}请返回预置书架刷新。`;
  }
}

async function start(): Promise<void> {
  if (!detail.value || !canStart.value) {
    return;
  }
  const weakCount = appendCount.value ?? 0;
  starting.value = true;
  startError.value = "";
  const key = idempotencyKey.value || freshIdempotencyKey();
  idempotencyKey.value = key;
  try {
    const created = await startPresetPaper(detail.value.id, weakCount, key);
    await router.push(`/exercises/${created.exercise_id}`);
  } catch (reason) {
    const message =
      reason instanceof ApiError ? reason.message : "创建练习失败，请稍后重试";
    startError.value = message;
    if (
      reason instanceof ApiError &&
      reason.code === "PRESET_PAPER_UNAVAILABLE"
    ) {
      idempotencyKey.value = "";
      await reloadAfterUnavailable(message);
    }
  } finally {
    starting.value = false;
  }
}

function changeCondition(): void {
  idempotencyKey.value = "";
}

async function exportBook(): Promise<void> {
  if (!detail.value || !canExport.value) {
    return;
  }
  const formats = selectedFormats.value;
  const signature = formats.join(",");
  exporting.value = true;
  exportError.value = "";
  if (!exportIdempotencyKey.value || exportKeyFormats.value !== signature) {
    exportIdempotencyKey.value = freshIdempotencyKey();
    exportKeyFormats.value = signature;
  }
  try {
    await exportPresetPaper(detail.value.id, formats, exportIdempotencyKey.value);
    await router.push("/workbooks");
  } catch (reason) {
    const message =
      reason instanceof ApiError ? reason.message : "创建导出任务失败，请稍后重试";
    exportError.value = message;
    if (
      reason instanceof ApiError &&
      reason.code === "PRESET_PAPER_UNAVAILABLE"
    ) {
      exportIdempotencyKey.value = "";
      exportKeyFormats.value = "";
      await reloadAfterUnavailable(message);
    }
  } finally {
    exporting.value = false;
  }
}

watch([appendWeak, appendCountInput], changeCondition);
watch([exportWord, exportPdf, exportMarkdown], () => {
  exportError.value = "";
});

watch(
  () => route.params.id,
  () => {
    idempotencyKey.value = "";
    startError.value = "";
    exportIdempotencyKey.value = "";
    exportKeyFormats.value = "";
    exportError.value = "";
    void loadDetail();
  },
);

onMounted(() => {
  void loadDetail();
});
</script>

<template>
  <section class="preset-detail workspace-view" aria-labelledby="preset-detail-title">
    <p v-if="loading" class="loading-line" role="status">正在加载预置卷…</p>

    <template v-else-if="loadError">
      <div class="workspace-title-row">
        <div>
          <p class="section-label">预置练习册</p>
          <h1 id="preset-detail-title">预置练习详情</h1>
        </div>
      </div>
      <p class="form-notice" role="alert">{{ loadError }}</p>
      <div class="inline-actions">
        <RouterLink class="secondary-action" to="/preset-papers">
          返回预置书架
        </RouterLink>
        <button class="secondary-action" type="button" @click="loadDetail">
          重试
        </button>
      </div>
    </template>

    <template v-else-if="detail">
      <section class="kb-card preset-detail__card">
        <header class="workspace-title-row">
          <div>
            <p class="section-label">
              {{ PRESET_KIND_LABELS[detail.kind] ?? detail.kind }}
            </p>
            <h1 id="preset-detail-title">{{ detail.title }}</h1>
            <p class="workspace-lead">{{ detail.subject.name }}</p>
          </div>
          <RouterLink class="secondary-action" to="/preset-papers">
            返回预置书架
          </RouterLink>
        </header>

        <p v-if="detail.intro" class="preset-card__intro">{{ detail.intro }}</p>

        <p v-if="replacedCount > 0" class="preset-status-note" role="status">
          本卷已更新 {{ replacedCount }} 道题。
        </p>
        <p class="helper-copy">
          本卷为预置题库卷，开练不调用模型，秒开且无生成成本。
        </p>

        <PaperPreview
          :subject-name="detail.subject.name"
          :paper-kind="PRESET_KIND_LABELS[detail.kind] ?? detail.kind"
          :count="detail.items.length"
          :target-count="detail.target_count"
          :type-breakdown="previewTypeBreakdown"
          :difficulty-breakdown="previewDifficultyBreakdown"
          strategy-label="预置题库"
          :scope-label="previewScopeLabel"
          context="detail"
        />

        <dl class="preset-detail__meta">
          <div>
            <dt>预估时长</dt>
            <dd>{{ detail.est_minutes }} 分钟</dd>
          </div>
          <div>
            <dt>练习进度</dt>
            <dd>{{ presetProgressText(detail) }}</dd>
          </div>
        </dl>

        <div v-if="detail.active_exercise_id" class="preset-active-note">
          <p>你有一次进行中的练习。</p>
          <RouterLink
            class="primary-action"
            :to="`/exercises/${detail.active_exercise_id}`"
          >
            继续作答
          </RouterLink>
        </div>
      </section>

      <div class="preset-detail__grid">
      <section class="kb-card preset-conditions" aria-labelledby="preset-conditions-title">
        <header class="workspace-section-heading">
          <div>
            <p class="section-label">练习条件</p>
            <h2 id="preset-conditions-title">设置练习条件</h2>
          </div>
          <span class="tag indigo">不调用模型</span>
        </header>

        <label class="preset-check">
          <input v-model="appendWeak" type="checkbox" name="append_weak" />
          <span>追加我的薄弱题</span>
        </label>

        <label
          v-if="appendWeak"
          class="knowledge-field preset-append-field"
          for="preset-append-count"
        >
          <span>追加题量</span>
          <input
            id="preset-append-count"
            v-model="appendCountInput"
            type="number"
            name="append_weak_count"
            :min="PRESET_APPEND_MIN"
            :max="PRESET_APPEND_MAX"
            step="1"
            :aria-invalid="appendCount === null"
          />
        </label>
        <p v-if="appendCount === null" class="field-error" role="alert">
          追加题量须为 0 到 10 的整数。
        </p>
        <p v-else class="field-hint">
          未勾选按 0 题处理；追加题来自你的薄弱考点，按掌握度权重选题。
        </p>

        <p v-if="startError" class="form-notice" role="alert">{{ startError }}</p>

        <div class="preset-conditions__actions">
          <button
            class="primary-action"
            type="button"
            :disabled="!canStart"
            @click="start"
          >
            {{ startButtonText }}
          </button>
        </div>
      </section>

      <section
        class="kb-card preset-conditions preset-export"
        aria-labelledby="preset-export-title"
      >
        <header class="workspace-section-heading">
          <div>
            <p class="section-label">导出练习册</p>
            <h2 id="preset-export-title">选择导出格式</h2>
          </div>
          <span class="tag indigo">双卷异步生成</span>
        </header>

        <fieldset class="export-format-fieldset">
          <legend>导出格式</legend>
          <label class="preset-check">
            <input v-model="exportWord" type="checkbox" name="export_docx" />
            <span>Word（.docx）</span>
          </label>
          <label class="preset-check">
            <input v-model="exportPdf" type="checkbox" name="export_pdf" />
            <span>PDF</span>
          </label>
          <label class="preset-check">
            <input v-model="exportMarkdown" type="checkbox" name="export_markdown" />
            <span>Markdown（.md）</span>
          </label>
        </fieldset>
        <p v-if="selectedFormats.length === 0" class="field-error" role="alert">
          请至少选择一种导出格式。
        </p>
        <p v-else class="field-hint">
          可选择 Word、PDF 或 Markdown，同时生成题目卷与答案卷，两卷题号严格对应；导出在后台异步完成。
        </p>
        <p v-if="exportError" class="form-notice" role="alert">{{ exportError }}</p>

        <div class="preset-conditions__actions">
          <button
            class="primary-action"
            type="button"
            :disabled="!canExport"
            @click="exportBook"
          >
            {{ exporting ? "正在创建导出任务…" : "导出练习册" }}
          </button>
        </div>
      </section>
      </div>

      <section class="kb-card preset-items-section" aria-labelledby="preset-items-title">
        <header class="workspace-section-heading">
          <div>
            <p class="section-label">题目预览</p>
            <h2 id="preset-items-title">预置卷题目</h2>
          </div>
          <span class="kb-count">共 {{ detail.items.length }} 题</span>
        </header>

        <ol
          v-if="detail.items.length > 0"
          class="preset-items"
          aria-label="预置卷题目列表"
        >
          <li
            v-for="item in detail.items"
            :key="item.question_id"
            class="preset-item"
          >
            <header class="preset-item__head">
              <span class="preset-item__number">第 {{ item.seq }} 题</span>
              <div class="preset-item__tags">
                <span class="tag">
                  {{ QUESTION_TYPE_LABELS[item.type] ?? item.type }}
                </span>
                <span
                  v-if="item.type === 'short_answer' || item.type === 'coding'"
                  class="tag amber"
                >
                  AI 参考评分
                </span>
                <span class="tag">
                  {{ PRESET_DIFFICULTY_LABELS[item.difficulty] ?? item.difficulty }}
                </span>
                <span class="tag sky">
                  {{ PRESET_BLOOM_LABELS[item.bloom_level] ?? item.bloom_level }}
                </span>
              </div>
            </header>
            <p class="preset-item__kp">主考点：{{ item.knowledge_point_code }}</p>
            <QuestionStem class="preset-item__stem" :stem="item.stem" />
          </li>
        </ol>
        <p v-else class="helper-copy">本卷暂无题目。</p>
      </section>
    </template>
  </section>
</template>
