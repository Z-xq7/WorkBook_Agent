import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";

import { petStorageKey, readPetSettings, readPetStorage, writePetStorage } from "@/utils/petStorage";
import { usePetStore } from "./pagePet";

describe("pagePet store", () => {
  beforeEach(() => {
    localStorage.clear();
    setActivePinia(createPinia());
  });

  it("单题判定事件维护连对计数、答错清零，并携带是否用过提示", () => {
    const store = usePetStore();
    store.notifyAnswer(true);
    expect(store.lastEvent).toEqual({ type: "answer", correct: true, streak: 1, hinted: false });
    store.notifyAnswer(true, { hinted: true });
    store.notifyAnswer(true);
    expect(store.lastEvent).toEqual({ type: "answer", correct: true, streak: 3, hinted: false });
    expect(store.eventSeq).toBe(3);

    store.notifyAnswer(false, { hinted: true });
    expect(store.lastEvent).toEqual({ type: "answer", correct: false, streak: 0, hinted: false });
    expect(store.answerStreak).toBe(0);
    store.notifyAnswer(true, { hinted: true });
    expect(store.lastEvent).toEqual({ type: "answer", correct: true, streak: 1, hinted: true });
  });

  it("交卷事件提取掌握度升级、清空连对，并透传看过提示后答对", () => {
    const store = usePetStore();
    store.notifyAnswer(true);
    store.notifyExerciseSubmitted(
      {
        correct_count: 2,
        total: 4,
        mastery_changes: [
          { knowledge_point_id: "kp-1", knowledge_point_name: "循环语句", before_value: 0.56, after_value: 0.63 },
          { knowledge_point_id: "kp-2", knowledge_point_name: "分支结构", before_value: 0.7, after_value: 0.72 },
        ],
      },
      { hintedSolved: true },
    );
    expect(store.answerStreak).toBe(0);
    expect(store.lastEvent).toEqual({
      type: "exercise-submitted",
      correct: 2,
      total: 4,
      masteryUps: [{ name: "循环语句", before: 0.56, after: 0.63 }],
      hintedSolved: true,
    });
  });

  it("复习事件按 wrong_status 标记出师并携带掌握度变化", () => {
    const store = usePetStore();
    store.notifyReviewResult({
      is_correct: true,
      wrong_status: "mastered",
      mastery_changes: [
        { knowledge_point_id: "kp-1", knowledge_point_name: "循环语句", before_value: 0.35, after_value: 0.45 },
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

  it("按用户绑定并隔离学习伙伴设置，修改立即持久化", () => {
    const store = usePetStore();
    expect(store.userId).toBe("local");
    store.bindUser("student-a");
    expect(store.userId).toBe("student-a");
    expect(store.settings).toEqual({
      enabled: true,
      scope: "all",
      temperament: "standard",
      seasonal: true,
    });
    store.updateSettings({ scope: "home", temperament: "quiet" });
    expect(readPetSettings("student-a")).toMatchObject({ scope: "home", temperament: "quiet" });
    expect(readPetSettings("student-b").scope).toBe("all");

    store.bindUser("student-b");
    expect(store.settings).toEqual({
      enabled: true,
      scope: "all",
      temperament: "standard",
      seasonal: true,
    });
    store.updateSettings({ enabled: false });
    expect(readPetStorage("student-b", "settings")).toContain('"enabled":false');
    expect(readPetSettings("student-a").enabled).toBe(true);
  });

  it("绑定真实用户时迁移旧版全局键，重复绑定不会覆盖当前修改", () => {
    localStorage.setItem(petStorageKey("student-c", "settings"), JSON.stringify({
      enabled: true,
      scope: "all",
      temperament: "lively",
      seasonal: true,
    }));
    const store = usePetStore();
    store.bindUser("student-c");
    expect(store.settings.temperament).toBe("lively");
    store.updateSettings({ temperament: "quiet" });
    store.bindUser("student-c");
    expect(store.settings.temperament).toBe("quiet");

    writePetStorage("student-d", "reviewReminderDate", "2027-01-01");
    store.bindUser("student-d");
    expect(store.userId).toBe("student-d");
    expect(readPetStorage("student-d", "reviewReminderDate")).toBe("2027-01-01");
  });

  it("维护问页页上下文与待发送请求，可一次性消费", () => {
    const store = usePetStore();
    store.setAskContext({ label: "让页页提示这道题", prompt: "请提示这道题" });
    expect(store.askContext?.label).toBe("让页页提示这道题");
    store.requestAssistant("  请提示这道题库  ");
    expect(store.pendingAssistantAsk).toBe("请提示这道题库");
    expect(store.consumeAssistantAsk()).toBe("请提示这道题库");
    expect(store.consumeAssistantAsk()).toBeNull();
    store.requestAssistant("   ");
    expect(store.pendingAssistantAsk).toBeNull();
    store.setAskContext(null);
    expect(store.askContext).toBeNull();
  });

  it("今日数据可分别更新，reset 清空事件、今日数据与提问但保留设置", () => {
    const store = usePetStore();
    store.bindUser("student-a");
    store.updateSettings({ scope: "home" });
    store.setTodayStats({ answered: 3 });
    expect(store.todayAnswered).toBe(3);
    expect(store.todayReviewCount).toBeNull();
    store.setTodayStats({ reviewDue: 2 });
    expect(store.todayReviewCount).toBe(2);
    store.setExamQuiet(true);
    store.notifyAnswer(true);
    store.setAskContext({ label: "问页页", prompt: "x" });
    store.requestAssistant("x");
    store.reset();
    expect(store.todayAnswered).toBeNull();
    expect(store.todayReviewCount).toBeNull();
    expect(store.examQuiet).toBe(false);
    expect(store.lastEvent).toBeNull();
    expect(store.askContext).toBeNull();
    expect(store.pendingAssistantAsk).toBeNull();
    expect(store.userId).toBe("student-a");
    expect(store.settings.scope).toBe("home");
  });
});
