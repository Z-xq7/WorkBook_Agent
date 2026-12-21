export type AttributionConclusion =
  | "prerequisite_weak"
  | "self_weak"
  | "insufficient_data"
  | "not_triggered";

export interface AttributionEvidence {
  kp_id: string;
  kp_name: string;
  role: "current" | "prerequisite";
  bloom_level: string;
  mastery: number | null;
  mastery_degraded: boolean;
  recent_accuracy: number | null;
  recent_sample_count: number;
  relation_strength: number | null;
}

export interface AttributionResult {
  version: 1;
  conclusion: AttributionConclusion;
  suspect_kp_id: string | null;
  current_kp_id: string;
  bloom_level: string;
  thresholds: {
    intervention: number;
    attribution: number;
  };
  reason: string;
  computed_at: string;
  evidence: AttributionEvidence[];
}
