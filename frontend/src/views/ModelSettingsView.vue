<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";

import { ApiError } from "@/api/http";
import {
  clearModelSetting,
  getModelSettings,
  saveModelSetting,
  testModelSetting,
  type ModelScope,
  type ModelSettingView,
  type ModelSettingsResponse,
} from "@/api/modelSettings";

type FieldKey = "" | "api_base" | "model" | "api_key";

interface ScopeForm {
  enabled: boolean;
  api_base: string;
  model: string;
  api_key: string;
}

interface ScopeUi {
  saving: boolean;
  testing: boolean;
  clearing: boolean;
  clearConfirm: boolean;
  error: string;
  fieldError: FieldKey;
  status: string;
  testStatus: string;
  testNote: string;
  testError: string;
}

function emptyForm(): ScopeForm {
  return { enabled: false, api_base: "", model: "", api_key: "" };
}

function emptyUi(): ScopeUi {
  return {
    saving: false,
    testing: false,
    clearing: false,
    clearConfirm: false,
    error: "",
    fieldError: "",
    status: "",
    testStatus: "",
    testNote: "",
    testError: "",
  };
}

const scopeList: ModelScope[] = ["generation", "assistant"];
const loading = ref(true);
const loadError = ref("");
const scopes = ref<Record<ModelScope, ModelSettingView> | null>(null);
const forms = reactive<Record<ModelScope, ScopeForm>>({
  generation: emptyForm(),
  assistant: emptyForm(),
});
const ui = reactive<Record<ModelScope, ScopeUi>>({
  generation: emptyUi(),
  assistant: emptyUi(),
});
const showKey = reactive<Record<ModelScope, boolean>>({
  generation: false,
  assistant: false,
});

function errorMessage(reason: unknown, fallback: string): string {
  return reason instanceof ApiError && reason.message ? reason.message : fallback;
}

function fieldFromMessage(message: string): FieldKey {
  if (/API Key|密钥/i.test(message)) return "api_key";
  if (/接口地址|HTTPS|域名|IP 地址/.test(message)) return "api_base";
  if (/模型名/.test(message)) return "model";
  return "";
}

function syncForm(scope: ModelScope, view: ModelSettingView): void {
  forms[scope] = {
    enabled: view.enabled,
    api_base: view.api_base ?? "",
    model: view.model ?? "",
    api_key: "",
  };
}

function clearMessages(scope: ModelScope): void {
  const state = ui[scope];
  state.error = "";
  state.fieldError = "";
  state.status = "";
  state.testStatus = "";
  state.testNote = "";
  state.testError = "";
}

function summary(view: ModelSettingView): string {
  return view.effective === "custom"
    ? `自定义模型 ${view.effective_model}`
    : `平台默认模型 ${view.effective_model}`;
}

function keyHint(view: ModelSettingView): string {
  return view.api_key_configured ? "已配置密钥（不显示）" : "尚未配置密钥";
}

function keyPlaceholder(view: ModelSettingView): string {
  return view.api_key_configured ? "留空保持已保存密钥" : "请输入 API Key";
}

async function loadSettings(): Promise<void> {
  loading.value = true;
  loadError.value = "";
  try {
    const response: ModelSettingsResponse = await getModelSettings();
    scopes.value = response.scopes;
    for (const scope of scopeList) {
      syncForm(scope, response.scopes[scope]);
      clearMessages(scope);
      ui[scope].clearConfirm = false;
    }
  } catch (reason) {
    loadError.value = errorMessage(reason, "模型设置加载失败");
  } finally {
    loading.value = false;
  }
}

async function save(scope: ModelScope): Promise<void> {
  const state = ui[scope];
  if (state.saving || state.testing || state.clearing) {
    return;
  }
  state.saving = true;
  clearMessages(scope);
  state.clearConfirm = false;
  const form = forms[scope];
  try {
    const view = await saveModelSetting(scope, {
      enabled: form.enabled,
      api_base: form.api_base.trim() || null,
      model: form.model.trim() || null,
      api_key: form.api_key.trim() || null,
    });
    if (scopes.value) {
      scopes.value = { ...scopes.value, [scope]: view };
    }
    syncForm(scope, view);
    state.status = "已保存";
  } catch (reason) {
    const message = errorMessage(reason, "保存失败，请稍后重试");
    state.error = message;
    state.fieldError = fieldFromMessage(message);
  } finally {
    state.saving = false;
  }
}

