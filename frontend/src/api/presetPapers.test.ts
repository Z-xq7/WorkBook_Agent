import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiClient } from "./http";
import {
  copyAdminPresetPaper,
  createAdminPresetPaper,
  deleteAdminPresetPaper,
  getAdminPresetPaper,
  getPresetPaper,
  listAdminPresetPapers,
  listAdminQuestions,
  listPresetPapers,
  offlineAdminPresetPaper,
  publishAdminPresetPaper,
  startPresetPaper,
  updateAdminPresetPaper,
  validateAdminPresetPaper,
  type PresetPaperDetail,
  type PresetPaperSaveRequest,
  type PresetPaperStartResult,
} from "./presetPapers";

vi.mock("./http", async (importOriginal) => {
  const original = await importOriginal<typeof import("./http")>();
  return {
    ...original,
    apiClient: { request: vi.fn() },
  };
});

const detail: PresetPaperDetail = {
  id: "paper-1",
  subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
  title: "循环结构专项",
  kind: "kp_drill",
  intro: "覆盖循环基础",
  target_count: 5,
  est_minutes: 10,
  difficulty_ratio: { basic: 100, intermediate: 0, advanced: 0 },
  dominant_difficulty: "basic",
  sort_no: 0,
  attempt_count: 0,
  completed: false,
  latest_attempt: null,
  latest_score: null,
  active_exercise_id: null,
  items: [],
  scope: {
    chapter: null,
    knowledge_points: [{ id: "kp-1", code: "loops.for", name: "for 循环" }],
  },
  replaced_count: 0,
  last_validated_at: null,
};

