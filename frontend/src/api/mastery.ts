import { apiClient } from "./http";

export interface MasteryLevel {
  bloom_level: string;
  value: number;
  window_rate: number | null;
  version: number;
  answered_count: number;
  is_saturated: boolean;
  is_recommendation_candidate: boolean;
  is_attribution_candidate: boolean;
  updated_at: string | null;
}

export interface MasteryOverview {
  subjects: {
    id: string;
    code: string;
    name: string;
    knowledge_points: {
      id: string;
      code: string;
      name: string;
      chapter_id?: string;
      chapter_code?: string;
      chapter_name?: string;
      chapter_sort_order?: number;
      overall: number;
      answered_count: number;
      is_recommendation_candidate: boolean;
      levels: MasteryLevel[];
    }[];
  }[];
}

export interface MasteryHistory {
  items: {
    id: string;
    knowledge_point_id: string;
    knowledge_point_name: string;
    bloom_level: string;
    before_value: number;
    after_value: number;
    window_rate: number;
    is_positive: boolean;
    created_at: string;
  }[];
  total: number;
  page: number;
  size: number;
}

export function getMasteryOverview(): Promise<MasteryOverview> {
  return apiClient.request("/mastery");
}

export function getMasteryHistory(id: string, page = 1, size = 20): Promise<MasteryHistory> {
  return apiClient.request(`/mastery/${id}/history?page=${page}&size=${size}`);
}
