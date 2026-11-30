import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "./client";
import type {
  CandidateStatus,
  PaperAnalysisResponse,
  PaperComparisonListResponse,
  PaperComparisonResponse,
  Project,
  ResearchCandidateItem,
  ResearchCandidateListResponse,
} from "./types";

export const release2QueryKeys = {
  analysis: (documentId: string) => ["paperAnalysis", documentId] as const,
  comparisons: (projectId: string) => ["comparisons", projectId] as const,
  insights: (projectId: string) => ["insights", projectId] as const,
};

export function useDocumentAnalysisQuery(documentId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: release2QueryKeys.analysis(documentId ?? ""),
    queryFn: () => apiRequest<PaperAnalysisResponse | null>(`/api/documents/${documentId}/analysis`),
    enabled: Boolean(documentId) && enabled,
  });
}

export function useAnalyzeDocumentMutation(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload?: { provider?: string; model?: string; refresh?: boolean }) =>
      apiRequest<PaperAnalysisResponse>(`/api/documents/${documentId}/analyze`, {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(release2QueryKeys.analysis(documentId), data);
    },
  });
}

export function useComparisonsQuery(projectId: string | undefined) {
  return useQuery({
    queryKey: release2QueryKeys.comparisons(projectId ?? ""),
    queryFn: () =>
      apiRequest<PaperComparisonListResponse>(`/api/projects/${projectId}/comparisons`),
    enabled: Boolean(projectId),
  });
}

export function useComparePapersMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      document_ids: string[];
      title?: string | null;
      provider?: string;
      refresh?: boolean;
    }) =>
      apiRequest<PaperComparisonResponse>(`/api/projects/${projectId}/compare`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release2QueryKeys.comparisons(projectId) });
    },
  });
}

export function useDeleteComparisonMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (comparisonId: string) =>
      apiRequest<void>(`/api/comparisons/${comparisonId}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release2QueryKeys.comparisons(projectId) });
    },
  });
}

export function useInsightsQuery(projectId: string | undefined) {
  return useQuery({
    queryKey: release2QueryKeys.insights(projectId ?? ""),
    queryFn: () =>
      apiRequest<ResearchCandidateListResponse>(`/api/projects/${projectId}/insights`),
    enabled: Boolean(projectId),
  });
}

export function useDiscoverInsightsMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: { document_ids: string[]; provider?: string }) =>
      apiRequest<ResearchCandidateListResponse>(`/api/projects/${projectId}/insights/discover`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release2QueryKeys.insights(projectId) });
    },
  });
}

export function useUpdateInsightMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      candidateId,
      payload,
    }: {
      candidateId: string;
      payload: {
        status?: CandidateStatus;
        title?: string;
        description?: string;
        reviewer_note?: string | null;
      };
    }) =>
      apiRequest<ResearchCandidateItem>(`/api/insights/${candidateId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release2QueryKeys.insights(projectId) });
    },
  });
}

export function useDeleteInsightMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (candidateId: string) =>
      apiRequest<void>(`/api/insights/${candidateId}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release2QueryKeys.insights(projectId) });
    },
  });
}

export function usePromoteInsightMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (candidateId: string) =>
      apiRequest<Project>(`/api/insights/${candidateId}/promote-question`, {
        method: "POST",
      }),
    onSuccess: (updatedProject) => {
      queryClient.setQueryData(["project", projectId], updatedProject);
      void queryClient.invalidateQueries({ queryKey: release2QueryKeys.insights(projectId) });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });
}
