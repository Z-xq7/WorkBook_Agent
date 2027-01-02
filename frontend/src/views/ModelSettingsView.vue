<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from "vue";

import { ApiError } from "@/api/http";
import {
  createModelConfig,
  deleteModelConfig,
  getModelSettings,
  testModelConfig,
  updateModelAssignment,
  updateModelConfig,
  type ModelConfigUpdatePayload,
  type ModelConfigView,
  type ModelScope,
  type ModelSettingsResponse,
} from "@/api/modelSettings";
import { beijingDateKey, formatBeijingClock } from "@/utils/beijingTime";

type FieldKey = "" | "name" | "api_base" | "model" | "api_key";

interface ConfigForm {
  name: string;
  api_base: string;
  model: string;
  api_key: string;
}

interface CardUi {
  testing: boolean;
  deleting: boolean;
  confirmDelete: boolean;
  error: string;
  testStatus: string;
  testNote: string;
  testError: string;
}

function emptyForm(): ConfigForm {
  return { name: "", api_base: "", model: "", api_key: "" };
}

function emptyCardUi(): CardUi {
  return {
    testing: false,
    deleting: false,
    confirmDelete: false,
    error: "",
    testStatus: "",
    testNote: "",
    testError: "",
  };
}

const scopeList: ModelScope[] = ["generation", "assistant"];
const scopeLabels: Record<ModelScope, string> = {
  generation: "题目生成模型",
  assistant: "学习助手模型",
};

const loading = ref(true);
const loadError = ref("");
const settings = ref<ModelSettingsResponse | null>(null);
const pageStatus = ref("");
const pageError = ref("");

const formOpen = ref(false);
const editingId = ref<string | null>(null);
const form = reactive<ConfigForm>(emptyForm());
const showKey = ref(false);
const formBusy = ref(false);
const formError = ref("");
const formFieldError = ref<FieldKey>("");

const cardUi = reactive<Record<string, CardUi>>({});
const assignmentBusy = reactive<Record<ModelScope, boolean>>({
  generation: false,
  assistant: false,
});
const assignmentError = reactive<Record<ModelScope, string>>({
  generation: "",
  assistant: "",
});
const assignmentStatus = reactive<Record<ModelScope, string>>({
  generation: "",
  assistant: "",
});

const editingModel = computed<ModelConfigView | null>(
  () => settings.value?.models.find((item) => item.id === editingId.value) ?? null,
);
const canAdd = computed(() => {
  const current = settings.value;
  if (!current) return false;
  return current.models.length < current.limit;
});

function errorMessage(reason: unknown, fallback: string): string {
  return reason instanceof ApiError && reason.message ? reason.message : fallback;
}

function fieldFromMessage(message: string): FieldKey {
  if (/名称/.test(message)) return "name";
  if (/API Key|密钥/i.test(message)) return "api_key";
  if (/接口地址|HTTPS|域名|IP 地址/.test(message)) return "api_base";
  if (/模型名/.test(message)) return "model";
  return "";
}

function uiFor(modelId: string): CardUi {
  if (!cardUi[modelId]) {
    cardUi[modelId] = emptyCardUi();
  }
  return cardUi[modelId]!;
}

function clearCardMessages(modelId: string): void {
  const state = uiFor(modelId);
  state.error = "";
  state.testStatus = "";
  state.testNote = "";
  state.testError = "";
}

