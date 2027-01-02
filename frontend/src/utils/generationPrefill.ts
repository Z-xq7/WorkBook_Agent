import type { KnowledgeTree } from "@/api/knowledge";

export interface PrefillTarget {
  subjectId: string;
  pointId: string;
  chapterId: string;
}

/** 在启用课程树中查找考点所属课程；停用或未知考点不预填。 */
export function resolvePrefillTarget(
  tree: KnowledgeTree,
  kpId: string | null | undefined,
): PrefillTarget | null {
  if (!kpId) return null;
  for (const subject of tree.subjects ?? []) {
    if (subject.is_active === false) continue;
    for (const chapter of subject.chapters ?? []) {
      if (chapter.is_active === false) continue;
      for (const point of chapter.knowledge_points ?? []) {
        if (point.id === kpId && point.is_active !== false) {
          return { subjectId: subject.id, pointId: point.id, chapterId: chapter.id };
        }
      }
    }
  }
  return null;
}
