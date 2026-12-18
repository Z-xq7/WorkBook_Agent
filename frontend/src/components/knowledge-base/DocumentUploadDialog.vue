<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from "vue";

import { ApiError } from "@/api/http";
import type { KnowledgeTree } from "@/api/knowledge";
import type {
  DocumentUploadInput,
  LibraryDocument,
} from "@/api/knowledgeBase";

const MAX_FILE_SIZE = 20 * 1024 * 1024;
const ALLOWED_EXTENSIONS = [".pdf", ".docx", ".md", ".markdown", ".txt"];

const props = defineProps<{
  open: boolean;
  tree: KnowledgeTree;
  uploadApi: (input: DocumentUploadInput) => Promise<LibraryDocument | null>;
  serverError?: string;
}>();

const emit = defineEmits<{
  close: [];
  uploaded: [document: LibraryDocument];
}>();

const dialog = ref<HTMLElement | null>(null);
const file = ref<File | null>(null);
const title = ref("");
const subjectId = ref("");
const chapterId = ref("");
const selectedPointIds = ref<string[]>([]);
const pending = ref(false);
const message = ref("");
const errors = reactive({
  file: "",
  title: "",
  subject: "",
  chapter: "",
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
const points = computed(
  () =>
    (currentSubject.value?.chapters ?? [])
      .filter((chapter) => chapter.is_active)
      .flatMap((chapter) => chapter.knowledge_points ?? [])
      .filter((point) => point.is_active),
);

function reset(): void {
  file.value = null;
  title.value = "";
  subjectId.value = "";
  chapterId.value = "";
  selectedPointIds.value = [];
  pending.value = false;
  message.value = "";
  errors.file = "";
  errors.title = "";
  errors.subject = "";
  errors.chapter = "";
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      reset();
      await nextTick();
      dialog.value?.focus();
    }
  },
);

function clearFieldErrors(): void {
  errors.file = "";
  errors.title = "";
  errors.subject = "";
  errors.chapter = "";
  message.value = "";
}

function chooseFile(event: Event): void {
  clearFieldErrors();
  const selected = (event.target as HTMLInputElement).files?.[0] ?? null;
  if (!selected) {
    file.value = null;
    return;
  }
  const extension = `.${selected.name.toLowerCase().split(".").pop() ?? ""}`;
  if (!ALLOWED_EXTENSIONS.includes(extension)) {
    file.value = null;
    errors.file = "仅支持 PDF、DOCX、Markdown 和 TXT 文件";
    return;
  }
  if (selected.size > MAX_FILE_SIZE) {
    file.value = null;
    errors.file = "资料文件不能超过 20 MiB";
    return;
  }
  file.value = selected;
  if (!title.value.trim()) {
    title.value = selected.name.replace(/\.[^.]+$/, "");
  }
}

function changeSubject(event: Event): void {
  subjectId.value = (event.target as HTMLSelectElement).value;
  chapterId.value = "";
  selectedPointIds.value = [];
  errors.subject = "";
  errors.chapter = "";
}

function validate(): boolean {
  message.value = "";
  if (!file.value) {
    if (!errors.file) {
      errors.file = "请选择资料文件";
    }
  } else {
    errors.file = "";
  }
  if (!title.value.trim()) {
    errors.title = "请输入资料标题";
  } else {
    errors.title = "";
  }
  if (!subjectId.value) {
    errors.subject = "请选择所属课程";
  } else {
    errors.subject = "";
  }
  if (chapterId.value && !chapters.value.some((chapter) => chapter.id === chapterId.value)) {
    errors.chapter = "所属章节不属于当前课程";
  }
  return !errors.file && !errors.title && !errors.subject && !errors.chapter;
}

async function submit(): Promise<void> {
  if (pending.value || !validate()) {
    return;
  }
  pending.value = true;
  try {
    const uploaded = await props.uploadApi({
      file: file.value!,
      title: title.value.trim(),
      subject_id: subjectId.value,
      chapter_id: chapterId.value || null,
      knowledge_point_ids: [...selectedPointIds.value],
    });
    if (uploaded) {
      emit("uploaded", uploaded);
      emit("close");
      return;
    }
    await nextTick();
    message.value =
      props.serverError || "资料上传失败，请检查文件或课程信息后重试";
  } catch (error) {
    message.value =
      error instanceof ApiError
        ? error.message
        : "资料上传失败，请检查文件或课程信息后重试";
  } finally {
    pending.value = false;
  }
}

