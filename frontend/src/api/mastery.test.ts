import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiClient } from "./http";
import {
  type LearningReport,
  getLearningActivity,
  getLearningReport,
  parseLearningActivity,
  parseLearningReport,
} from "./mastery";

vi.mock("./http", async (importOriginal) => {
  const original = await importOriginal<typeof import("./http")>();
  return {
    ...original,
    apiClient: { request: vi.fn() },
  };
});

function reportFixture(): Record<string, unknown> {
  return {
    scope: {
      days: 7,
      window_start: "2026-12-20",
      window_end: "2026-12-26",
      subject: { id: "subject-1", name: "Python 程序设计" },
    },
    summary: {
      practice_days: 5,
      total_answered: 12,
      overall_correct_rate: 0.75,
      window_answered: 6,
      window_correct_rate: 0.667,
      today_answered: 0,
      streak_days: 2,
    },
    trend: {
      points: [
        { date: "2026-12-20", answered: 0, correct: 0, correct_rate: null },
        { date: "2026-12-21", answered: 2, correct: 1, correct_rate: 0.5 },
        { date: "2026-12-22", answered: 0, correct: 0, correct_rate: null },
        { date: "2026-12-23", answered: 3, correct: 3, correct_rate: 1 },
        { date: "2026-12-24", answered: 0, correct: 0, correct_rate: null },
        { date: "2026-12-25", answered: 1, correct: 0, correct_rate: 0 },
        { date: "2026-12-26", answered: 0, correct: 0, correct_rate: null },
      ],
    },
    wrong_digestion: {
      active: 3,
      mastered: 4,
      removed: 1,
      total: 8,
      rate: 0.571,
    },
    difficulty_calibration: {
      sample_count: 6,
      mean_abs_deviation: 0.1,
      tiers: [
        {
          difficulty: "basic",
          label: "基础",
          target_rate: 0.85,
          actual_rate: 0.667,
          deviation: 0.183,
          answered: 3,
        },
        {
          difficulty: "intermediate",
          label: "提高",
          target_rate: 0.65,
          actual_rate: 0.5,
          deviation: 0.15,
          answered: 2,
        },
        {
          difficulty: "advanced",
          label: "进阶",
          target_rate: 0.45,
          actual_rate: 1,
          deviation: 0.55,
          answered: 1,
        },
      ],
    },
    comparison: {
      current: {
        start: "2026-12-20",
        end: "2026-12-26",
        answered: 6,
        correct: 4,
        correct_rate: 0.667,
        active_days: 3,
      },
      previous: {
        start: "2026-12-13",
        end: "2026-12-19",
        answered: 2,
        correct: 1,
        correct_rate: 0.5,
        active_days: 1,
      },
      mastery_delta: 0.05,
      weak_points: {
        entered: [
          { kp_code: "loops.for", kp_name: "for 循环", before: 0.7, after: 0.5 },
        ],
        exited: [],
      },
    },
  };
}

function cloneFixture(): Record<string, unknown> {
  return JSON.parse(JSON.stringify(reportFixture())) as Record<string, unknown>;
}

function expectInvalid(raw: unknown): void {
  let thrown: unknown;
  try {
    parseLearningReport(raw);
  } catch (error) {
    thrown = error;
  }
  expect(thrown).toBeInstanceOf(ApiError);
  const apiError = thrown as ApiError;
  expect(apiError.status).toBe(502);
  expect(apiError.code).toBe("REPORT_RESPONSE_INVALID");
  expect(apiError.message).toBe("学情看板响应格式异常，请稍后重试");
}

