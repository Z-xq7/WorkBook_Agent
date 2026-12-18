<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from "vue";

import { ApiError } from "@/api/http";
import type { KnowledgeTree } from "@/api/knowledge";
import type {
  RetrievalRequest,
  RetrievalResponse,
} from "@/api/knowledgeBase";

const props = defineProps<{
  tree: KnowledgeTree;
  retrieveApi: (request: RetrievalRequest) => Promise<RetrievalResponse | null>;
  externalError?: string;
}>();

const query = ref("");
const subjectId = ref("");
const chapterId = ref("");
const knowledgePointId = ref("");
const topK = ref(3);
const minSimilarity = ref(0.3);
const pending = ref(false);
const message = ref("");
const result = ref<RetrievalResponse | null>(null);
const errors = reactive({
  subject: "",
  query: "",
  topK: "",
  similarity: "",
});

const subjects = computed(() =>
  props.tree.subjects.filter((subject) => subject.is_active),
);
const currentSubject = computed(
  () => subjects.value.find((subject) => subject.id === subjectId.value) ?? null,
);
const chapters = computed(
  () =>
    currentSubject.value?.chapters?.filter((chapter) => chapter.is_active) ?? [],
);
const points = computed(() =>
  (currentSubject.value?.chapters ?? [])
    .filter((chapter) => chapter.is_active)
    .flatMap((chapter) => chapter.knowledge_points ?? [])
    .filter((point) => point.is_active),
);

const appliedSubjectName = computed(
  () => currentSubject.value?.name ?? "未选择课程",
);
const appliedChapterName = computed(
  () =>
    chapters.value.find((chapter) => chapter.id === chapterId.value)?.name ??
    "全部章节",
);
const appliedPointName = computed(
  () =>
    points.value.find((point) => point.id === knowledgePointId.value)?.name ??
    "全部考点",
);

watch([subjectId, chapterId, knowledgePointId], () => {
  result.value = null;
  message.value = "";
});

function changeSubject(event: Event): void {
  subjectId.value = (event.target as HTMLSelectElement).value;
  chapterId.value = "";
  knowledgePointId.value = "";
  errors.subject = "";
  message.value = "";
}

function validate(): boolean {
  errors.subject = subjectId.value ? "" : "请选择课程";
  errors.query = query.value.trim() ? "" : "请输入检索问题";
  errors.topK =
    Number.isInteger(Number(topK.value)) &&
    Number(topK.value) >= 1 &&
    Number(topK.value) <= 10
      ? ""
      : "Top-K 必须是 1 到 10 的整数";
  errors.similarity =
    Number.isFinite(Number(minSimilarity.value)) &&
    Number(minSimilarity.value) >= 0 &&
    Number(minSimilarity.value) <= 1
      ? ""
      : "最低相似度必须在 0 到 1 之间";
  return !errors.subject && !errors.query && !errors.topK && !errors.similarity;
}

async function submit(): Promise<void> {
  if (pending.value || !validate()) {
    return;
  }
  pending.value = true;
  message.value = "";
  try {
    const response = await props.retrieveApi({
      subject_id: subjectId.value,
      query: query.value.trim(),
      chapter_id: chapterId.value || null,
      knowledge_point_ids: knowledgePointId.value
        ? [knowledgePointId.value]
        : [],
      top_k: Number(topK.value),
      min_similarity: Number(minSimilarity.value),
    });
    result.value = response;
    if (!response) {
      await nextTick();
      message.value = props.externalError || "知识库检索失败，请稍后重试";
    }
  } catch (error) {
    message.value =
      error instanceof ApiError ? error.message : "知识库检索失败，请稍后重试";
  } finally {
    pending.value = false;
  }
}

function pageLabel(page: number | null, pageEnd: number | null): string {
  if (page === null) {
    return "文档内容";
  }
  if (pageEnd !== null && pageEnd !== page) {
    return `第 ${page}–${pageEnd} 页`;
  }
  return `第 ${page} 页`;
}
</script>

