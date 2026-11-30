import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "./client";
import type {
  AgentRunDetail,
  AgentRunListResponse,
  AgentRunLogsResponse,
  ManuscriptDetail,
  WorkflowType,
} from "./types";

export const agentQueryKeys = {
  runs: (projectId: string) => ["agentRuns", projectId] as const,
  runDetail: (runId: string) => ["agentRunDetail", runId] as const,
  runLogs: (runId: string) => ["agentRunLogs", runId] as const,
};

export function useAgentRunsQuery(projectId: string | undefined) {
  return useQuery({
    queryKey: agentQueryKeys.runs(projectId ?? ""),
    queryFn: () => apiRequest<AgentRunListResponse>(`/api/projects/${projectId}/agents/runs`),
    enabled: Boolean(projectId),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      return items.some((r) => r.status === "queued" || r.status === "running") ? 2500 : false;
    },
  });
}

export function useAgentRunDetailQuery(runId: string | undefined) {
  return useQuery({
    queryKey: agentQueryKeys.runDetail(runId ?? ""),
    queryFn: () => apiRequest<AgentRunDetail>(`/api/agent-runs/${runId}`),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "queued" || status === "running" ? 2000 : false;
    },
  });
}

export function useAgentRunLogsQuery(runId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: agentQueryKeys.runLogs(runId ?? ""),
    queryFn: () => apiRequest<AgentRunLogsResponse>(`/api/agent-runs/${runId}/logs`),
    enabled: Boolean(runId) && enabled,
  });
}

export function useLaunchAgentRunMutation(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      workflow_type: WorkflowType;
      request_text: string;
      document_ids?: string[];
      provider?: string;
      execute_async?: boolean;
      require_approval?: boolean;
    }) =>
      apiRequest<AgentRunDetail>(`/api/projects/${projectId}/agents/runs`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: agentQueryKeys.runs(projectId) });
      qc.setQueryData(agentQueryKeys.runDetail(data.id), data);
      void qc.invalidateQueries({ queryKey: ["comparisons", projectId] });
      void qc.invalidateQueries({ queryKey: ["insights", projectId] });
    },
  });
}

export function useApproveAgentRunMutation(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) =>
      apiRequest<AgentRunDetail>(`/api/agent-runs/${runId}/approve`, { method: "POST" }),
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: agentQueryKeys.runs(projectId) });
      qc.setQueryData(agentQueryKeys.runDetail(data.id), data);
      void qc.invalidateQueries({ queryKey: ["comparisons", projectId] });
      void qc.invalidateQueries({ queryKey: ["insights", projectId] });
    },
  });
}

export function useCancelAgentRunMutation(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) =>
      apiRequest<AgentRunDetail>(`/api/agent-runs/${runId}/cancel`, { method: "POST" }),
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: agentQueryKeys.runs(projectId) });
      qc.setQueryData(agentQueryKeys.runDetail(data.id), data);
    },
  });
}

export function useDraftLiteratureReviewMutation(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      topic: string;
      document_ids?: string[];
      manuscript_id?: string;
      title?: string;
      provider?: string;
    }) =>
      apiRequest<{ manuscript: ManuscriptDetail; agent_run: AgentRunDetail }>(
        `/api/projects/${projectId}/manuscripts/draft-review`,
        {
          method: "POST",
          body: JSON.stringify(payload),
        }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["manuscripts", projectId] });
      void qc.invalidateQueries({ queryKey: agentQueryKeys.runs(projectId) });
    },
  });
}
