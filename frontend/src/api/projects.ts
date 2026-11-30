import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, setStoredSessionToken } from "./client";
import type {
  AuthSessionResponse,
  AuthStatusResponse,
  HealthResponse,
  InferenceTelemetryResponse,
  Project,
  ProjectCreateInput,
  ProjectListResponse,
  ProjectStatus,
  ProjectUpdateInput,
  SystemStatusResponse,
  UserPreferences,
} from "./types";

export const queryKeys = {
  health: ["health"] as const,
  systemStatus: ["systemStatus"] as const,
  inferenceTelemetry: ["inferenceTelemetry"] as const,
  authStatus: ["authStatus"] as const,
  userPreferences: ["userPreferences"] as const,
  projects: (status: ProjectStatus | "all", search: string) =>
    ["projects", status, search] as const,
  project: (id: string) => ["project", id] as const,
};

export function useHealthQuery() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: () => apiRequest<HealthResponse>("/api/health"),
    refetchInterval: 30_000,
    retry: 1,
  });
}

export function useSystemStatusQuery() {
  return useQuery({
    queryKey: queryKeys.systemStatus,
    queryFn: () => apiRequest<SystemStatusResponse>("/api/system/status"),
    retry: 1,
  });
}

export function useInferenceTelemetryQuery() {
  return useQuery({
    queryKey: queryKeys.inferenceTelemetry,
    queryFn: () => apiRequest<InferenceTelemetryResponse>("/api/system/inference-telemetry"),
    retry: 1,
  });
}

export function useProjectsQuery(status: ProjectStatus | "all" = "active", search = "") {
  const params = new URLSearchParams({ status });
  if (search.trim()) {
    params.set("search", search.trim());
  }
  return useQuery({
    queryKey: queryKeys.projects(status, search.trim()),
    queryFn: () => apiRequest<ProjectListResponse>(`/api/projects?${params.toString()}`),
  });
}

export function useProjectQuery(projectId: string | undefined) {
  return useQuery({
    queryKey: queryKeys.project(projectId ?? ""),
    queryFn: () => apiRequest<Project>(`/api/projects/${projectId}`),
    enabled: Boolean(projectId),
  });
}

export function useCreateProjectMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: ProjectCreateInput) =>
      apiRequest<Project>("/api/projects", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (created) => {
      queryClient.setQueryData(queryKeys.project(created.id), created);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });
}

export function useUpdateProjectMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: ProjectUpdateInput) =>
      apiRequest<Project>(`/api/projects/${projectId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.project(updated.id), updated);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });
}

export function useDeleteProjectMutation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (projectId: string) =>
      apiRequest<void>(`/api/projects/${projectId}`, {
        method: "DELETE",
      }),
    onSuccess: (_data, projectId) => {
      queryClient.removeQueries({ queryKey: queryKeys.project(projectId) });
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
    },
  });
}

export function useAuthStatusQuery() {
  return useQuery({
    queryKey: queryKeys.authStatus,
    queryFn: () => apiRequest<AuthStatusResponse>("/api/auth/me"),
    retry: 1,
  });
}

export function useUserPreferencesQuery() {
  return useQuery({
    queryKey: queryKeys.userPreferences,
    queryFn: () => apiRequest<UserPreferences>("/api/users/me/preferences"),
    retry: 1,
  });
}

export function useUpdateUserPreferencesMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: Partial<UserPreferences>) =>
      apiRequest<UserPreferences>("/api/users/me/preferences", {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: (prefs) => {
      qc.setQueryData(queryKeys.userPreferences, prefs);
      void qc.invalidateQueries({ queryKey: queryKeys.authStatus });
    },
  });
}

export function useLoginMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { email: string; password: string }) =>
      apiRequest<AuthSessionResponse>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (res) => {
      setStoredSessionToken(res.token);
      void qc.invalidateQueries();
    },
  });
}

export function useRegisterMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { display_name: string; email: string; password: string }) =>
      apiRequest<AuthSessionResponse>("/api/auth/register", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (res) => {
      setStoredSessionToken(res.token);
      void qc.invalidateQueries();
    },
  });
}

export function useLogoutMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiRequest<void>("/api/auth/logout", { method: "POST" }),
    onSuccess: () => {
      setStoredSessionToken(null);
      void qc.invalidateQueries();
    },
  });
}