function close(): void {
  if (!pending.value) {
    emit("close");
  }
}
</script>

<template>
  <div v-if="open" class="dialog-backdrop" @click.self="close">
    <section
      ref="dialog"
      class="import-dialog upload-dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="upload-document-title"
      tabindex="-1"
      @keydown.esc="close"
    >
      <div class="workspace-section-heading">
        <div>
          <p class="section-label">资料入库</p>
          <h2 id="upload-document-title">上传课程资料</h2>
        </div>
        <button class="quiet-button" type="button" :disabled="pending" @click="close">
          关闭
        </button>
      </div>
      <p class="helper-copy">
        上传后由后台解析、分块并生成向量。单个文件最大 20 MiB。
      </p>

      <form class="upload-form" novalidate @submit.prevent="submit">
        <label class="knowledge-field knowledge-field--wide" for="document-file">
          <span>资料文件</span>
          <input
            id="document-file"
            name="file"
            type="file"
            accept=".pdf,.docx,.md,.markdown,.txt"
            :disabled="pending"
            :aria-invalid="Boolean(errors.file)"
            @change="chooseFile"
          />
          <small class="field-hint">支持 PDF、DOCX、Markdown 和 TXT</small>
          <small v-if="errors.file" class="field-error" role="alert">
            {{ errors.file }}
          </small>
        </label>

        <label class="knowledge-field knowledge-field--wide" for="document-title">
          <span>资料标题</span>
          <input
            id="document-title"
            v-model="title"
            name="title"
            type="text"
            maxlength="200"
            :disabled="pending"
            :aria-invalid="Boolean(errors.title)"
            placeholder="例如：循环结构讲义"
          />
          <small v-if="errors.title" class="field-error" role="alert">
            {{ errors.title }}
          </small>
        </label>

        <div class="form-grid">
          <label class="knowledge-field" for="document-subject">
            <span>所属课程</span>
            <select
              id="document-subject"
              name="subject_id"
              :value="subjectId"
              :disabled="pending"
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

          <label class="knowledge-field" for="document-chapter">
            <span>所属章节（可选）</span>
            <select
              id="document-chapter"
              v-model="chapterId"
              name="chapter_id"
              :disabled="pending || !subjectId"
              :aria-invalid="Boolean(errors.chapter)"
            >
              <option value="">不指定章节</option>
              <option
                v-for="chapter in chapters"
                :key="chapter.id"
                :value="chapter.id"
              >
                {{ chapter.name }}
              </option>
            </select>
            <small v-if="errors.chapter" class="field-error" role="alert">
              {{ errors.chapter }}
            </small>
          </label>
        </div>

        <fieldset class="upload-points" :disabled="pending || !subjectId">
          <legend>关联考点（可选）</legend>
          <p v-if="!subjectId" class="field-hint">先选择课程，再关联考点。</p>
          <p v-else-if="points.length === 0" class="field-hint">
            当前课程还没有可用考点。
          </p>
          <label
            v-for="point in points"
            v-else
            :key="point.id"
            class="upload-point"
          >
            <input
              v-model="selectedPointIds"
              type="checkbox"
              name="knowledge_point_ids"
              :value="point.id"
              :aria-label="point.name"
            />
            <span>{{ point.name }}</span>
            <small>{{ point.code }}</small>
          </label>
        </fieldset>

        <p v-if="message" class="form-notice" role="alert">{{ message }}</p>

        <div class="dialog-actions">
          <button
            class="secondary-action"
            type="button"
            :disabled="pending"
            @click="close"
          >
            取消
          </button>
          <button class="primary-action" type="submit" :disabled="pending">
            {{ pending ? "正在上传…" : "开始上传" }}
          </button>
        </div>
      </form>
    </section>
  </div>
</template>
