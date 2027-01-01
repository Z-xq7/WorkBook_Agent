import { apiClient, ApiError } from "./http";

export type UsageDays = 30 | 90;

export type UsageModelSource = "official" | "custom";

export interface UsageWindow {
  days: UsageDays;
  start_date: string;
  end_date: string;
}

export interface UsageMonth {
  label: string;
  cost_yuan: number;
  tokens_in: number;
  tokens_out: number;
}

export interface UsageFeatureRow {
  feature: string;
  label: string;
  calls: number;
  failed: number;
  tokens_in: number;
  tokens_out: number;
  cost_yuan: number;
}

export interface UsageModelRow {
  model: string;
  model_source: UsageModelSource;
  calls: number;
  tokens_in: number;
  tokens_out: number;
  cost_yuan: number;
}

export interface UsageGeneration {
  total: number;
  succeeded: number;
  failed: number;
  cancelled: number;
  success_rate: number | null;
}

export interface UsageCalibrationTier {
  difficulty: "basic" | "intermediate" | "advanced";
  label: string;
  target_rate: number;
  actual_rate: number | null;
  deviation: number | null;
  answered: number;
}

export interface UsageCalibration {
  sample_count: number;
  mean_abs_deviation: number | null;
  tiers: UsageCalibrationTier[];
}

export interface UsageConfigItem {
  key: string;
  label: string;
  value: string;
  description: string;
}

export interface AdminUsage {
  window: UsageWindow;
  month: UsageMonth;
  by_feature: UsageFeatureRow[];
  by_model: UsageModelRow[];
  generation: UsageGeneration;
  calibration: UsageCalibration;
  config: UsageConfigItem[];
}

const TIER_ORDER = ["basic", "intermediate", "advanced"] as const;
const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

function invalid(): ApiError {
  return new ApiError(502, "USAGE_RESPONSE_INVALID", "用量数据格式异常");
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function str(source: Record<string, unknown>, key: string): string {
  const value = source[key];
  if (typeof value !== "string") throw invalid();
  return value;
}

function count(source: Record<string, unknown>, key: string): number {
  const value = source[key];
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) {
    throw invalid();
  }
  return value;
}

function intCount(source: Record<string, unknown>, key: string): number {
  const value = count(source, key);
  if (!Number.isInteger(value)) throw invalid();
  return value;
}

function rate(source: Record<string, unknown>, key: string): number {
  const value = source[key];
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0 || value > 1) {
    throw invalid();
  }
  return value;
}

function nullableRate(source: Record<string, unknown>, key: string): number | null {
  const value = source[key];
  if (value === null) return null;
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0 || value > 1) {
    throw invalid();
  }
  return value;
}

function list(source: Record<string, unknown>, key: string): unknown[] {
  const value = source[key];
  if (!Array.isArray(value)) throw invalid();
  return value;
}

function parseWindow(value: unknown): UsageWindow {
  if (!isRecord(value)) throw invalid();
  const days = value.days;
  if (days !== 30 && days !== 90) throw invalid();
  const start = str(value, "start_date");
  const end = str(value, "end_date");
  if (!DATE_PATTERN.test(start) || !DATE_PATTERN.test(end)) throw invalid();
  return { days, start_date: start, end_date: end };
}

function parseMonth(value: unknown): UsageMonth {
  if (!isRecord(value)) throw invalid();
  return {
    label: str(value, "label"),
    cost_yuan: count(value, "cost_yuan"),
    tokens_in: intCount(value, "tokens_in"),
    tokens_out: intCount(value, "tokens_out"),
  };
}

function parseFeature(value: unknown): UsageFeatureRow {
  if (!isRecord(value)) throw invalid();
  return {
    feature: str(value, "feature"),
    label: str(value, "label"),
    calls: intCount(value, "calls"),
    failed: intCount(value, "failed"),
    tokens_in: intCount(value, "tokens_in"),
    tokens_out: intCount(value, "tokens_out"),
    cost_yuan: count(value, "cost_yuan"),
  };
}

function parseModel(value: unknown): UsageModelRow {
  if (!isRecord(value)) throw invalid();
  const source = value.model_source;
  if (source !== "official" && source !== "custom") throw invalid();
  return {
    model: str(value, "model"),
    model_source: source,
    calls: intCount(value, "calls"),
    tokens_in: intCount(value, "tokens_in"),
    tokens_out: intCount(value, "tokens_out"),
    cost_yuan: count(value, "cost_yuan"),
  };
}

function parseGeneration(value: unknown): UsageGeneration {
  if (!isRecord(value)) throw invalid();
  const total = intCount(value, "total");
  const succeeded = intCount(value, "succeeded");
  const failed = intCount(value, "failed");
  const cancelled = intCount(value, "cancelled");
  const success = nullableRate(value, "success_rate");
  if (succeeded + failed === 0 && success !== null) throw invalid();
  if (succeeded + failed > 0 && success === null) throw invalid();
  if (succeeded + failed + cancelled > total) throw invalid();
  return { total, succeeded, failed, cancelled, success_rate: success };
}

function parseCalibration(value: unknown): UsageCalibration {
  if (!isRecord(value)) throw invalid();
  const rawTiers = list(value, "tiers");
  if (rawTiers.length !== TIER_ORDER.length) throw invalid();
  const tiers = rawTiers.map((raw, index) => {
    if (!isRecord(raw)) throw invalid();
    if (raw.difficulty !== TIER_ORDER[index]) throw invalid();
    return {
      difficulty: TIER_ORDER[index],
      label: str(raw, "label"),
      target_rate: rate(raw, "target_rate"),
      actual_rate: nullableRate(raw, "actual_rate"),
      deviation: nullableRate(raw, "deviation"),
      answered: intCount(raw, "answered"),
    };
  });
  return {
    sample_count: intCount(value, "sample_count"),
    mean_abs_deviation: nullableRate(value, "mean_abs_deviation"),
    tiers,
  };
}

function parseConfig(value: unknown): UsageConfigItem {
  if (!isRecord(value)) throw invalid();
  return {
    key: str(value, "key"),
    label: str(value, "label"),
    value: str(value, "value"),
    description: str(value, "description"),
  };
}

export function parseAdminUsage(raw: unknown): AdminUsage {
  if (!isRecord(raw)) throw invalid();
  return {
    window: parseWindow(raw.window),
    month: parseMonth(raw.month),
    by_feature: list(raw, "by_feature").map(parseFeature),
    by_model: list(raw, "by_model").map(parseModel),
    generation: parseGeneration(raw.generation),
    calibration: parseCalibration(raw.calibration),
    config: list(raw, "config").map(parseConfig),
  };
}

export async function getAdminUsage(days: UsageDays = 30): Promise<AdminUsage> {
  const raw = await apiClient.request<unknown>(`/admin/usage?days=${days}`);
  return parseAdminUsage(raw);
}
