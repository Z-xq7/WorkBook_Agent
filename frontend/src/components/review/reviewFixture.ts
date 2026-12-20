import type { ReviewQuestion } from "@/api/review";

export const reviewQuestion: ReviewQuestion = {
  id: "question-1",
  type: "single_choice",
  stem: "break 语句的作用是什么？",
  options: [
    { key: "A", text: "结束循环" },
    { key: "B", text: "跳过本次循环" },
    { key: "C", text: "定义函数" },
    { key: "D", text: "创建列表" },
  ],
  answer: { correct_keys: ["A"] },
  analysis: "break 结束整个循环。",
  error_cause_hint: "循环控制",
  difficulty: "basic",
  bloom_level: "understand",
  self_assessed_difficulty: "basic",
  subject: { id: "subject-1", code: "python", name: "Python 程序设计" },
  knowledge_points: [
    { id: "point-1", code: "loops.break", name: "break 语句", is_primary: true },
  ],
  status: "auto_passed",
  visibility: "private",
  version: 1,
  owner_id: "user-1",
  quality_score: 4.6,
  quality_detail: null,
  source_model: "deepseek-flash",
  previous_status: null,
  previous_visibility: null,
  created_at: "2026-12-15T00:00:00Z",
  updated_at: "2026-12-15T00:00:00Z",
};
