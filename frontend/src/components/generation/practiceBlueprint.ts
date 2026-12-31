export interface PracticeBlueprintSummary {
  subjectName: string;
  selectedPointNames: string[];
  totalCount: number;
  typeCounts: Array<{
    label: string;
    count: number;
  }>;
  difficultyLabel: string;
  bloomLabels: string[];
  ready: boolean;
}
