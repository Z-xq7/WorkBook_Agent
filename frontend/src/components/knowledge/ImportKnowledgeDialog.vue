<script setup lang="ts">
import { ref, watch } from "vue";

import { ApiError } from "@/api/http";
import type { ImportCommit, ImportPreview } from "@/api/knowledge";

const props = defineProps<{
  open: boolean;
  previewApi: (content: BodyInit, contentType: string) => Promise<ImportPreview | null>;
  commitApi: (content: BodyInit, contentType: string) => Promise<ImportCommit | null>;
}>();

const emit = defineEmits<{
  close: [];
  imported: [result: ImportCommit];
}>();

const file = ref<File | null>(null);
const preview = ref<ImportPreview | null>(null);
const pending = ref(false);
const message = ref("");

const contentTypes: Record<string, string> = {
  json: "application/json",
  yaml: "application/yaml",
  yml: "application/yaml",
  csv: "text/csv",
};

function contentTypeFor(selected: File): string | null {
  const extension = selected.name.toLowerCase().split(".").pop() ?? "";
  return contentTypes[extension] ?? null;
}

function reset(): void {
  file.value = null;
  preview.value = null;
  pending.value = false;
  message.value = "";
}

watch(
  () => props.open,
  (open) => {
    if (open) {
      reset();
    }
  },
);

function chooseFile(event: Event): void {
  const selected = (event.target as HTMLInputElement).files?.[0] ?? null;
  preview.value = null;
  message.value = "";
  if (!selected) {
    file.value = null;
    return;
  }
  if (!contentTypeFor(selected)) {
    file.value = null;
    message.value = "请选择 .json、.yaml、.yml 或 .csv 文件";
    return;
  }
  file.value = selected;
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function readFile(file: File): Promise<ArrayBuffer> {
  if (typeof file.arrayBuffer === "function") {
    return file.arrayBuffer();
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (reader.result instanceof ArrayBuffer) {
        resolve(reader.result);
      } else {
        reject(new Error("文件读取结果无效"));
      }
    };
    reader.onerror = () => reject(reader.error ?? new Error("文件读取失败"));
    reader.readAsArrayBuffer(file);
  });
}

async function validate(): Promise<void> {
  if (!file.value || pending.value) {
    return;
  }
  const contentType = contentTypeFor(file.value);
  if (!contentType) {
    return;
  }
  pending.value = true;
  message.value = "";
  try {
    preview.value = await props.previewApi(
      await readFile(file.value),
      contentType,
    );
    if (!preview.value) {
      message.value = "预览未返回结果，请检查文件后重试";
    }
  } catch (error) {
    message.value = errorMessage(error, "导入预览失败");
  } finally {
    pending.value = false;
  }
}

async function confirmImport(): Promise<void> {
  if (
    !file.value ||
    !preview.value?.valid ||
    pending.value
  ) {
    return;
  }
  const contentType = contentTypeFor(file.value);
  if (!contentType) {
    return;
  }
  pending.value = true;
  message.value = "";
  try {
    const result = await props.commitApi(
      await readFile(file.value),
      contentType,
    );
    if (result) {
      emit("imported", result);
    } else {
      message.value = "课程导入失败，请检查冲突后重试";
    }
  } catch (error) {
    message.value = errorMessage(error, "课程导入失败");
  } finally {
    pending.value = false;
  }
}
</script>

<template>
  <div v-if="open" class="dialog-backdrop">
    <section
      class="import-dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby="import-title"
    >
      <div class="workspace-section-heading">
        <div>
          <p class="section-label">批量导入</p>
          <h2 id="import-title">预览并导入课程</h2>
        </div>
        <button class="quiet-button" type="button" :disabled="pending" @click="emit('close')">
          关闭
        </button>
      </div>
      <p class="helper-copy">
        支持 JSON、YAML、CSV。导入只创建新课程；确认前不会写入任何数据。
      </p>

      <label class="knowledge-field import-file">
        <span>课程文件</span>
        <input
          type="file"
          accept=".json,.yaml,.yml,.csv,application/json,application/yaml,text/csv"
          :disabled="pending"
          @change="chooseFile"
        />
      </label>

      <div class="dialog-actions">
        <button
          class="secondary-action"
          type="button"
          :disabled="!file || pending"
          @click="validate"
        >
          {{ pending && !preview ? "正在验证" : "验证并预览" }}
        </button>
        <button
          v-if="preview?.valid"
          class="primary-action"
          type="button"
          :disabled="pending"
          @click="confirmImport"
        >
          {{ pending ? "正在导入" : "确认导入课程" }}
        </button>
      </div>

      <p v-if="message" class="form-notice" role="alert">{{ message }}</p>

      <div v-if="preview" class="import-result" aria-live="polite">
        <p v-if="preview.valid" class="import-valid">文件验证通过，可以确认导入。</p>
        <dl class="import-counts">
          <div><dt>课程</dt><dd>{{ preview.course_name }}</dd></div>
          <div><dt>章节</dt><dd>{{ preview.counts.chapters }}</dd></div>
          <div><dt>考点</dt><dd>{{ preview.counts.knowledge_points }}</dd></div>
          <div><dt>前置关系</dt><dd>{{ preview.counts.relations }}</dd></div>
        </dl>
        <ul v-if="preview.issues.length" class="import-issues" role="alert">
          <li v-for="issue in preview.issues" :key="`${issue.path}-${issue.code}`">
            <code>{{ issue.path }}</code>
            <span>{{ issue.message }}</span>
          </li>
        </ul>
      </div>
    </section>
  </div>
</template>
