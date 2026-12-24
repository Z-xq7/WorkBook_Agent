import { afterEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "./http";
import {
  clearModelSetting,
  getModelSettings,
  saveModelSetting,
  testModelSetting,
} from "./modelSettings";

describe("model settings api", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("calls the expected endpoints, methods and payloads", async () => {
    const request = vi.spyOn(apiClient, "request").mockResolvedValue({} as never);

    await getModelSettings();
    expect(request).toHaveBeenLastCalledWith("/me/model-settings");

    await saveModelSetting("assistant", {
      enabled: true,
      api_base: "https://api.example.com/v1",
      model: "my-model",
      api_key: "sk-key",
    });
    expect(request).toHaveBeenLastCalledWith("/me/model-settings/assistant", {
      method: "PUT",
      body: {
        enabled: true,
        api_base: "https://api.example.com/v1",
        model: "my-model",
        api_key: "sk-key",
      },
    });

    await clearModelSetting("generation");
    expect(request).toHaveBeenLastCalledWith("/me/model-settings/generation", {
      method: "DELETE",
    });

    await testModelSetting("generation");
    expect(request).toHaveBeenLastCalledWith("/me/model-settings/generation/test", {
      method: "POST",
    });
  });
});
