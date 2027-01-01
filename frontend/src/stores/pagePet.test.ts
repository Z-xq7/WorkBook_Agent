import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";

import { usePetStore } from "./pagePet";

describe("pagePet store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("单题判定事件维护连对计数，答错清零", () => {
    const store = usePetStore();
    store.notifyAnswer(true);
    expect(store.lastEvent).toEqual({ type: "answer", correct: true, streak: 1 });
    store.notifyAnswer(true);
    store.notifyAnswer(true);
    expect(store.lastEvent).toEqual({ type: "answer", correct: true, streak: 3 });
    expect(store.eventSeq).toBe(3);

    store.notifyAnswer(false);
    expect(store.lastEvent).toEqual({ type: "answer", correct: false, streak: 0 });
    expect(store.answerStreak).toBe(0);
    store.notifyAnswer(true);
    expect(store.lastEvent).toEqual({ type: "answer", correct: true, streak: 1 });
  });

  it("交卷事件提取掌握度升级并清空连对", () => {
    const store = usePetStore();
    store.notifyAnswer(true);
    store.notifyAnswer(true);
    store.notifyExerciseSubmitted({
      correct_count: 2,
      total: 4,
      mastery_changes: [
        {
          knowledge_point_id: "kp-1",
          knowledge_point_name: "循环语句",
          before_value: 0.56,
          after_value: 0.63,
        },
        {
          knowledge_point_id: "kp-2",
          knowledge_point_name: "分支结构",
          before_value: 0.7,
          after_value: 0.72,
        },
      ],
    });
    expect(store.answerStreak).toBe(0);
    expect(store.lastEvent).toEqual({
      type: "exercise-submitted",
      correct: 2,
      total: 4,
      masteryUps: [{ name: "循环语句", before: 0.56, after: 0.63 }],
    });
  });

  it("复习事件按 wrong_status 标记出师并携带掌握度变化", () => {
    const store = usePetStore();
    store.notifyReviewResult({
      is_correct: true,
      wrong_status: "mastered",
      mastery_changes: [
        {
          knowledge_point_id: "kp-1",
          knowledge_point_name: "循环语句",
          before_value: 0.35,
          after_value: 0.45,
        },
      ],
    });
    expect(store.lastEvent).toEqual({
      type: "review-result",
      correct: true,
      mastered: true,
      masteryUps: [{ name: "循环语句", before: 0.35, after: 0.45 }],
    });
    store.notifyReviewResult({ is_correct: false, wrong_status: "active" });
    expect(store.lastEvent).toEqual({
      type: "review-result",
      correct: false,
      mastered: false,
      masteryUps: [],
    });
  });

  it("考试安静开关独立切换，reset 清空全部状态", () => {
    const store = usePetStore();
    store.setExamQuiet(true);
    expect(store.examQuiet).toBe(true);
    store.notifyAnswer(true);
    store.reset();
    expect(store.examQuiet).toBe(false);
    expect(store.answerStreak).toBe(0);
    expect(store.lastEvent).toBeNull();
    expect(store.eventSeq).toBe(0);
  });
});
