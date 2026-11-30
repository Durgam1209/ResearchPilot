import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, apiUpload } from "./client";
import type {
  ArtifactKind,
  DatasetItem,
  DatasetListResponse,
  DatasetRowsResponse,
  ExperimentArtifactItem,
  ExperimentDetail,
  ExperimentListResponse,
  ExperimentRunItem,
  ExperimentStatus,
  ResearchFindingItem,
  ResearchFindingListResponse,
  ResultsSummaryResponse,
  RunStatus,
  StatisticalAnalysisResponse,
  StatisticalTestType,
} from "./types";

export const release3QueryKeys = {
  datasets: (projectId: string) => ["datasets", projectId] as const,
  datasetRows: (datasetId: string, offset: number, limit: number) =>
    ["datasetRows", datasetId, offset, limit] as const,
  experiments: (projectId: string) => ["experiments", projectId] as const,
  experimentDetail: (experimentId: string) => ["experimentDetail", experimentId] as const,
  resultsSummary: (projectId: string) => ["resultsSummary", projectId] as const,
  findings: (projectId: string) => ["findings", projectId] as const,
};

export function useDatasetsQuery(projectId: string | undefined) {
  return useQuery({
    queryKey: release3QueryKeys.datasets(projectId ?? ""),
    queryFn: () => apiRequest<DatasetListResponse>(`/api/projects/${projectId}/datasets`),
    enabled: Boolean(projectId),
  });
}

export function useDatasetRowsQuery(datasetId: string | undefined, offset: number, limit = 25) {
  return useQuery({
    queryKey: release3QueryKeys.datasetRows(datasetId ?? "", offset, limit),
    queryFn: () =>
      apiRequest<DatasetRowsResponse>(
        `/api/datasets/${datasetId}/rows?offset=${offset}&limit=${limit}`
      ),
    enabled: Boolean(datasetId),
  });
}

export function useUploadDatasetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      file: File;
      name?: string;
      description?: string;
      source_url?: string;
      license?: string;
      onProgress?: (pct: number) => void;
    }) => {
      const formData = new FormData();
      formData.append("file", payload.file);
      if (payload.name?.trim()) formData.append("name", payload.name.trim());
      if (payload.description?.trim()) formData.append("description", payload.description.trim());
      if (payload.source_url?.trim()) formData.append("source_url", payload.source_url.trim());
      if (payload.license?.trim()) formData.append("license", payload.license.trim());
      return apiUpload<DatasetItem>(
        `/api/projects/${projectId}/datasets`,
        formData,
        payload.onProgress
      );
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.datasets(projectId) });
    },
  });
}

export function useUpdateDatasetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      datasetId,
      payload,
    }: {
      datasetId: string;
      payload: { name?: string; description?: string; source_url?: string; license?: string };
    }) =>
      apiRequest<DatasetItem>(`/api/datasets/${datasetId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.datasets(projectId) });
    },
  });
}

export function useDeleteDatasetMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (datasetId: string) =>
      apiRequest<void>(`/api/datasets/${datasetId}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.datasets(projectId) });
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.experiments(projectId) });
    },
  });
}

export function useExperimentsQuery(projectId: string | undefined) {
  return useQuery({
    queryKey: release3QueryKeys.experiments(projectId ?? ""),
    queryFn: () => apiRequest<ExperimentListResponse>(`/api/projects/${projectId}/experiments`),
    enabled: Boolean(projectId),
  });
}

export function useExperimentDetailQuery(experimentId: string | undefined) {
  return useQuery({
    queryKey: release3QueryKeys.experimentDetail(experimentId ?? ""),
    queryFn: () => apiRequest<ExperimentDetail>(`/api/experiments/${experimentId}`),
    enabled: Boolean(experimentId),
  });
}

export function useCreateExperimentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      name: string;
      hypothesis?: string | null;
      objective?: string | null;
      dataset_id?: string | null;
      configuration?: Record<string, unknown>;
      code_version?: string | null;
    }) =>
      apiRequest<ExperimentDetail>(`/api/projects/${projectId}/experiments`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.experiments(projectId) });
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.datasets(projectId) });
    },
  });
}

