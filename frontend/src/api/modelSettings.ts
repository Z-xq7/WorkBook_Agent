import { apiClient } from "./http";

export type ModelScope = "generation" | "assistant";
export type ModelSource = "official" | "custom";

export interface ModelSettingView {
  scope: ModelScope;
  enabled: boolean;
  api_base: string | null;
  model: string | null;
  api_key_configured: boolean;
  last_tested_at: string | null;
  updated_at: string | null;
  effective: ModelSource;
  effective_model: string;
}

export interface ModelSettingsResponse {
  scopes: Record<ModelScope, ModelSettingView>;
}

export interface ModelSettingUpdatePayload {
  enabled: boolean;
  api_base?: string | null;
  model?: string | null;
  api_key?: string | null;
}

export interface ModelTestResult {
  ok: boolean;
  message: string;
  model?: string;
  latency_ms?: number;
}

export async function getModelSettings(): Promise<ModelSettingsResponse> {
  return apiClient.request<ModelSettingsResponse>("/me/model-settings");
}

export async function saveModelSetting(
  scope: ModelScope,
  payload: ModelSettingUpdatePayload,
): Promise<ModelSettingView> {
  return apiClient.request<ModelSettingView>(
    `/me/model-settings/${scope}`,
    {
      method: "PUT",
      body: payload,
    },
  );
}

export async function clearModelSetting(scope: ModelScope): Promise<void> {
  await apiClient.request<void>(`/me/model-settings/${scope}`, {
    method: "DELETE",
  });
}

export async function testModelSetting(
  scope: ModelScope,
): Promise<ModelTestResult> {
  return apiClient.request<ModelTestResult>(
    `/me/model-settings/${scope}/test`,
    { method: "POST" },
  );
}