describe("parseLearningReport", () => {
  it("解析合法的学情看板响应", () => {
    const parsed: LearningReport = parseLearningReport(reportFixture());
    expect(parsed.scope).toEqual({
      days: 7,
      window_start: "2026-12-20",
      window_end: "2026-12-26",
      subject: { id: "subject-1", name: "Python 程序设计" },
    });
    expect(parsed.summary.window_correct_rate).toBe(0.667);
    expect(parsed.summary.today_answered).toBe(0);
    expect(parsed.summary.streak_days).toBe(2);
    expect(parsed.trend.points).toHaveLength(7);
    expect(parsed.trend.points[1]).toEqual({
      date: "2026-12-21",
      answered: 2,
      correct: 1,
      correct_rate: 0.5,
    });
    expect(parsed.wrong_digestion.rate).toBe(0.571);
    expect(parsed.difficulty_calibration.tiers.map((tier) => tier.difficulty)).toEqual([
      "basic",
      "intermediate",
      "advanced",
    ]);
    expect(parsed.comparison.current.answered).toBe(6);
    expect(parsed.comparison.previous.correct_rate).toBe(0.5);
    expect(parsed.comparison.mastery_delta).toBe(0.05);
    expect(parsed.comparison.weak_points.entered[0]).toEqual({
      kp_code: "loops.for",
      kp_name: "for 循环",
      before: 0.7,
      after: 0.5,
    });
    expect(parsed.comparison.weak_points.exited).toEqual([]);
  });

  it("对照窗口为空与无掌握度基线时允许零值", () => {
    const raw = cloneFixture();
    const comparison = raw.comparison as {
      current: Record<string, unknown>;
      previous: Record<string, unknown>;
      mastery_delta?: unknown;
      weak_points: { entered: unknown[]; exited: unknown[] };
    };
    comparison.previous = {
      start: "2026-12-13",
      end: "2026-12-19",
      answered: 0,
      correct: 0,
      correct_rate: null,
      active_days: 0,
    };
    comparison.mastery_delta = null;
    const parsed = parseLearningReport(raw);
    expect(parsed.comparison.mastery_delta).toBeNull();
    expect(parsed.comparison.previous.correct_rate).toBeNull();
  });

  it("允许课程为 null 与空趋势、零值比率", () => {
    const raw = cloneFixture();
    (raw.scope as Record<string, unknown>).subject = null;
    expect(parseLearningReport(raw).scope.subject).toBeNull();

    const empty = cloneFixture();
    empty.summary = {
      practice_days: 0,
      total_answered: 0,
      overall_correct_rate: null,
      window_answered: 0,
      window_correct_rate: null,
      today_answered: 0,
      streak_days: 0,
    };
    empty.wrong_digestion = {
      active: 0,
      mastered: 0,
      removed: 0,
      total: 0,
      rate: null,
    };
    empty.difficulty_calibration = {
      sample_count: 0,
      mean_abs_deviation: null,
      tiers: [
        {
          difficulty: "basic",
          label: "基础",
          target_rate: 0.85,
          actual_rate: null,
          deviation: null,
          answered: 0,
        },
        {
          difficulty: "intermediate",
          label: "提高",
          target_rate: 0.65,
          actual_rate: null,
          deviation: null,
          answered: 0,
        },
        {
          difficulty: "advanced",
          label: "进阶",
          target_rate: 0.45,
          actual_rate: null,
          deviation: null,
          answered: 0,
        },
      ],
    };
    empty.comparison = {
      current: {
        start: "2026-12-20",
        end: "2026-12-26",
        answered: 0,
        correct: 0,
        correct_rate: null,
        active_days: 0,
      },
      previous: {
        start: "2026-12-13",
        end: "2026-12-19",
        answered: 0,
        correct: 0,
        correct_rate: null,
        active_days: 0,
      },
      mastery_delta: null,
      weak_points: { entered: [], exited: [] },
    };
    const trend = empty.trend as { points: Record<string, unknown>[] };
    for (const point of trend.points) {
      point.answered = 0;
      point.correct = 0;
      point.correct_rate = null;
    }
    const parsed = parseLearningReport(empty);
    expect(parsed.wrong_digestion.rate).toBeNull();
    expect(parsed.difficulty_calibration.mean_abs_deviation).toBeNull();
  });

  it("拒绝非法顶层结构", () => {
    expectInvalid(null);
    expectInvalid([]);
    expectInvalid("text");
    const raw = cloneFixture();
    delete raw.trend;
    expectInvalid(raw);
    expectInvalid({ ...cloneFixture(), wrong_digestion: null });
  });

  it("校验范围、日期与趋势点", () => {
    const days = cloneFixture();
    (days.scope as Record<string, unknown>).days = 14;
    expectInvalid(days);

    const badDate = cloneFixture();
    (badDate.scope as Record<string, unknown>).window_start = "2026-02-30";
    expectInvalid(badDate);

    const shortTrend = cloneFixture();
    (shortTrend.trend as { points: unknown[] }).points.pop();
    expectInvalid(shortTrend);

    const gap = cloneFixture();
    const points = (gap.trend as { points: Record<string, unknown>[] }).points;
    points[2].date = "2026-12-24";
    expectInvalid(gap);

    const wrongFirst = cloneFixture();
    (wrongFirst.trend as { points: Record<string, unknown>[] }).points[0].date =
      "2026-12-19";
    expectInvalid(wrongFirst);

    const badCount = cloneFixture();
    const trendPoints = (badCount.trend as { points: Record<string, unknown>[] })
      .points;
    trendPoints[1].answered = -1;
    expectInvalid(badCount);

    const correctTooMany = cloneFixture();
    const trendPoints2 = (
      correctTooMany.trend as { points: Record<string, unknown>[] }
    ).points;
    trendPoints2[1].correct = 3;
    expectInvalid(correctTooMany);

    const rateMissing = cloneFixture();
    const trendPoints3 = (rateMissing.trend as { points: Record<string, unknown>[] })
      .points;
    trendPoints3[1].correct_rate = null;
    expectInvalid(rateMissing);

    const rateOutOfRange = cloneFixture();
    const trendPoints4 = (
      rateOutOfRange.trend as { points: Record<string, unknown>[] }
    ).points;
    trendPoints4[1].correct_rate = 1.2;
    expectInvalid(rateOutOfRange);

    const sumMismatch = cloneFixture();
    (sumMismatch.summary as Record<string, unknown>).window_answered = 7;
    expectInvalid(sumMismatch);
  });

  it("校验概览比率与错题消化口径", () => {
    const overallInconsistent = cloneFixture();
    (overallInconsistent.summary as Record<string, unknown>).total_answered = 0;
    expectInvalid(overallInconsistent);

    const windowInconsistent = cloneFixture();
    const summary = windowInconsistent.summary as Record<string, unknown>;
    summary.window_answered = 0;
    summary.window_correct_rate = null;
    expectInvalid(windowInconsistent);

    const totalMismatch = cloneFixture();
    (totalMismatch.wrong_digestion as Record<string, unknown>).total = 9;
    expectInvalid(totalMismatch);

    const rateUnexpectedNull = cloneFixture();
    (rateUnexpectedNull.wrong_digestion as Record<string, unknown>).rate = null;
    expectInvalid(rateUnexpectedNull);

    const zeroCleared = cloneFixture();
    zeroCleared.wrong_digestion = {
      active: 0,
      mastered: 0,
      removed: 2,
      total: 2,
      rate: null,
    };
    expect(parseLearningReport(zeroCleared).wrong_digestion.rate).toBeNull();

    const zeroRateMustBeNull = cloneFixture();
    zeroRateMustBeNull.wrong_digestion = {
      active: 0,
      mastered: 0,
      removed: 4,
      total: 4,
      rate: 0,
    };
    expectInvalid(zeroRateMustBeNull);
  });

  it("校验难度标定分档顺序、样本数与偏差", () => {
    const badOrder = cloneFixture();
    const tiers = (badOrder.difficulty_calibration as { tiers: unknown[] }).tiers;
    [tiers[0], tiers[1]] = [tiers[1], tiers[0]];
    expectInvalid(badOrder);

    const sampleMismatch = cloneFixture();
    (
      sampleMismatch.difficulty_calibration as Record<string, unknown>
    ).sample_count = 7;
    expectInvalid(sampleMismatch);

    const nullActual = cloneFixture();
    const nullActualTiers = (
      nullActual.difficulty_calibration as { tiers: Record<string, unknown>[] }
    ).tiers;
    nullActualTiers[0].actual_rate = null;
    expectInvalid(nullActual);

    const emptyTierWithValues = cloneFixture();
    const emptyTiers = (
      emptyTierWithValues.difficulty_calibration as {
        tiers: Record<string, unknown>[];
      }
    ).tiers;
    emptyTiers[2].answered = 0;
    emptyTiers[2].actual_rate = 0.5;
    emptyTiers[2].deviation = 0.05;
    expectInvalid(emptyTierWithValues);

    const madNull = cloneFixture();
    (
      madNull.difficulty_calibration as Record<string, unknown>
    ).mean_abs_deviation = null;
    expectInvalid(madNull);

    const deviationOutOfRange = cloneFixture();
    const deviationTiers = (
      deviationOutOfRange.difficulty_calibration as {
        tiers: Record<string, unknown>[];
      }
    ).tiers;
    deviationTiers[0].deviation = 1.1;
    expectInvalid(deviationOutOfRange);

    const badLabel = cloneFixture();
    const labelTiers = (
      badLabel.difficulty_calibration as { tiers: Record<string, unknown>[] }
    ).tiers;
    labelTiers[0].label = "";
    expectInvalid(badLabel);
  });

  it("校验今日已练与连续打卡字段及其一致性", () => {
    const missingToday = cloneFixture();
    delete (missingToday.summary as Record<string, unknown>).today_answered;
    expectInvalid(missingToday);

    const missingStreak = cloneFixture();
    delete (missingStreak.summary as Record<string, unknown>).streak_days;
    expectInvalid(missingStreak);

    const negativeStrength = cloneFixture();
    (negativeStrength.summary as Record<string, unknown>).streak_days = -1;
    expectInvalid(negativeStrength);

    const todayMismatch = cloneFixture();
    const mismatchPoints = (
      todayMismatch.trend as { points: Record<string, unknown>[] }
    ).points;
    mismatchPoints[6].answered = 1;
    mismatchPoints[6].correct = 0;
    mismatchPoints[6].correct_rate = 0;
    (todayMismatch.summary as Record<string, unknown>).window_answered = 7;
    expectInvalid(todayMismatch);

    const todayTooLarge = cloneFixture();
    (todayTooLarge.summary as Record<string, unknown>).today_answered = 13;
    expectInvalid(todayTooLarge);

    const streakOverPractice = cloneFixture();
    (streakOverPractice.summary as Record<string, unknown>).streak_days = 6;
    expectInvalid(streakOverPractice);

    const streakWithoutAnswers = cloneFixture();
    const zeroSummary = streakWithoutAnswers.summary as Record<string, unknown>;
    zeroSummary.total_answered = 0;
    zeroSummary.overall_correct_rate = null;
    zeroSummary.today_answered = 0;
    zeroSummary.streak_days = 1;
    expectInvalid(streakWithoutAnswers);
  });
});

