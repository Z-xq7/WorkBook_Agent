import { afterEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "./http";
import {
  createModelConfig,
  deleteModelConfig,
  getModelSettings,
  testModelConfig,
  updateModelAssignment,
  updateModelConfig,
} from "./modelSettings";

describe("model settings api", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("calls the expected endpoints, methods and payloads", async () => {
    const request = vi.spyOn(apiClient, "request").mockResolvedValue({} as never);

    await getModelSettings();
    expect(request).toHaveBeenLastCalledWith("/me/models");

    await createModelConfig({
      name: "主力模型",
      api_base: "https://api.example.com/v1",
      model: "my-model",
      api_key: "sk-key",
    });
    expect(request).toHaveBeenLastCalledWith("/me/models", {
      method: "POST",
      body: {
        name: "主力模型",
        api_base: "https://api.example.com/v1",
        model: "my-model",
        api_key: "sk-key",
      },
    });

    await updateModelConfig("model-1", {
      name: "备用模型",
      api_base: "https://api.example.com/v2",
      model: "my-model-2",
      api_key: "sk-key-2",
    });
    expect(request).toHaveBeenLastCalledWith("/me/models/model-1", {
      method: "PUT",
      body: {
        name: "备用模型",
        api_base: "https://api.example.com/v2",
        model: "my-model-2",
        api_key: "sk-key-2",
      },
    });

    await deleteModelConfig("model-1");
    expect(request).toHaveBeenLastCalledWith("/me/models/model-1", {
      method: "DELETE",
    });

    await testModelConfig("model-1");
    expect(request).toHaveBeenLastCalledWith("/me/models/model-1/test", {
      method: "POST",
    });

    await updateModelAssignment("generation", "model-1");
    expect(request).toHaveBeenLastCalledWith("/me/model-assignments/generation", {
      method: "PUT",
      body: { model_id: "model-1" },
    });

    await updateModelAssignment("assistant", null);
    expect(request).toHaveBeenLastCalledWith("/me/model-assignments/assistant", {
      method: "PUT",
      body: { model_id: null },
    });
  });
});