describe("预置练习册接口", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(apiClient.request).mockResolvedValue({});
  });

  it("书架列表只携带有效查询参数", async () => {
    await listPresetPapers({
      subject_id: "subject-1",
      kind: "kp_drill",
      difficulty: "basic",
      search: "循环",
      page: 2,
      size: 12,
    });

    const path = vi.mocked(apiClient.request).mock.calls[0]?.[0] as string;
    expect(path.startsWith("/preset-papers?")).toBe(true);
    const query = new URLSearchParams(path.split("?")[1]);
    expect(query.get("subject_id")).toBe("subject-1");
    expect(query.get("kind")).toBe("kp_drill");
    expect(query.get("difficulty")).toBe("basic");
    expect(query.get("search")).toBe("循环");
    expect(query.get("page")).toBe("2");
    expect(query.get("size")).toBe("12");
    expect(vi.mocked(apiClient.request).mock.calls[0]?.[1]).toBeUndefined();
  });

  it("书架列表省略空筛选条件", async () => {
    await listPresetPapers({ kind: "", difficulty: "", search: "", page: 1 });

    expect(apiClient.request).toHaveBeenCalledWith("/preset-papers?page=1");
  });

  it("详情请求使用卷 ID 路径", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(detail);

    const result = await getPresetPaper("paper-1");

    expect(apiClient.request).toHaveBeenCalledWith("/preset-papers/paper-1");
    expect(result.title).toBe("循环结构专项");
  });

  it("开练携带幂等键与追加题量", async () => {
    const response: PresetPaperStartResult = {
      exercise_id: "exercise-1",
      source: "preset_paper",
      mode: "hybrid",
      item_count: 10,
      append_requested: 5,
      appended_count: 5,
      replaced_count: 0,
      offline_mode: true,
    };
    vi.mocked(apiClient.request).mockResolvedValue(response);

    const result = await startPresetPaper("paper-1", 5, "preset-key-000001");

    expect(apiClient.request).toHaveBeenCalledWith(
      "/preset-papers/paper-1/start",
      {
        method: "POST",
        headers: { "Idempotency-Key": "preset-key-000001" },
        body: { append_weak_count: 5 },
      },
    );
    expect(result.exercise_id).toBe("exercise-1");
  });

  it("管理列表拼接课程/卷种/状态/搜索与分页参数", async () => {
    await listAdminPresetPapers({
      subject_id: "subject-1",
      kind: "mock",
      status: "published",
      search: "期末",
      page: 1,
      size: 20,
    });

    const path = vi.mocked(apiClient.request).mock.calls[0]?.[0] as string;
    expect(path.startsWith("/admin/preset-papers?")).toBe(true);
    const query = new URLSearchParams(path.split("?")[1]);
    expect(query.get("subject_id")).toBe("subject-1");
    expect(query.get("kind")).toBe("mock");
    expect(query.get("status")).toBe("published");
    expect(query.get("search")).toBe("期末");
    expect(query.get("page")).toBe("1");
    expect(query.get("size")).toBe("20");
  });

  it("管理详情请求使用管理端路径", async () => {
    await getAdminPresetPaper("paper-1");

    expect(apiClient.request).toHaveBeenCalledWith("/admin/preset-papers/paper-1");
  });

  it("创建草稿提交完整配置", async () => {
    const payload: PresetPaperSaveRequest = {
      title: "循环结构专项",
      subject_id: "subject-1",
      kind: "kp_drill",
      intro: "覆盖循环基础",
      target_count: 5,
      question_type: null,
      chapter_id: null,
      knowledge_point_ids: ["kp-1"],
      difficulty_ratio: { basic: 100, intermediate: 0, advanced: 0 },
      est_minutes: 10,
      sort_no: 0,
      items: [{ question_id: "question-1" }],
    };

    await createAdminPresetPaper(payload);

    expect(apiClient.request).toHaveBeenCalledWith("/admin/preset-papers", {
      method: "POST",
      body: payload,
    });
  });

  it("更新草稿携带期望版本与完整配置", async () => {
    const payload = {
      title: "循环结构专项",
      subject_id: "subject-1",
      kind: "kp_drill" as const,
      knowledge_point_ids: ["kp-1"],
      difficulty_ratio: { basic: 100, intermediate: 0, advanced: 0 },
      items: [{ question_id: "question-2" }, { question_id: "question-1" }],
      expected_version: 3,
    };

    await updateAdminPresetPaper("paper-1", payload);

    expect(apiClient.request).toHaveBeenCalledWith("/admin/preset-papers/paper-1", {
      method: "PUT",
      body: payload,
    });
  });

  it("删除预置卷返回空结果", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(undefined);

    await expect(deleteAdminPresetPaper("paper-1")).resolves.toBeUndefined();
    expect(apiClient.request).toHaveBeenCalledWith("/admin/preset-papers/paper-1", {
      method: "DELETE",
    });
  });

  it("复制预置卷可省略标题或指定新标题", async () => {
    await copyAdminPresetPaper("paper-1");
    expect(apiClient.request).toHaveBeenNthCalledWith(
      1,
      "/admin/preset-papers/paper-1/copy",
      { method: "POST", body: {} },
    );

    await copyAdminPresetPaper("paper-1", "循环结构专项（副本）");
    expect(apiClient.request).toHaveBeenNthCalledWith(
      2,
      "/admin/preset-papers/paper-1/copy",
      { method: "POST", body: { title: "循环结构专项（副本）" } },
    );
  });

  it("上架与下架携带期望版本", async () => {
    await publishAdminPresetPaper("paper-1", 2);
    expect(apiClient.request).toHaveBeenNthCalledWith(
      1,
      "/admin/preset-papers/paper-1/publish",
      { method: "POST", body: { expected_version: 2 } },
    );

    await offlineAdminPresetPaper("paper-1", 3);
    expect(apiClient.request).toHaveBeenNthCalledWith(
      2,
      "/admin/preset-papers/paper-1/offline",
      { method: "POST", body: { expected_version: 3 } },
    );
  });

  it("校验请求不携带请求体", async () => {
    await validateAdminPresetPaper("paper-1");

    expect(apiClient.request).toHaveBeenCalledWith(
      "/admin/preset-papers/paper-1/validate",
      { method: "POST" },
    );
  });

  it("候选题查询拼接筛选条件并省略空值", async () => {
    await listAdminQuestions({
      subject_id: "subject-1",
      knowledge_point_id: "kp-1",
      question_type: "single_choice",
      difficulty: "basic",
      search: "循环",
      page: 1,
      size: 20,
    });

    const path = vi.mocked(apiClient.request).mock.calls[0]?.[0] as string;
    expect(path.startsWith("/admin/questions?")).toBe(true);
    const query = new URLSearchParams(path.split("?")[1]);
    expect(query.get("subject_id")).toBe("subject-1");
    expect(query.get("knowledge_point_id")).toBe("kp-1");
    expect(query.get("question_type")).toBe("single_choice");
    expect(query.get("difficulty")).toBe("basic");
    expect(query.get("search")).toBe("循环");
    expect(query.get("page")).toBe("1");
    expect(query.get("size")).toBe("20");

    await listAdminQuestions({
      subject_id: "subject-1",
      knowledge_point_id: "",
      question_type: "",
      difficulty: "",
      search: "",
    });
    expect(apiClient.request).toHaveBeenLastCalledWith("/admin/questions?subject_id=subject-1");
  });
});
