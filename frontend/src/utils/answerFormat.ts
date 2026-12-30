import type { SubmittedAnswer } from "@/api/generation";

export function isAnswerFilled(answer: SubmittedAnswer | null | undefined): boolean {
  if (!answer) return false;
  return Boolean(
    answer.keys.some((key) => key.trim()) ||
      answer.judge_value !== null ||
      answer.blanks.some((blank) => blank.trim()) ||
      answer.text?.trim(),
  );
}

export function formatSubmitted(answer: SubmittedAnswer): string {
  if (answer.keys.length) return answer.keys.join("、");
  if (answer.blanks.some((value) => value.trim())) return answer.blanks.join("、");
  if (answer.judge_value !== null) return answer.judge_value ? "正确" : "错误";
  if (answer.text?.trim()) return answer.text;
  return "未作答";
}

export function formatCorrect(answer: Record<string, unknown>): string {
  if (Array.isArray(answer.correct_keys)) return answer.correct_keys.join("、");
  if (typeof answer.judge_value === "boolean") return answer.judge_value ? "正确" : "错误";
  if (Array.isArray(answer.blank_answers)) {
    return answer.blank_answers
      .map((group) => (Array.isArray(group) ? group.join(" / ") : String(group)))
      .join("；");
  }
  return "—";
}
