import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "./client";
import type {
  DocumentItem,
  DocumentSearchResponse,
  HighlightColor,
  HighlightItem,
  HighlightListResponse,
  NoteItem,
  NoteListResponse,
} from "./types";

export const readerQueryKeys = {
  document: (documentId: string) => ["document", documentId] as const,
  page: (documentId: string, pageNumber: number) =>
    ["documentPage", documentId, pageNumber] as const,
  search: (documentId: string, query: string) =>
    ["documentSearch", documentId, query] as const,
  highlights: (documentId: string) => ["documentHighlights", documentId] as const,
  notes: (documentId: string) => ["documentNotes", documentId] as const,
};

export function useDocumentQuery(documentId: string | undefined) {
  return useQuery({
    queryKey: readerQueryKeys.document(documentId ?? ""),
    queryFn: () => apiRequest<DocumentItem>(`/api/documents/${documentId}`),
    enabled: Boolean(documentId),
  });
}

export function useDocumentSearchQuery(documentId: string | undefined, query: string) {
  const trimmed = query.trim();
  return useQuery({
    queryKey: readerQueryKeys.search(documentId ?? "", trimmed),
    queryFn: () =>
      apiRequest<DocumentSearchResponse>(
        `/api/documents/${documentId}/search?q=${encodeURIComponent(trimmed)}`
      ),
    enabled: Boolean(documentId) && trimmed.length > 0,
  });
}

export function useDocumentHighlightsQuery(documentId: string | undefined) {
  return useQuery({
    queryKey: readerQueryKeys.highlights(documentId ?? ""),
    queryFn: () => apiRequest<HighlightListResponse>(`/api/documents/${documentId}/highlights`),
    enabled: Boolean(documentId),
  });
}

export function useCreateHighlightMutation(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      page_index: number;
      selected_text: string;
      start_offset?: number | null;
      end_offset?: number | null;
      color?: HighlightColor;
      note?: string | null;
    }) =>
      apiRequest<HighlightItem>(`/api/documents/${documentId}/highlights`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: readerQueryKeys.highlights(documentId) });
    },
  });
}

export function useDeleteHighlightMutation(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (highlightId: string) =>
      apiRequest<void>(`/api/highlights/${highlightId}`, {
        method: "DELETE",
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: readerQueryKeys.highlights(documentId) });
    },
  });
}

export function useDocumentNotesQuery(documentId: string | undefined) {
  return useQuery({
    queryKey: readerQueryKeys.notes(documentId ?? ""),
    queryFn: () => apiRequest<NoteListResponse>(`/api/documents/${documentId}/notes`),
    enabled: Boolean(documentId),
  });
}

export function useCreateDocumentNoteMutation(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      title?: string | null;
      content: string;
      page_index?: number | null;
    }) =>
      apiRequest<NoteItem>(`/api/documents/${documentId}/notes`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: readerQueryKeys.notes(documentId) });
    },
  });
}

export function useUpdateNoteMutation(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      noteId,
      payload,
    }: {
      noteId: string;
      payload: { title?: string | null; content?: string };
    }) =>
      apiRequest<NoteItem>(`/api/notes/${noteId}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: readerQueryKeys.notes(documentId) });
    },
  });
}

export function useDeleteNoteMutation(documentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (noteId: string) =>
      apiRequest<void>(`/api/notes/${noteId}`, {
        method: "DELETE",
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: readerQueryKeys.notes(documentId) });
    },
  });
}
