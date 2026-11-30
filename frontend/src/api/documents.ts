import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest, apiUpload, apiUrl } from "./client";
import type {
  AttentionJobListResponse,
  DocumentItem,
  DocumentListResponse,
  DocumentPagesResponse,
  DocumentUpdateInput,
  ProcessingJob,
  ProjectSearchResponse,
  RebuildIndexResponse,
  SearchMode,
} from "./types";

export interface DocumentFilters {
  extractionStatus?: string;
  readingStatus?: string;
  search?: string;
  sort?: "newest" | "oldest" | "title";
}

export const documentQueryKeys = {
  list: (projectId: string, filters: DocumentFilters = {}) =>
    [
      "documents",
      projectId,
      filters.extractionStatus ?? "all",
      filters.readingStatus ?? "all",
      filters.search ?? "",
      filters.sort ?? "newest",
    ] as const,
  pages: (documentId: string) => ["documentPages", documentId] as const,
  projectSearch: (projectId: string, query: string, offset: number, limit: number, mode = "lexical") =>
    ["projectSearch", projectId, query, offset, limit, mode] as const,
};

const IN_PROGRESS_STATUSES = new Set(["uploaded", "queued", "extracting", "indexing"]);

export function getDocumentFileUrl(documentId: string, download = false): string {
  return apiUrl(`/api/documents/${documentId}/file${download ? "?download=true" : ""}`);
}

export function useProjectDocumentsQuery(
  projectId: string | undefined,
  filters: DocumentFilters = {}
) {
  const params = new URLSearchParams();
  if (filters.extractionStatus && filters.extractionStatus !== "all") {
    params.set("extraction_status", filters.extractionStatus);
  }
  if (filters.readingStatus && filters.readingStatus !== "all") {
    params.set("reading_status", filters.readingStatus);
  }
  if (filters.search?.trim()) {
    params.set("search", filters.search.trim());
  }
  if (filters.sort) {
    params.set("sort", filters.sort);
  }
  const qs = params.toString();

  return useQuery({
    queryKey: documentQueryKeys.list(projectId ?? "", filters),
    queryFn: () =>
      apiRequest<DocumentListResponse>(
        `/api/projects/${projectId}/documents${qs ? `?${qs}` : ""}`
      ),
    enabled: Boolean(projectId),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      return items.some(
        (doc) =>
          IN_PROGRESS_STATUSES.has(doc.extraction_status) ||
          doc.latest_job?.status === "queued" ||
          doc.latest_job?.status === "running"
      )
        ? 2000
        : false;
    },
  });
}

export function useDocumentPagesQuery(documentId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: documentQueryKeys.pages(documentId ?? ""),
    queryFn: () => apiRequest<DocumentPagesResponse>(`/api/documents/${documentId}/pages`),
    enabled: Boolean(documentId) && enabled,
  });
}

export function uploadProjectPdf(
  projectId: string,
  file: File,
  options: { allowDuplicate?: boolean; onProgress?: (percent: number) => void } = {}
): Promise<DocumentItem> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("allow_duplicate", options.allowDuplicate ? "true" : "false");
  return apiUpload<DocumentItem>(
    `/api/projects/${projectId}/documents`,
    formData,
    options.onProgress
  );
}

export function useUpdateDocumentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      documentId,
      payload,
    }: {
      documentId: string;
      payload: DocumentUpdateInput;
    }) =>
      apiRequest<DocumentItem>(`/api/documents/${documentId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents", projectId] });
    },
  });
}

export function useDeleteDocumentMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (documentId: string) =>
      apiRequest<void>(`/api/documents/${documentId}`, {
        method: "DELETE",
      }),
    onSuccess: (_data, documentId) => {
      queryClient.removeQueries({ queryKey: documentQueryKeys.pages(documentId) });
      void queryClient.invalidateQueries({ queryKey: ["documents", projectId] });
    },
  });
}

export function useRetryJobMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) =>
      apiRequest<ProcessingJob>(`/api/jobs/${jobId}/retry`, {
        method: "POST",
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents", projectId] });
    },
  });
}

export function useRunDocumentOcrMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ documentId, forceAll = false }: { documentId: string; forceAll?: boolean }) =>
      apiRequest<ProcessingJob>(
        `/api/documents/${documentId}/ocr${forceAll ? "?force_all=true" : ""}`,
        { method: "POST" }
      ),
    onSuccess: (_job, vars) => {
      void queryClient.invalidateQueries({ queryKey: ["documents", projectId] });
      void queryClient.invalidateQueries({ queryKey: documentQueryKeys.pages(vars.documentId) });
      void queryClient.invalidateQueries({ queryKey: ["projectSearch", projectId] });
    },
  });
}

export function useProjectSearchQuery(
  projectId: string | undefined,
  query: string,
  offset = 0,
  limit = 15,
  mode: SearchMode = "lexical"
) {
  const trimmed = query.trim();
  return useQuery({
    queryKey: documentQueryKeys.projectSearch(projectId ?? "", trimmed, offset, limit, mode),
    queryFn: () =>
      apiRequest<ProjectSearchResponse>(
        `/api/projects/${projectId}/search?q=${encodeURIComponent(trimmed)}&limit=${limit}&offset=${offset}&mode=${mode}`
      ),
    enabled: Boolean(projectId) && trimmed.length > 0,
  });
}

export function useRebuildEmbeddingsMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<RebuildIndexResponse>(`/api/projects/${projectId}/search/rebuild-embeddings`, {
        method: "POST",
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["projectSearch", projectId] });
    },
  });
}

export function useAttentionJobsQuery() {
  return useQuery({
    queryKey: ["attentionJobs"] as const,
    queryFn: () => apiRequest<AttentionJobListResponse>("/api/jobs?status=attention&limit=10"),
    refetchInterval: 5000,
  });
}
