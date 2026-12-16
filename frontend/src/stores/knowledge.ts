import { defineStore } from "pinia";

import * as knowledgeApi from "@/api/knowledge";
import type {
  AuditItem,
  BloomLevel,
  Chapter,
  Difficulty,
  ImportCommit,
  ImportPreview,
  KnowledgePoint,
  KnowledgeTree,
  Subject,
} from "@/api/knowledge";
import { ApiError } from "@/api/http";

let loadSerial = 0;

function messageFrom(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

export const useKnowledgeStore = defineStore("knowledge", {
  state: () => ({
    tree: { subjects: [], relations: [] } as KnowledgeTree,
    audit: [] as AuditItem[],
    currentSubjectId: null as string | null,
    selectedPointId: null as string | null,
    includeInactive: false,
    loading: false,
    mutating: false,
    error: "",
  }),
  getters: {
    currentSubject(state): Subject | null {
      return (
        state.tree.subjects.find(
          (subject) => subject.id === state.currentSubjectId,
        ) ?? null
      );
    },
    selectedPoint(state): KnowledgePoint | null {
      for (const subject of state.tree.subjects) {
        for (const chapter of subject.chapters ?? []) {
          const point = (chapter.knowledge_points ?? []).find(
            (item) => item.id === state.selectedPointId,
          );
          if (point) {
            return point;
          }
        }
      }
      return null;
    },
  },
  actions: {
    async load(): Promise<void> {
      const serial = ++loadSerial;
      this.loading = true;
      this.error = "";
      try {
        const [tree, audit] = await Promise.all([
          knowledgeApi.listTree(this.includeInactive),
          knowledgeApi.listAudit(),
        ]);
        if (serial !== loadSerial) {
          return;
        }
        this.tree = tree;
        this.audit = audit.items;
        const subjects = tree.subjects;
        if (!subjects.some((subject) => subject.id === this.currentSubjectId)) {
          this.currentSubjectId = subjects[0]?.id ?? null;
          this.selectedPointId = null;
        }
      } catch (error) {
        if (serial === loadSerial) {
          this.error = messageFrom(error, "知识体系加载失败");
        }
      } finally {
        if (serial === loadSerial) {
          this.loading = false;
        }
      }
    },
    selectSubject(id: string): void {
      this.currentSubjectId = id;
      this.selectedPointId = null;
      this.error = "";
    },
    selectPoint(id: string | null): void {
      this.selectedPointId = id;
      this.error = "";
    },
    async createSubject(payload: {
      code: string;
      name: string;
      description?: string | null;
      sort_order: number;
    }): Promise<Subject | null> {
      const created = await this.mutate(
        () => knowledgeApi.createSubject(payload),
        "课程创建失败",
      );
      if (created) {
        this.currentSubjectId = created.id;
        this.selectedPointId = null;
      }
      return created;
    },
    async updateSubject(
      id: string,
      payload: Partial<
        Pick<Subject, "code" | "name" | "description" | "sort_order" | "is_active">
      >,
    ): Promise<Subject | null> {
      return this.mutate(
        () => knowledgeApi.updateSubject(id, payload),
        "课程更新失败",
      );
    },
    async createChapter(payload: {
      subject_id: string;
      code: string;
      name: string;
      description?: string | null;
      sort_order: number;
    }): Promise<Chapter | null> {
      return this.mutate(
        () => knowledgeApi.createChapter(payload),
        "章节创建失败",
      );
    },
    async updateChapter(
      id: string,
      payload: Partial<
        Pick<Chapter, "code" | "name" | "description" | "sort_order" | "is_active">
      >,
    ): Promise<Chapter | null> {
      return this.mutate(
        () => knowledgeApi.updateChapter(id, payload),
        "章节更新失败",
      );
    },
    async createKnowledgePoint(payload: {
      subject_id: string;
      chapter_id: string;
      code: string;
      name: string;
      description?: string | null;
      reference_difficulty: Difficulty;
      bloom_levels: BloomLevel[];
      sort_order: number;
    }): Promise<KnowledgePoint | null> {
      const created = await this.mutate(
        () => knowledgeApi.createKnowledgePoint(payload),
        "考点创建失败",
      );
      if (created) {
        this.selectedPointId = created.id;
      }
      return created;
    },
    async updateKnowledgePoint(
      id: string,
      payload: Partial<
        Pick<
          KnowledgePoint,
          | "code"
          | "name"
          | "description"
          | "reference_difficulty"
          | "bloom_levels"
          | "sort_order"
          | "is_active"
        >
      >,
    ): Promise<KnowledgePoint | null> {
      return this.mutate(
        () => knowledgeApi.updateKnowledgePoint(id, payload),
        "考点更新失败",
      );
    },
    async createRelation(payload: {
      subject_id: string;
      prerequisite_id: string;
      knowledge_point_id: string;
      strength: string;
    }): Promise<boolean> {
      return (await this.mutate(
        () => knowledgeApi.createRelation(payload),
        "前置关系创建失败",
      )) !== null;
    },
    async updateRelation(id: string, strength: string): Promise<boolean> {
      return (await this.mutate(
        () => knowledgeApi.updateRelation(id, strength),
        "前置关系更新失败",
      )) !== null;
    },
    async deleteRelation(id: string): Promise<boolean> {
      return (await this.mutate(
        async () => {
          await knowledgeApi.deleteRelation(id);
          return true;
        },
        "前置关系删除失败",
      )) === true;
    },
    async previewImport(
      content: BodyInit,
      contentType: string,
    ): Promise<ImportPreview | null> {
      this.error = "";
      try {
        return await knowledgeApi.previewImport(content, contentType);
      } catch (error) {
        this.error = messageFrom(error, "导入预览失败");
        return null;
      }
    },
    async commitImport(
      content: BodyInit,
      contentType: string,
    ): Promise<ImportCommit | null> {
      return this.mutate(
        () => knowledgeApi.commitImport(content, contentType),
        "课程导入失败",
      );
    },
    async mutate<T>(operation: () => Promise<T>, fallback: string): Promise<T | null> {
      if (this.mutating) {
        return null;
      }
      this.mutating = true;
      this.error = "";
      try {
        const result = await operation();
        await this.load();
        return result;
      } catch (error) {
        this.error = messageFrom(error, fallback);
        return null;
      } finally {
        this.mutating = false;
      }
    },
  },
});
