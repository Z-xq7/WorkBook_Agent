import { describe, expect, it } from "vitest";

import type { KnowledgeTree } from "@/api/knowledge";
import { resolvePrefillTarget } from "./generationPrefill";

const tree: KnowledgeTree = {
  subjects: [
    {
      id: "subject-1",
      code: "python",
      name: "Python 程序设计",
      description: null,
      sort_order: 0,
      is_active: true,
      chapters: [
        {
          id: "chapter-1",
          subject_id: "subject-1",
          code: "loops",
          name: "循环结构",
          description: null,
          sort_order: 0,
          is_active: true,
          knowledge_points: [
            {
              id: "point-1",
              subject_id: "subject-1",
              chapter_id: "chapter-1",
              code: "loops.for",
              name: "for 循环",
              description: null,
              reference_difficulty: "basic",
              bloom_levels: ["understand"],
              sort_order: 0,
              is_active: true,
            },
            {
              id: "point-inactive",
              subject_id: "subject-1",
              chapter_id: "chapter-1",
              code: "loops.old",
              name: "停用考点",
              description: null,
              reference_difficulty: "basic",
              bloom_levels: ["understand"],
              sort_order: 1,
              is_active: false,
            },
          ],
        },
      ],
    },
    {
      id: "subject-2",
      code: "data",
      name: "数据结构",
      description: null,
      sort_order: 1,
      is_active: true,
      chapters: [
        {
          id: "chapter-2",
          subject_id: "subject-2",
          code: "list",
          name: "线性表",
          description: null,
          sort_order: 0,
          is_active: true,
          knowledge_points: [
            {
              id: "point-2",
              subject_id: "subject-2",
              chapter_id: "chapter-2",
              code: "list.seq",
              name: "顺序表",
              description: null,
              reference_difficulty: "basic",
              bloom_levels: ["understand"],
              sort_order: 0,
              is_active: true,
            },
          ],
        },
      ],
    },
  ],
  relations: [],
};

describe("resolvePrefillTarget", () => {
  it("根据考点 ID 返回所属课程与章节", () => {
    expect(resolvePrefillTarget(tree, "point-2")).toEqual({
      subjectId: "subject-2",
      pointId: "point-2",
      chapterId: "chapter-2",
    });
  });

  it("空值、未知考点与停用考点不预填", () => {
    expect(resolvePrefillTarget(tree, null)).toBeNull();
    expect(resolvePrefillTarget(tree, "")).toBeNull();
    expect(resolvePrefillTarget(tree, "missing")).toBeNull();
    expect(resolvePrefillTarget(tree, "point-inactive")).toBeNull();
  });

  it("停用课程或章节下的考点不预填", () => {
    const inactive = {
      ...tree,
      subjects: tree.subjects.map((subject) =>
        subject.id === "subject-2" ? { ...subject, is_active: false } : subject,
      ),
    };
    expect(resolvePrefillTarget(inactive, "point-2")).toBeNull();
  });
});
