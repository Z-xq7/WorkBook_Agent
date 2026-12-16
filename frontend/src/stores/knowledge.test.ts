import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as knowledgeApi from "@/api/knowledge";
import type { KnowledgeTree, Subject } from "@/api/knowledge";
import { useKnowledgeStore } from "./knowledge";


vi.mock("@/api/knowledge", async (importOriginal) => {
  const original = await importOriginal<typeof import("@/api/knowledge")>();
  return {
    ...original,
    listTree: vi.fn(),
    listAudit: vi.fn(),
    createSubject: vi.fn(),
  };
});

const subject: Subject = {
  id: "subject-1",
  code: "python",
  name: "Python 程序设计",
  description: null,
  sort_order: 0,
  is_active: true,
  chapters: [],
};


describe("knowledge store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    vi.resetAllMocks();
    vi.mocked(knowledgeApi.listAudit).mockResolvedValue({ items: [] });
  });

  it("loads authoritative tree and audit data", async () => {
    const tree: KnowledgeTree = { subjects: [subject], relations: [] };
    vi.mocked(knowledgeApi.listTree).mockResolvedValue(tree);
    const store = useKnowledgeStore();

    await store.load();

    expect(store.tree).toEqual(tree);
    expect(store.currentSubjectId).toBe(subject.id);
    expect(store.loading).toBe(false);
  });

  it("reloads server state after a mutation instead of changing stale local objects", async () => {
    const refreshed = { ...subject, name: "服务端最新名称" };
    vi.mocked(knowledgeApi.listTree)
      .mockResolvedValueOnce({ subjects: [], relations: [] })
      .mockResolvedValueOnce({ subjects: [refreshed], relations: [] });
    vi.mocked(knowledgeApi.createSubject).mockResolvedValue(subject);
    const store = useKnowledgeStore();
    await store.load();

    await store.createSubject({
      code: "python",
      name: "Python 程序设计",
      sort_order: 0,
    });

    expect(knowledgeApi.listTree).toHaveBeenCalledTimes(2);
    expect(store.currentSubject?.name).toBe("服务端最新名称");
    expect(store.currentSubjectId).toBe(subject.id);
  });

  it("ignores an older tree response that finishes after a newer load", async () => {
    let resolveFirst:
      | ((value: { subjects: Subject[]; relations: [] }) => void)
      | undefined;
    const first = new Promise<{ subjects: Subject[]; relations: [] }>(
      (resolve) => {
        resolveFirst = resolve;
      },
    );
    vi.mocked(knowledgeApi.listTree)
      .mockReturnValueOnce(first)
      .mockResolvedValueOnce({ subjects: [subject], relations: [] });
    const store = useKnowledgeStore();

    const older = store.load();
    await store.load();
    expect(store.currentSubjectId).toBe(subject.id);
    resolveFirst?.({ subjects: [], relations: [] });
    await older;

    expect(store.currentSubjectId).toBe(subject.id);
  });
});