describe("parseLearningReport comparison validation", () => {
  it("拒绝缺失或非法的周报对比结构", () => {
    const missing = cloneFixture();
    delete missing.comparison;
    expectInvalid(missing);

    const badDelta = cloneFixture();
    (badDelta.comparison as Record<string, unknown>).mastery_delta = 2;
    expectInvalid(badDelta);

    const badRate = cloneFixture();
    const current = (
      badRate.comparison as { current: Record<string, unknown> }
    ).current;
    current.correct_rate = 0.5;
    expectInvalid(badRate);

    const badWindow = cloneFixture();
    (
      badWindow.comparison as { previous: Record<string, unknown> }
    ).previous.end = "2026-12-18";
    expectInvalid(badWindow);

    const activeTooMany = cloneFixture();
    (
      activeTooMany.comparison as { current: Record<string, unknown> }
    ).current.active_days = 99;
    expectInvalid(activeTooMany);

    const badMove = cloneFixture();
    const entered = (
      badMove.comparison as {
        weak_points: { entered: Record<string, unknown>[] };
      }
    ).weak_points.entered;
    entered[0].before = 1.4;
    expectInvalid(badMove);

    const sameWindow = cloneFixture();
    (
      sameWindow.comparison as { current: Record<string, unknown> }
    ).current.start = "2026-12-19";
    expectInvalid(sameWindow);
  });
});

