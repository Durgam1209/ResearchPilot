import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "./client";
import type {
  AskQuestionResponse,
  ConversationDetail,
  ConversationListResponse,
  NoteItem,
  PaperSummaryResponse,
  ProvidersStatusResponse,
  ScopeMode,
} from "./types";

export const intelligenceQueryKeys = {
  providers: ["aiProviders"] as const,
  conversations: (projectId: string) => ["conversations", projectId] as const,
  conversation: (conversationId: string) => ["conversation", conversationId] as const,
};

export function useProvidersStatusQuery() {
  return useQuery({
    queryKey: intelligenceQueryKeys.providers,
    queryFn: () => apiRequest<ProvidersStatusResponse>("/api/ai/providers"),
    retry: 1,
  });
}

export function useConversationsQuery(projectId: string | undefined) {
  return useQuery({
    queryKey: intelligenceQueryKeys.conversations(projectId ?? ""),
    queryFn: () =>
      apiRequest<ConversationListResponse>(`/api/projects/${projectId}/conversations`),
    enabled: Boolean(projectId),
  });
}

export function useConversationDetailQuery(conversationId: string | undefined) {
  return useQuery({
    queryKey: intelligenceQueryKeys.conversation(conversationId ?? ""),
    queryFn: () => apiRequest<ConversationDetail>(`/api/conversations/${conversationId}`),
    enabled: Boolean(conversationId),
  });
}

export function useCreateConversationMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      title?: string | null;
      mode: ScopeMode;
      document_ids: string[];
    }) =>
      apiRequest<ConversationDetail>(`/api/projects/${projectId}/conversations`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (created) => {
      queryClient.setQueryData(intelligenceQueryKeys.conversation(created.id), created);
      void queryClient.invalidateQueries({
        queryKey: intelligenceQueryKeys.conversations(projectId),
      });
    },
  });
}

export function useDeleteConversationMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (conversationId: string) =>
      apiRequest<void>(`/api/conversations/${conversationId}`, {
        method: "DELETE",
      }),
    onSuccess: (_data, conversationId) => {
      queryClient.removeQueries({
        queryKey: intelligenceQueryKeys.conversation(conversationId),
      });
      void queryClient.invalidateQueries({
        queryKey: intelligenceQueryKeys.conversations(projectId),
      });
    },
  });
}

export function useAskQuestionMutation(projectId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      conversationId,
      content,
      provider,
      model,
    }: {
      conversationId: string;
      content: string;
      provider?: string;
      model?: string;
    }) =>
      apiRequest<AskQuestionResponse>(`/api/conversations/${conversationId}/messages`, {
        method: "POST",
        body: JSON.stringify({ content, provider, model }),
      }),
    onSuccess: (_data, variables) => {
      void queryClient.invalidateQueries({
        queryKey: intelligenceQueryKeys.conversation(variables.conversationId),
      });
      void queryClient.invalidateQueries({
        queryKey: intelligenceQueryKeys.conversations(projectId),
      });
    },
  });
}

export function useSummarizePaperMutation(documentId: string) {
  return useMutation({
    mutationFn: (payload?: { provider?: string; model?: string }) =>
      apiRequest<PaperSummaryResponse>(`/api/documents/${documentId}/summarize`, {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }),
  });
}

export function useSaveProjectNoteMutation(projectId: string) {
  return useMutation({
    mutationFn: (payload: { title?: string | null; content: string }) =>
      apiRequest<NoteItem>(`/api/projects/${projectId}/notes`, {
        method: "POST",
        body: JSON.stringify(payload),
      }),
  });
}