<template>
  <section class="kb-card retrieval-workbench" aria-labelledby="retrieval-title">
    <div class="workspace-section-heading">
      <div>
        <p class="section-label">证据召回</p>
        <h2 id="retrieval-title">检索测试台</h2>
      </div>
      <p class="helper-copy">只查询已完成且未隔离的资料片段。</p>
    </div>

    <form class="retrieval-form" novalidate @submit.prevent="submit">
      <label class="knowledge-field knowledge-field--wide" for="retrieval-query">
        <span>检索问题</span>
        <textarea
          id="retrieval-query"
          v-model="query"
          name="query"
          rows="3"
          maxlength="2000"
          :aria-invalid="Boolean(errors.query)"
          placeholder="例如：可变参数如何工作"
        />
        <small v-if="errors.query" class="field-error" role="alert">
          {{ errors.query }}
        </small>
      </label>

      <div class="retrieval-filters">
        <label class="knowledge-field" for="retrieval-subject">
          <span>课程过滤</span>
          <select
            id="retrieval-subject"
            name="subject_id"
            :value="subjectId"
            :aria-invalid="Boolean(errors.subject)"
            @change="changeSubject"
          >
            <option value="">请选择课程</option>
            <option
              v-for="subject in subjects"
              :key="subject.id"
              :value="subject.id"
            >
              {{ subject.name }}
            </option>
          </select>
          <small v-if="errors.subject" class="field-error" role="alert">
            {{ errors.subject }}
          </small>
        </label>

        <label class="knowledge-field" for="retrieval-chapter">
          <span>章节过滤</span>
          <select
            id="retrieval-chapter"
            v-model="chapterId"
            name="chapter_id"
            :disabled="!subjectId"
          >
            <option value="">全部章节</option>
            <option
              v-for="chapter in chapters"
              :key="chapter.id"
              :value="chapter.id"
            >
              {{ chapter.name }}
            </option>
          </select>
        </label>

        <label class="knowledge-field" for="retrieval-point">
          <span>考点过滤</span>
          <select
            id="retrieval-point"
            v-model="knowledgePointId"
            name="knowledge_point_id"
            :disabled="!subjectId"
          >
            <option value="">全部考点</option>
            <option
              v-for="point in points"
              :key="point.id"
              :value="point.id"
            >
              {{ point.name }}
            </option>
          </select>
        </label>

        <label class="knowledge-field" for="retrieval-top-k">
          <span>Top-K</span>
          <input
            id="retrieval-top-k"
            v-model.number="topK"
            name="top_k"
            type="number"
            min="1"
            max="10"
            step="1"
            :aria-invalid="Boolean(errors.topK)"
          />
          <small v-if="errors.topK" class="field-error" role="alert">
            {{ errors.topK }}
          </small>
        </label>

        <label class="knowledge-field" for="retrieval-similarity">
          <span>最低相似度</span>
          <input
            id="retrieval-similarity"
            v-model.number="minSimilarity"
            name="min_similarity"
            type="number"
            min="0"
            max="1"
            step="0.05"
            :aria-invalid="Boolean(errors.similarity)"
          />
          <small v-if="errors.similarity" class="field-error" role="alert">
            {{ errors.similarity }}
          </small>
        </label>
      </div>

      <div class="retrieval-actions">
        <button class="primary-action" type="submit" :disabled="pending">
          {{ pending ? "正在检索…" : "执行检索" }}
        </button>
      </div>
    </form>

    <p v-if="message" class="form-notice" role="alert">{{ message }}</p>

    <div v-if="result" class="retrieval-output" aria-live="polite">
      <p class="retrieval-conditions">
        已应用：{{ appliedSubjectName }} · {{ appliedChapterName }} ·
        {{ appliedPointName }} · Top {{ result.top_k }} · 相似度不低于
        {{ result.min_similarity.toFixed(2) }}
      </p>

      <div v-if="result.results.length" class="retrieval-results">
        <article
          v-for="item in result.results"
          :key="item.chunk_id"
          class="retrieval-card"
        >
          <header class="retrieval-card__head">
            <div>
              <p class="section-label">{{ pageLabel(item.page, item.page_end) }}</p>
              <h3>{{ item.document_title }}</h3>
            </div>
            <span class="tag indigo">相似度 {{ item.similarity.toFixed(2) }}</span>
          </header>
          <p class="retrieval-snippet">{{ item.snippet }}</p>
        </article>
      </div>
      <div v-else class="retrieval-empty">
        <h3>没有找到符合条件的资料片段</h3>
        <p>
          已检查 {{ appliedSubjectName }}、{{ appliedChapterName }} 和
          {{ appliedPointName }}，可以降低相似度或放宽过滤条件后重试。
        </p>
      </div>
    </div>
  </section>
</template>
