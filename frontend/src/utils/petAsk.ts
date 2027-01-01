/**
 * “问页页”：把当前页面上下文整理成一条给学习助手的消息。
 * 气泡只放简短提示与按钮，完整讲解在助手阅读区完成。
 */

export const PET_ASK_PLAIN_LABEL = "问页页";
export const PET_ASK_EXERCISE_LABEL = "让页页提示这道题";
export const PET_ASK_WRONG_LABEL = "分析这道题为什么错";
export const PET_ASK_RESULT_LABEL = "根据这次结果推荐下一步";

/** 学习助手单条消息上限 1000 字，这里留出余量。 */
export const PET_ASK_MAX_LENGTH = 900;

export interface PetAskContext {
  readonly label: string;
  readonly prompt: string;
}

export interface AskOption {
  readonly key: string;
  readonly text: string;
}

function normalize(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

export function clipAskText(text: string, max: number): string {
  const value = normalize(text);
  if (value.length <= max) return value;
  return `${value.slice(0, Math.max(1, max - 1))}…`;
}

function optionsLine(options: readonly AskOption[] | undefined): string | null {
  if (!options || options.length === 0) return null;
  const parts = options
    .slice(0, 6)
    .map((option) => `${option.key}. ${clipAskText(option.text, 36)}`);
  return `选项：${parts.join("；")}`;
}

function finish(lines: readonly (string | null | undefined)[]): string {
  const text = lines
    .filter((line): line is string => Boolean(line && line.trim()))
    .join("\n");
  return text.length <= PET_ASK_MAX_LENGTH
    ? text
    : `${text.slice(0, PET_ASK_MAX_LENGTH - 1)}…`;
}

/** 作答页：请求思路提示（不直接要答案）。 */
export function buildExerciseAskPrompt(input: {
  readonly typeLabel: string;
  readonly stem: string;
  readonly options?: readonly AskOption[];
  readonly myAnswer?: string;
  readonly verdict?: "correct" | "wrong" | null;
}): string {
  return finish([
    "页页，请先不要直接给答案，给我当前这道题的思路提示。",
    `题型：${input.typeLabel}`,
    `题目：${clipAskText(input.stem, 320)}`,
    optionsLine(input.options),
    input.myAnswer ? `我的作答：${clipAskText(input.myAnswer, 160)}` : null,
    input.verdict === "wrong" ? "这题我已经判定答错了，请先帮我找出卡住的那一步。" : null,
    "请用简短的分步引导，让我自己把题目做出来。",
  ]);
}

/** 错题页：分析为什么错。 */
export function buildWrongAskPrompt(input: {
  readonly typeLabel: string;
  readonly stem: string;
  readonly options?: readonly AskOption[];
  readonly myAnswer?: string;
  readonly correctAnswer?: string;
  readonly analysis?: string;
  readonly errorCauseLabel?: string;
}): string {
  return finish([
    "页页，请帮我分析这道错题为什么错。",
    `题型：${input.typeLabel}`,
    `题目：${clipAskText(input.stem, 320)}`,
    optionsLine(input.options),
    input.myAnswer ? `我上次的作答：${clipAskText(input.myAnswer, 160)}` : null,
    input.correctAnswer ? `正确答案：${clipAskText(input.correctAnswer, 160)}` : null,
    input.analysis ? `题目解析：${clipAskText(input.analysis, 220)}` : null,
    input.errorCauseLabel ? `我标注的错因：${input.errorCauseLabel}` : null,
    "请指出我最可能卡住的一步，并告诉我下次怎么避免。",
  ]);
}

/** 结果页：根据本次结果推荐下一步。 */
export function buildResultAskPrompt(input: {
  readonly correct: number;
  readonly total: number;
  readonly wrongStems?: readonly string[];
  readonly masteryUps?: readonly { readonly name: string; readonly before: number; readonly after: number }[];
}): string {
  const wrong = (input.wrongStems ?? []).slice(0, 3);
  const wrongLines = wrong.length
    ? `出错题目：${wrong
        .map((stem, index) => `${index + 1}. ${clipAskText(stem, 46)}`)
        .join("；")}`
    : null;
  const mastery = (input.masteryUps ?? []).slice(0, 3);
  const masteryLine = mastery.length
    ? `掌握度变化：${mastery
        .map(
          (item) =>
            `${item.name} ${Math.round(item.before * 100)}%→${Math.round(item.after * 100)}%`,
        )
        .join("；")}`
    : null;
  return finish([
    `页页，这是我刚提交的练习结果：答对 ${input.correct} / ${input.total} 题。`,
    wrongLines,
    masteryLine,
    "请根据这次结果推荐我下一步先做什么，并说明理由。",
  ]);
}