describe("getLearningReport", () => {
  beforeEach(() => {
    vi.mocked(apiClient.request).mockReset();
  });

  it("请求近 7 天且不带课程参数", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(reportFixture());
    const report = await getLearningReport(7);
    expect(apiClient.request).toHaveBeenCalledWith("/mastery/report?days=7");
    expect(report.scope.days).toBe(7);
  });

  it("携带课程参数时进行 URL 编码", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(reportFixture());
    await getLearningReport(7, "subject/1 号");
    expect(apiClient.request).toHaveBeenCalledWith(
      "/mastery/report?days=7&subject_id=subject%2F1+%E5%8F%B7",
    );
  });

  it("响应非法时抛出 REPORT_RESPONSE_INVALID", async () => {
    vi.mocked(apiClient.request).mockResolvedValue({ scope: null });
    await expect(getLearningReport(7)).rejects.toMatchObject({
      status: 502,
      code: "REPORT_RESPONSE_INVALID",
    });
  });
});

describe("作答热力接口", () => {
  function activityFixture(): Record<string, unknown> {
    return {
      start: "2026-12-28",
      end: "2026-12-30",
      days: [
        { date: "2026-12-28", answered: 2, correct_rate: 0.5 },
        { date: "2026-12-29", answered: 0, correct_rate: null },
        { date: "2026-12-30", answered: 5, correct_rate: 0.8 },
      ],
      total_answered: 7,
      active_days: 2,
      streak_days: 1,
    };
  }

  it("解析连续日期的作答热力并校验聚合字段", () => {
    const parsed = parseLearningActivity(activityFixture());
    expect(parsed.start).toBe("2026-12-28");
    expect(parsed.end).toBe("2026-12-30");
    expect(parsed.days).toEqual([
      { date: "2026-12-28", answered: 2, correct_rate: 0.5 },
      { date: "2026-12-29", answered: 0, correct_rate: null },
      { date: "2026-12-30", answered: 5, correct_rate: 0.8 },
    ]);
    expect(parsed.total_answered).toBe(7);
    expect(parsed.active_days).toBe(2);
    expect(parsed.streak_days).toBe(1);
  });

  it("日期不连续或汇总不一致时抛出格式异常", () => {
    const gap = activityFixture();
    (gap.days as { date: string }[])[1]!.date = "2027-01-05";
    expect(() => parseLearningActivity(gap)).toThrowError(/作答热力响应格式异常/);

    const wrongTotal = activityFixture();
    wrongTotal.total_answered = 99;
    expect(() => parseLearningActivity(wrongTotal)).toThrowError(/作答热力响应格式异常/);

    const wrongStreak = activityFixture();
    wrongStreak.streak_days = 3;
    expect(() => parseLearningActivity(wrongStreak)).toThrowError(/作答热力响应格式异常/);

    const missingRate = activityFixture();
    delete (missingRate.days as Record<string, unknown>[])[0]!.correct_rate;
    expect(() => parseLearningActivity(missingRate)).toThrowError(/作答热力响应格式异常/);

    const outOfRange = activityFixture();
    (outOfRange.days as Record<string, unknown>[])[0]!.correct_rate = 1.5;
    expect(() => parseLearningActivity(outOfRange)).toThrowError(/作答热力响应格式异常/);

    const idleRate = activityFixture();
    (idleRate.days as Record<string, unknown>[])[1]!.correct_rate = 0;
    expect(() => parseLearningActivity(idleRate)).toThrowError(/作答热力响应格式异常/);

    const activeNull = activityFixture();
    (activeNull.days as Record<string, unknown>[])[0]!.correct_rate = null;
    expect(() => parseLearningActivity(activeNull)).toThrowError(/作答热力响应格式异常/);
  });

  it("按课程请求并附带 subject_id 查询参数", async () => {
    vi.mocked(apiClient.request).mockResolvedValue(activityFixture());
    const result = await getLearningActivity("subject-1");
    expect(apiClient.request).toHaveBeenCalledWith(
      "/mastery/activity?subject_id=subject-1",
    );
    expect(result.total_answered).toBe(7);

    await getLearningActivity();
    expect(apiClient.request).toHaveBeenLastCalledWith("/mastery/activity");
  });
});