export function useUpdateExperimentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      experimentId,
      payload,
    }: {
      experimentId: string;
      payload: {
        name?: string;
        hypothesis?: string | null;
        objective?: string | null;
        dataset_id?: string | null;
        configuration?: Record<string, unknown>;
        code_version?: string | null;
        status?: ExperimentStatus;
      };
    }) =>
      apiRequest<ExperimentDetail>(`/api/experiments/${experimentId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: (_data, vars) => {
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.experiments(projectId) });
      void queryClient.invalidateQueries({
        queryKey: release3QueryKeys.experimentDetail(vars.experimentId),
      });
    },
  });
}

export function useDeleteExperimentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (experimentId: string) =>
      apiRequest<void>(`/api/experiments/${experimentId}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.experiments(projectId) });
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.resultsSummary(projectId) });
    },
  });
}

export function useCreateRunMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      experimentId,
      payload,
    }: {
      experimentId: string;
      payload: {
        execution_provider: string;
        status: RunStatus;
        notes?: string | null;
        metrics?: { metric_name: string; metric_value: number; step?: number | null }[];
      };
    }) =>
      apiRequest<ExperimentRunItem>(`/api/experiments/${experimentId}/runs`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (_data, vars) => {
      void queryClient.invalidateQueries({
        queryKey: release3QueryKeys.experimentDetail(vars.experimentId),
      });
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.experiments(projectId) });
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.resultsSummary(projectId) });
    },
  });
}

export function useRecordMetricsMutation(projectId: string, experimentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      runId,
      metrics,
    }: {
      runId: string;
      metrics: { metric_name: string; metric_value: number; step?: number | null }[];
    }) =>
      apiRequest<ExperimentRunItem>(`/api/runs/${runId}/metrics`, {
        method: "POST",
        body: JSON.stringify({ metrics }),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: release3QueryKeys.experimentDetail(experimentId),
      });
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.experiments(projectId) });
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.resultsSummary(projectId) });
    },
  });
}

export function useUploadArtifactMutation(experimentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      runId,
      file,
      kind,
    }: {
      runId: string;
      file: File;
      kind: ArtifactKind;
    }) => {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("kind", kind);
      return apiUpload<ExperimentArtifactItem>(`/api/runs/${runId}/artifacts`, formData);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: release3QueryKeys.experimentDetail(experimentId),
      });
    },
  });
}

export function useDeleteArtifactMutation(experimentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (artifactId: string) =>
      apiRequest<void>(`/api/artifacts/${artifactId}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: release3QueryKeys.experimentDetail(experimentId),
      });
    },
  });
}

export function useResultsSummaryQuery(projectId: string | undefined) {
  return useQuery({
    queryKey: release3QueryKeys.resultsSummary(projectId ?? ""),
    queryFn: () =>
      apiRequest<ResultsSummaryResponse>(`/api/projects/${projectId}/results/summary`),
    enabled: Boolean(projectId),
  });
}

export function useStatisticalAnalysisMutation(projectId: string) {
  return useMutation({
    mutationFn: (payload: {
      test_type: StatisticalTestType;
      metric_name: string;
      secondary_metric_name?: string | null;
      group_a_run_ids: string[];
      group_b_run_ids?: string[];
    }) =>
      apiRequest<StatisticalAnalysisResponse>(`/api/projects/${projectId}/results/analyze`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  });
}

export function useFindingsQuery(projectId: string | undefined) {
  return useQuery({
    queryKey: release3QueryKeys.findings(projectId ?? ""),
    queryFn: () =>
      apiRequest<ResearchFindingListResponse>(`/api/projects/${projectId}/findings`),
    enabled: Boolean(projectId),
  });
}

export function useCreateFindingMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      experiment_id: string;
      run_ids?: string[];
      title: string;
      summary: string;
      assumptions?: string | null;
      limitations?: string | null;
      statistical_test?: Record<string, unknown> | null;
      save_as_note?: boolean;
    }) =>
      apiRequest<ResearchFindingItem>(`/api/projects/${projectId}/findings`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.findings(projectId) });
      void queryClient.invalidateQueries({ queryKey: ["projectNotes", projectId] });
    },
  });
}

export function useDeleteFindingMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (findingId: string) =>
      apiRequest<void>(`/api/findings/${findingId}`, { method: "DELETE" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: release3QueryKeys.findings(projectId) });
    },
  });
}
