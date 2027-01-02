import { apiClient } from "./http";

export type ModelScope = "generation" | "assistant";
export type ModelSource = "official" | "custom";

export interface ModelConfigView {
  id: string;
  name: string;
  api_base: string;
  model: string;
  api_key_configured: boolean;
  last_tested_at: string | null;
  updated_at: string | null;
}

export interface ModelAssignmentView {
  scope: ModelScope;
  model_id: string | null;
  model_name: string | null;
  effective: ModelSource;
  effective_model: string;
}

export interface ModelSettingsResponse {
  models: ModelConfigView[];
  limit: number;
  defaults: Record<ModelScope, string>;
  assignments: Record<ModelScope, ModelAssignmentView>;
}

export interface ModelConfigCreatePayload {
  name: string;
  api_base: string;
  model: string;
  api_key: string;
}

export interface ModelConfigUpdatePayload {
  name?: string;
  api_base?: string;
  model?: string;
  api_key?: string;
}

export interface ModelTestResult {
  ok: boolean;
  message: string;
  model?: string;
  latency_ms?: number;
}

export async function getModelSettings(): Promise<ModelSettingsResponse> {
  return apiClient.request<ModelSettingsResponse>("/me/models");
}

export async function createModelConfig(
  payload: ModelConfigCreatePayload,
): Promise<ModelConfigView> {
  return apiClient.request<ModelConfigView>("/me/models", {
    method: "POST",
    body: payload,
  });
}

export async function updateModelConfig(
  modelId: string,
  payload: ModelConfigUpdatePayload,
): Promise<ModelConfigView> {
  return apiClient.request<ModelConfigView>(`/me/models/${modelId}`, {
    method: "PUT",
    body: payload,
  });
}

export async function deleteModelConfig(modelId: string): Promise<void> {
  await apiClient.request<void>(`/me/models/${modelId}`, {
    method: "DELETE",
  });
}

export async function testModelConfig(modelId: string): Promise<ModelTestResult> {
  return apiClient.request<ModelTestResult>(`/me/models/${modelId}/test`, {
    method: "POST",
  });
}

export async function updateModelAssignment(
  scope: ModelScope,
  modelId: string | null,
): Promise<ModelAssignmentView> {
  return apiClient.request<ModelAssignmentView>(`/me/model-assignments/${scope}`, {
    method: "PUT",
    body: { model_id: modelId },
  });
}