function formatDateTime(value: string | null): string {
  if (!value) return "尚未测试";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${beijingDateKey(date)} ${formatBeijingClock(date)}`;
}

function assignmentSummary(scope: ModelScope): string {
  const current = settings.value?.assignments[scope];
  if (!current) return "";
  if (current.effective === "custom") {
    const label = current.model_name
      ? `${current.model_name}（${current.effective_model}）`
      : current.effective_model;
    return `当前模型：自定义模型 ${label}`;
  }
  return `当前模型：平台默认模型 ${current.effective_model}`;
}

function assignedScopes(modelId: string): string[] {
  const assignments = settings.value?.assignments;
  if (!assignments) return [];
  const labels: string[] = [];
  for (const scope of scopeList) {
    if (assignments[scope].model_id === modelId) {
      labels.push(scope === "generation" ? "题目生成" : "学习助手");
    }
  }
  return labels;
}

async function reloadSettings(): Promise<void> {
  settings.value = await getModelSettings();
}

async function loadSettings(): Promise<void> {
  loading.value = true;
  loadError.value = "";
  pageStatus.value = "";
  pageError.value = "";
  try {
    await reloadSettings();
  } catch (reason) {
    loadError.value = errorMessage(reason, "模型设置加载失败");
  } finally {
    loading.value = false;
  }
}

function resetFormMessages(): void {
  formError.value = "";
  formFieldError.value = "";
}

function closeForm(): void {
  formOpen.value = false;
  editingId.value = null;
  form.name = "";
  form.api_base = "";
  form.model = "";
  form.api_key = "";
  showKey.value = false;
  resetFormMessages();
}

function startCreate(): void {
  if (!canAdd.value) return;
  editingId.value = null;
  form.name = "";
  form.api_base = "";
  form.model = "";
  form.api_key = "";
  showKey.value = false;
  resetFormMessages();
  formOpen.value = true;
  pageStatus.value = "";
  pageError.value = "";
  void nextTick(() => {
    const card = document.querySelector(".model-config-form-card");
    (card as HTMLElement | null)?.scrollIntoView?.({
      behavior: "smooth",
      block: "start",
    });
  });
}

function startEdit(model: ModelConfigView): void {
  editingId.value = model.id;
  form.name = model.name;
  form.api_base = model.api_base;
  form.model = model.model;
  form.api_key = "";
  showKey.value = false;
  resetFormMessages();
  formOpen.value = true;
  pageStatus.value = "";
  pageError.value = "";
  void nextTick(() => {
    const card = document.querySelector(".model-config-form-card");
    (card as HTMLElement | null)?.scrollIntoView?.({
      behavior: "smooth",
      block: "start",
    });
  });
}

async function submitForm(): Promise<void> {
  if (formBusy.value) return;
  resetFormMessages();
  const name = form.name.trim();
  const apiBase = form.api_base.trim();
  const modelName = form.model.trim();
  const apiKey = form.api_key.trim();
  if (!name) {
    formError.value = "请输入模型名称";
    formFieldError.value = "name";
    return;
  }
  if (!apiBase) {
    formError.value = "请输入接口地址";
    formFieldError.value = "api_base";
    return;
  }
  if (!modelName) {
    formError.value = "请输入模型名";
    formFieldError.value = "model";
    return;
  }
  if (!editingId.value && !apiKey) {
    formError.value = "请输入 API Key";
    formFieldError.value = "api_key";
    return;
  }
  formBusy.value = true;
  try {
    if (editingId.value) {
      const payload: ModelConfigUpdatePayload = {
        name,
        api_base: apiBase,
        model: modelName,
      };
      if (apiKey) payload.api_key = apiKey;
      await updateModelConfig(editingId.value, payload);
      await reloadSettings();
      pageStatus.value = "已保存模型配置";
    } else {
      await createModelConfig({
        name,
        api_base: apiBase,
        model: modelName,
        api_key: apiKey,
      });
      await reloadSettings();
      pageStatus.value = "已添加模型配置";
    }
    closeForm();
  } catch (reason) {
    const message = errorMessage(reason, "保存失败，请稍后重试");
    formError.value = message;
    formFieldError.value = fieldFromMessage(message);
  } finally {
    formBusy.value = false;
  }
}

async function testConnection(model: ModelConfigView): Promise<void> {
  const state = uiFor(model.id);
  if (state.testing || state.deleting) return;
  state.testing = true;
  state.confirmDelete = false;
  state.testStatus = "";
  state.testNote = "";
  state.testError = "";
  state.error = "";
  try {
    const result = await testModelConfig(model.id);
    if (result.ok) {
      const usedModel = result.model ?? model.model;
      const latency = result.latency_ms ?? 0;
      state.testStatus = `连接成功（模型 ${usedModel}，${latency} 毫秒）`;
      if (result.message && result.message !== "连接成功") {
        state.testNote = result.message;
      }
      await reloadSettings();
    } else {
      state.testError = result.message || "连接测试失败，请检查配置后重试";
    }
  } catch (reason) {
    state.testError = errorMessage(reason, "测试连接失败，请稍后重试");
  } finally {
    state.testing = false;
  }
}

async function confirmDelete(model: ModelConfigView): Promise<void> {
  const state = uiFor(model.id);
  if (state.deleting) return;
  state.deleting = true;
  state.error = "";
  state.testStatus = "";
  state.testNote = "";
  state.testError = "";
  try {
    await deleteModelConfig(model.id);
    await reloadSettings();
    if (editingId.value === model.id) closeForm();
    pageStatus.value = `已删除模型配置「${model.name}」`;
    pageError.value = "";
  } catch (reason) {
    state.error = errorMessage(reason, "删除失败，请稍后重试");
  } finally {
    state.deleting = false;
    state.confirmDelete = false;
  }
}

async function changeAssignment(scope: ModelScope, event: Event): Promise<void> {
  const current = settings.value;
  if (!current || assignmentBusy[scope]) return;
  const select = event.target as HTMLSelectElement;
  const modelId = select.value || null;
  const previous = current.assignments[scope];
  if ((previous.model_id ?? null) === modelId) return;
  const chosen = modelId
    ? current.models.find((item) => item.id === modelId) ?? null
    : null;
  assignmentError[scope] = "";
  assignmentStatus[scope] = "";
  assignmentBusy[scope] = true;
  // 先乐观更新，保证下拉框立即显示所选模型；失败时回滚到原分配。
  settings.value = {
    ...current,
    assignments: {
      ...current.assignments,
      [scope]: {
        scope,
        model_id: chosen ? chosen.id : null,
        model_name: chosen ? chosen.name : null,
        effective: chosen ? "custom" : "official",
        effective_model: chosen ? chosen.model : current.defaults[scope],
      },
    },
  };
  try {
    const view = await updateModelAssignment(scope, modelId);
    const latest = settings.value;
    if (latest) {
      settings.value = {
        ...latest,
        assignments: { ...latest.assignments, [scope]: view },
      };
    }
    assignmentStatus[scope] = "已保存";
  } catch (reason) {
    const latest = settings.value;
    if (latest) {
      settings.value = {
        ...latest,
        assignments: { ...latest.assignments, [scope]: previous },
      };
    }
    assignmentError[scope] = errorMessage(reason, "保存用途分配失败，请稍后重试");
  } finally {
    assignmentBusy[scope] = false;
  }
}

onMounted(() => {
  void loadSettings();
});
</script>

<template>
  <section class="workspace-view model-settings-view" aria-labelledby="model-settings-title">
    <div class="workspace-title-row">
      <div>
        <h1 id="model-settings-title">模型设置</h1>
      </div>
      <div class="title-actions">
        <RouterLink class="secondary-action" to="/settings">← 返回个人设置</RouterLink>
      </div>
    </div>

    <p v-if="loading" class="model-settings__loading" role="status">正在加载模型设置…</p>
    <div v-else-if="loadError" class="model-settings__load-error">
      <p class="form-notice" role="alert">{{ loadError }}</p>
      <button class="secondary-action" type="button" @click="loadSettings">重新加载</button>
    </div>
    <template v-else-if="settings">
      <p v-if="pageStatus" class="model-settings__ok model-settings__page-status" role="status">{{ pageStatus }}</p>
      <p v-if="pageError" class="form-notice" role="alert">{{ pageError }}</p>

      <article class="model-settings-card model-assignment-card">
        <header class="model-settings-card__header">
          <h2>模型用途分配</h2>
          <p class="model-settings-card__lead">
            为题目生成与学习助手分别选择使用的模型。不选择时使用平台默认模型，切换后立即生效。
          </p>
        </header>
        <div class="model-assignment-list">
          <div v-for="scope in scopeList" :key="scope" class="model-assignment-row">
            <div class="model-assignment-row__info">
              <label :for="`model-assign-${scope}`">{{ scopeLabels[scope] }}</label>
              <p class="model-assignment-row__current">{{ assignmentSummary(scope) }}</p>
            </div>
            <div class="model-assignment-row__control">
              <select
                :id="`model-assign-${scope}`"
                :value="settings.assignments[scope].model_id ?? ''"
                :disabled="assignmentBusy[scope] || settings.models.length === 0"
                @change="changeAssignment(scope, $event)"
              >
                <option value="">
                  平台默认模型 {{ settings.defaults[scope] }}
                </option>
                <option v-for="model in settings.models" :key="model.id" :value="model.id">
                  {{ model.name }} · {{ model.model }}
                </option>
              </select>
              <span v-if="assignmentStatus[scope]" class="model-settings__ok" role="status">
                {{ assignmentStatus[scope] }}
              </span>
            </div>
            <p v-if="assignmentError[scope]" class="form-notice" role="alert">
              {{ assignmentError[scope] }}
            </p>
          </div>
        </div>
        <p v-if="settings.models.length === 0" class="helper-copy model-assignment-hint">
          还没有可选的自定义模型，添加模型配置后即可在这里分配。
        </p>
      </article>

      <article
        v-if="formOpen"
        class="model-settings-card model-config-form-card"
        aria-labelledby="model-config-form-title"
      >
        <header class="model-settings-card__header">
          <h2 id="model-config-form-title">
            {{ editingId ? "编辑模型配置" : "添加模型配置" }}
          </h2>
          <p class="model-settings-card__lead">
            {{
              editingId
                ? "API Key 留空则保持已保存的密钥；保存后会重新显示在模型列表中。"
                : "填写服务商提供的接口地址、模型名与 API Key；最多可保存 10 个模型配置。"
            }}
          </p>
        </header>
        <p v-if="formError" class="form-notice" role="alert">{{ formError }}</p>
        <form class="model-settings-form model-config-form" novalidate @submit.prevent="submitForm">
          <div class="field">
            <label for="model-config-name">名称</label>
            <input
              id="model-config-name"
              v-model="form.name"
              type="text"
              maxlength="40"
              autocomplete="off"
              placeholder="例如：DeepSeek 主力"
              :aria-invalid="formFieldError === 'name'"
              :disabled="formBusy"
            />
            <p class="field-hint">用于在列表中区分不同配置，最多 40 个字符。</p>
          </div>
          <div class="field">
            <label for="model-config-base">接口地址</label>
            <input
              id="model-config-base"
              v-model="form.api_base"
              type="text"
              inputmode="url"
              autocomplete="off"
              placeholder="https://api.example.com/v1"
              :aria-invalid="formFieldError === 'api_base'"
              :disabled="formBusy"
            />
            <p class="field-hint">
              仅支持 HTTPS 公网地址，不能包含账号、查询参数或片段。
            </p>
          </div>
          <div class="field">
            <label for="model-config-model">模型名</label>
            <input
              id="model-config-model"
              v-model="form.model"
              type="text"
              autocomplete="off"
              placeholder="服务商模型名"
              :aria-invalid="formFieldError === 'model'"
              :disabled="formBusy"
            />
          </div>
          <div class="field">
            <label for="model-config-key">API Key</label>
            <div class="model-key-input">
              <input
                id="model-config-key"
                v-model="form.api_key"
                :type="showKey ? 'text' : 'password'"
                autocomplete="new-password"
                :placeholder="
                  editingModel?.api_key_configured ? '留空保持已保存密钥' : '请输入 API Key'
                "
                :aria-invalid="formFieldError === 'api_key'"
                :disabled="formBusy"
              />
              <button
                class="model-key-toggle"
                type="button"
                :aria-label="showKey ? '隐藏密钥' : '显示密钥'"
                :aria-pressed="showKey"
                :disabled="formBusy"
                @click="showKey = !showKey"
              >
                <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <path d="M2.8 12S6.2 5.8 12 5.8 21.2 12 21.2 12 17.8 18.2 12 18.2 2.8 12 2.8 12z" />
                  <circle cx="12" cy="12" r="2.8" />
                  <path v-if="!showKey" d="m4.5 4.5 15 15" />
                </svg>
              </button>
            </div>
            <p class="field-hint">密钥保存后不再回显。</p>
          </div>
          <div class="model-settings-form__actions">
            <button class="primary-action" type="submit" :disabled="formBusy">
              {{ formBusy ? "正在保存…" : editingId ? "保存修改" : "保存模型" }}
            </button>
            <button class="text-button" type="button" :disabled="formBusy" @click="closeForm">
              取消
            </button>
          </div>
        </form>
      </article>

      <article class="model-settings-card model-library-card" aria-labelledby="model-library-title">
        <header class="model-library-card__head">
          <div>
            <h2 id="model-library-title">我的模型</h2>
            <p class="model-settings-card__lead">
              接入你自己的 API Key，最多保存 {{ settings.limit }} 个模型配置；密钥只写不回显。
            </p>
          </div>
          <div class="model-library-card__head-actions">
            <span class="model-library-count">{{ settings.models.length }} / {{ settings.limit }}</span>
            <button
              class="primary-action"
              type="button"
              :disabled="!canAdd || formOpen"
              @click="startCreate"
            >
              添加模型
            </button>
          </div>
        </header>
        <p v-if="!canAdd" class="helper-copy model-library-limit">
          已达到 {{ settings.limit }} 个模型配置上限，删除不再使用的配置后可继续添加。
        </p>

        <div v-if="settings.models.length === 0" class="model-library-empty">
          <p class="model-library-empty__title">还没有添加模型配置</p>
          <p class="helper-copy">
            点击右上角「添加模型」接入你的 API Key，然后在上方为题目生成或学习助手分配模型。
          </p>
        </div>
        <div v-else class="model-config-list">
          <article
            v-for="model in settings.models"
            :key="model.id"
            class="model-config-card"
            :data-model-id="model.id"
          >
            <header class="model-config-card__header">
              <div class="model-config-card__title">
                <h3>{{ model.name }}</h3>
                <div v-if="assignedScopes(model.id).length > 0" class="model-config-card__tags">
                  <span
                    v-for="label in assignedScopes(model.id)"
                    :key="label"
                    class="model-config-tag"
                  >
                    {{ label }}
                  </span>
                </div>
              </div>
              <p class="model-config-card__model">{{ model.model }}</p>
            </header>
            <dl class="model-config-card__meta">
              <div>
                <dt>接口地址</dt>
                <dd>{{ model.api_base }}</dd>
              </div>
              <div>
                <dt>API Key</dt>
                <dd>已保存（不回显）</dd>
              </div>
              <div>
                <dt>最近测试</dt>
                <dd>{{ formatDateTime(model.last_tested_at) }}</dd>
              </div>
            </dl>

            <p v-if="uiFor(model.id).error" class="form-notice" role="alert">
              {{ uiFor(model.id).error }}
            </p>
            <p v-if="uiFor(model.id).testStatus" class="model-settings__ok" role="status">
              {{ uiFor(model.id).testStatus }}
            </p>
            <p v-if="uiFor(model.id).testNote" class="field-hint">
              {{ uiFor(model.id).testNote }}
            </p>
            <p v-if="uiFor(model.id).testError" class="form-notice" role="alert">
              {{ uiFor(model.id).testError }}
            </p>

            <div class="model-config-card__actions">
              <button
                class="secondary-action"
                type="button"
                :disabled="uiFor(model.id).testing || uiFor(model.id).deleting"
                @click="testConnection(model)"
              >
                {{ uiFor(model.id).testing ? "正在测试…" : "测试连接" }}
              </button>
              <button
                class="text-button"
                type="button"
                :disabled="uiFor(model.id).testing || uiFor(model.id).deleting"
                @click="startEdit(model)"
              >
                编辑
              </button>
              <button
                class="text-button model-config-delete"
                type="button"
                :disabled="uiFor(model.id).testing || uiFor(model.id).deleting"
                @click="uiFor(model.id).confirmDelete = true"
              >
                删除
              </button>
            </div>

            <div
              v-if="uiFor(model.id).confirmDelete"
              class="model-config-confirm"
              role="group"
              aria-label="确认删除模型配置"
            >
              <span>确认删除「{{ model.name }}」？使用它的用途会恢复平台默认模型。</span>
              <button
                class="secondary-action model-config-danger"
                type="button"
                :disabled="uiFor(model.id).deleting"
                @click="confirmDelete(model)"
              >
                {{ uiFor(model.id).deleting ? "正在删除…" : "确认删除" }}
              </button>
              <button
                class="text-button"
                type="button"
                :disabled="uiFor(model.id).deleting"
                @click="uiFor(model.id).confirmDelete = false"
              >
                取消
              </button>
            </div>
          </article>
        </div>
      </article>
    </template>
  </section>
</template>