async function testConnection(scope: ModelScope): Promise<void> {
  const state = ui[scope];
  if (state.testing || state.saving || state.clearing) {
    return;
  }
  state.testing = true;
  state.testStatus = "";
  state.testNote = "";
  state.testError = "";
  try {
    const result = await testModelSetting(scope);
    if (result.ok) {
      const model = result.model ?? scopes.value?.[scope]?.model ?? forms[scope].model;
      const latency = result.latency_ms ?? 0;
      state.testStatus = `连接成功（模型 ${model}，${latency} 毫秒）`;
      if (result.message && result.message !== "连接成功") {
        state.testNote = result.message;
      }
    } else {
      state.testError = result.message || "连接测试失败，请检查配置后重试";
    }
  } catch (reason) {
    state.testError = errorMessage(reason, "测试连接失败，请稍后重试");
  } finally {
    state.testing = false;
  }
}

async function confirmClear(scope: ModelScope): Promise<void> {
  const state = ui[scope];
  if (state.clearing) {
    return;
  }
  state.clearing = true;
  clearMessages(scope);
  try {
    await clearModelSetting(scope);
    const response = await getModelSettings();
    scopes.value = response.scopes;
    syncForm(scope, response.scopes[scope]);
    state.clearConfirm = false;
    state.status = "已清除配置，已恢复平台默认模型";
  } catch (reason) {
    state.error = errorMessage(reason, "清除配置失败，请稍后重试");
  } finally {
    state.clearing = false;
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
        <p class="workspace-lead">
          为题目生成与 AI 助手分别选择平台默认模型，或使用你自己的 OpenAI 兼容接口。
        </p>
      </div>
      <div class="title-actions">
        <RouterLink class="secondary-action" to="/settings">← 返回个人设置</RouterLink>
        <RouterLink class="secondary-action" to="/assistant">返回 AI 助手</RouterLink>
        <RouterLink class="primary-link" to="/generate">前往智能出题</RouterLink>
      </div>
    </div>

    <p v-if="loading" class="model-settings__loading" role="status">正在加载模型设置…</p>
    <div v-else-if="loadError" class="model-settings__load-error">
      <p class="form-notice" role="alert">{{ loadError }}</p>
      <button class="secondary-action" type="button" @click="loadSettings">重新加载</button>
    </div>
    <template v-else-if="scopes">
      <section class="model-overview" aria-label="当前生效模型">
        <div class="model-overview__item">
          <span class="model-overview__label">当前生效 · 题目生成</span>
          <strong>{{ summary(scopes.generation) }}</strong>
          <span class="model-overview__status" :class="{ 'model-overview__status--custom': scopes.generation.effective === 'custom' }">
            {{ scopes.generation.effective === "custom" ? "已启用" : "平台默认" }}
          </span>
        </div>
        <div class="model-overview__item">
          <span class="model-overview__label">当前生效 · AI 助手</span>
          <strong>{{ summary(scopes.assistant) }}</strong>
          <span class="model-overview__status" :class="{ 'model-overview__status--custom': scopes.assistant.effective === 'custom' }">
            {{ scopes.assistant.effective === "custom" ? "已启用" : "平台默认" }}
          </span>
        </div>
      </section>

      <div class="model-settings-grid">
        <article
          v-for="scope in scopeList"
          :key="scope"
          class="model-settings-card"
          :aria-labelledby="`model-card-title-${scope}`"
        >
          <header class="model-settings-card__header">
            <span class="section-label">{{ scope === "generation" ? "题目生成" : "AI 助手" }}</span>
            <h2 :id="`model-card-title-${scope}`">
              {{ scope === "generation" ? "题目生成模型" : "AI 助手模型" }}
            </h2>
            <p>
              {{
                scope === "generation"
                  ? "用于智能出题与错题变式的生成、校验与质量评分。"
                  : "用于 AI 学习助手的对话、工具调用与题目讲解。"
              }}
            </p>
          </header>

          <p class="model-settings-card__current">
            <span class="model-settings-card__current-label">当前模型</span>
            <span
              class="tag"
              :class="scopes[scope].effective === 'custom' ? 'indigo' : ''"
            >{{ summary(scopes[scope]) }}</span>
          </p>

          <p v-if="ui[scope].error" class="form-notice" role="alert">{{ ui[scope].error }}</p>
          <p v-if="ui[scope].status" class="model-settings__ok" role="status">
            {{ ui[scope].status }}
          </p>
          <p v-if="ui[scope].testStatus" class="model-settings__ok" role="status">
            {{ ui[scope].testStatus }}
          </p>
          <p v-if="ui[scope].testNote" class="field-hint">{{ ui[scope].testNote }}</p>
          <p v-if="ui[scope].testError" class="form-notice" role="alert">
            {{ ui[scope].testError }}
          </p>

          <form class="model-settings-form" @submit.prevent="save(scope)">
            <label class="model-switch" :for="`model-enabled-${scope}`">
              <input
                :id="`model-enabled-${scope}`"
                v-model="forms[scope].enabled"
                type="checkbox"
                :disabled="ui[scope].saving || ui[scope].clearing"
              />
              <span>使用自定义模型（取消勾选恢复平台默认模型）</span>
            </label>

            <div class="field">
              <label :for="`model-base-${scope}`">接口地址</label>
              <input
                :id="`model-base-${scope}`"
                v-model="forms[scope].api_base"
                type="text"
                inputmode="url"
                autocomplete="off"
                placeholder="https://api.example.com/v1"
                :aria-invalid="ui[scope].fieldError === 'api_base'"
                :disabled="ui[scope].saving || ui[scope].clearing"
              />
              <p class="field-hint">
                仅支持 HTTPS 公网地址，不能包含用户名、密码、查询参数或片段。
              </p>
            </div>

            <div class="field">
              <label :for="`model-name-${scope}`">模型名</label>
              <input
                :id="`model-name-${scope}`"
                v-model="forms[scope].model"
                type="text"
                autocomplete="off"
                placeholder="deepseek-chat 或服务商模型名"
                :aria-invalid="ui[scope].fieldError === 'model'"
                :disabled="ui[scope].saving || ui[scope].clearing"
              />
            </div>

            <div class="field">
              <label :for="`model-key-${scope}`">API Key</label>
              <div class="model-key-input">
                <input
                  :id="`model-key-${scope}`"
                  v-model="forms[scope].api_key"
                  :type="showKey[scope] ? 'text' : 'password'"
                  autocomplete="new-password"
                  :placeholder="keyPlaceholder(scopes[scope])"
                  :aria-invalid="ui[scope].fieldError === 'api_key'"
                  :disabled="ui[scope].saving || ui[scope].clearing"
                />
                <button
                  class="model-key-toggle"
                  type="button"
                  :aria-label="showKey[scope] ? '隐藏密钥' : '显示密钥'"
                  :aria-pressed="showKey[scope]"
                  :disabled="ui[scope].saving || ui[scope].clearing"
                  @click="showKey[scope] = !showKey[scope]"
                >
                  <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M2.8 12S6.2 5.8 12 5.8 21.2 12 21.2 12 17.8 18.2 12 18.2 2.8 12 2.8 12z" />
                    <circle cx="12" cy="12" r="2.8" />
                    <path v-if="!showKey[scope]" d="m4.5 4.5 15 15" />
                  </svg>
                </button>
              </div>
              <p class="field-hint">
                {{ keyHint(scopes[scope]) }}。密钥仅加密保存在服务端，不向页面回显。
              </p>
            </div>

            <div class="model-settings-form__actions">
              <button
                class="primary-action"
                type="submit"
                :disabled="ui[scope].saving || ui[scope].testing || ui[scope].clearing"
              >
                {{ ui[scope].saving ? "正在保存…" : "保存" }}
              </button>
              <button
                class="secondary-action"
                type="button"
                :disabled="ui[scope].testing || ui[scope].saving || ui[scope].clearing"
                @click="testConnection(scope)"
              >
                {{ ui[scope].testing ? "正在测试…" : "测试连接" }}
              </button>
              <button
                v-if="!ui[scope].clearConfirm"
                class="text-button model-clear-trigger"
                type="button"
                :disabled="ui[scope].saving || ui[scope].testing || ui[scope].clearing"
                @click="ui[scope].clearConfirm = true"
              >
                清除配置
              </button>
            </div>

            <div
              v-if="ui[scope].clearConfirm"
              class="model-clear-confirm"
              role="group"
              aria-label="确认清除模型配置"
            >
              <span>确认清除该作用域的模型配置并恢复平台默认模型？</span>
              <button
                class="secondary-action"
                type="button"
                :disabled="ui[scope].clearing"
                @click="confirmClear(scope)"
              >
                {{ ui[scope].clearing ? "正在清除…" : "确认清除" }}
              </button>
              <button
                class="text-button"
                type="button"
                :disabled="ui[scope].clearing"
                @click="ui[scope].clearConfirm = false"
              >
                取消
              </button>
            </div>
          </form>
        </article>
      </div>

      <section class="model-settings-note" aria-label="配置说明">
        <h2>配置说明</h2>
        <ul>
          <li>平台默认模型 deepseek-flash 由平台统一提供，无需填写接口地址与密钥。</li>
          <li>
            自定义模型仅支持兼容 OpenAI Chat Completions 的 HTTPS 接口，需支持 JSON
            输出与工具调用（AI 助手）。
          </li>
          <li>Embedding 始终使用平台固定模型，不受自定义模型配置影响。</li>
          <li>密钥保存后不再回显；需要更换时直接输入新密钥并保存。</li>
        </ul>
        <p class="field-hint">
          仅支持 HTTPS 公网地址；密钥保存后不回显。Embedding 始终使用平台固定模型。
        </p>
      </section>
    </template>
  </section>
</template>
