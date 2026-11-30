import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "./client";
import type {
  BackupListResponse,
  BackupRestoreResponse,
  BackupSnapshotItem,
  FigureKind,
  ManuscriptDetail,
  ManuscriptListResponse,
  ManuscriptStatus,
  MemberRole,
  ProjectMemberItem,
  ProjectMemberListResponse,
  SectionType,
  UserItem,
  UserListResponse,
} from "./types";

export const release4QueryKeys = {
  users: ["users"] as const,
  members: (projectId: string) => ["projectMembers", projectId] as const,
  manuscripts: (projectId: string) => ["manuscripts", projectId] as const,
  manuscriptDetail: (manuscriptId: string) => ["manuscriptDetail", manuscriptId] as const,
  backups: ["systemBackups"] as const,
};

function actorHeaders(actingUserId?: string): HeadersInit | undefined {
  return actingUserId ? { "X-User-Id": actingUserId } : undefined;
}

export function useUsersQuery() {
  return useQuery({
    queryKey: release4QueryKeys.users,
    queryFn: () => apiRequest<UserListResponse>("/api/users"),
  });
}

export function useCreateUserMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { display_name: string; email?: string | null }) =>
      apiRequest<UserItem>("/api/users", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.users });
    },
  });
}

export function useProjectMembersQuery(projectId: string | undefined, actingUserId?: string) {
  return useQuery({
    queryKey: [...release4QueryKeys.members(projectId ?? ""), actingUserId ?? "local"],
    queryFn: () =>
      apiRequest<ProjectMemberListResponse>(`/api/projects/${projectId}/members`, {
        headers: actorHeaders(actingUserId),
      }),
    enabled: Boolean(projectId),
  });
}

export function useAddProjectMemberMutation(projectId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { user_id: string; role: MemberRole }) =>
      apiRequest<ProjectMemberItem>(`/api/projects/${projectId}/members`, {
        method: "POST",
        headers: actorHeaders(actingUserId),
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.members(projectId) });
    },
  });
}

export function useUpdateProjectMemberMutation(projectId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: MemberRole }) =>
      apiRequest<ProjectMemberItem>(`/api/projects/${projectId}/members/${userId}`, {
        method: "PATCH",
        headers: actorHeaders(actingUserId),
        body: JSON.stringify({ role }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.members(projectId) });
    },
  });
}

export function useRemoveProjectMemberMutation(projectId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) =>
      apiRequest<void>(`/api/projects/${projectId}/members/${userId}`, {
        method: "DELETE",
        headers: actorHeaders(actingUserId),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.members(projectId) });
    },
  });
}

export function useManuscriptsQuery(projectId: string | undefined, actingUserId?: string) {
  return useQuery({
    queryKey: [...release4QueryKeys.manuscripts(projectId ?? ""), actingUserId ?? "local"],
    queryFn: () =>
      apiRequest<ManuscriptListResponse>(`/api/projects/${projectId}/manuscripts`, {
        headers: actorHeaders(actingUserId),
      }),
    enabled: Boolean(projectId),
  });
}

export function useManuscriptDetailQuery(manuscriptId: string | undefined, actingUserId?: string) {
  return useQuery({
    queryKey: [...release4QueryKeys.manuscriptDetail(manuscriptId ?? ""), actingUserId ?? "local"],
    queryFn: () =>
      apiRequest<ManuscriptDetail>(`/api/manuscripts/${manuscriptId}`, {
        headers: actorHeaders(actingUserId),
      }),
    enabled: Boolean(manuscriptId),
  });
}

export function useCreateManuscriptMutation(projectId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      title: string;
      target_venue?: string | null;
      include_starter_sections?: boolean;
    }) =>
      apiRequest<ManuscriptDetail>(`/api/projects/${projectId}/manuscripts`, {
        method: "POST",
        headers: actorHeaders(actingUserId),
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscripts(projectId) });
    },
  });
}

export function useUpdateManuscriptMutation(projectId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      manuscriptId,
      payload,
    }: {
      manuscriptId: string;
      payload: { title?: string; target_venue?: string | null; status?: ManuscriptStatus };
    }) =>
      apiRequest<ManuscriptDetail>(`/api/manuscripts/${manuscriptId}`, {
        method: "PATCH",
        headers: actorHeaders(actingUserId),
        body: JSON.stringify(payload),
      }),
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscripts(projectId) });
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscriptDetail(data.id) });
    },
  });
}

export function useDeleteManuscriptMutation(projectId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (manuscriptId: string) =>
      apiRequest<void>(`/api/manuscripts/${manuscriptId}`, {
        method: "DELETE",
        headers: actorHeaders(actingUserId),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscripts(projectId) });
    },
  });
}

export function useAddSectionMutation(manuscriptId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { section_type: SectionType; title: string; content?: string }) =>
      apiRequest<ManuscriptDetail>(`/api/manuscripts/${manuscriptId}/sections`, {
        method: "POST",
        headers: actorHeaders(actingUserId),
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscriptDetail(manuscriptId) });
    },
  });
}

export function useUpdateSectionMutation(manuscriptId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      sectionId,
      payload,
    }: {
      sectionId: string;
      payload: { title?: string; content?: string; position?: number };
    }) =>
      apiRequest<ManuscriptDetail>(`/api/manuscript-sections/${sectionId}`, {
        method: "PATCH",
        headers: actorHeaders(actingUserId),
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscriptDetail(manuscriptId) });
    },
  });
}

export function useDeleteSectionMutation(manuscriptId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (sectionId: string) =>
      apiRequest<ManuscriptDetail>(`/api/manuscript-sections/${sectionId}`, {
        method: "DELETE",
        headers: actorHeaders(actingUserId),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscriptDetail(manuscriptId) });
    },
  });
}

export function useAddFigureMutation(manuscriptId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: {
      kind: FigureKind;
      label: string;
      caption: string;
      experiment_id?: string | null;
      dataset_id?: string | null;
      content_markdown?: string | null;
    }) =>
      apiRequest<ManuscriptDetail>(`/api/manuscripts/${manuscriptId}/figures`, {
        method: "POST",
        headers: actorHeaders(actingUserId),
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscriptDetail(manuscriptId) });
    },
  });
}

export function useDeleteFigureMutation(manuscriptId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (figureId: string) =>
      apiRequest<ManuscriptDetail>(`/api/manuscript-figures/${figureId}`, {
        method: "DELETE",
        headers: actorHeaders(actingUserId),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscriptDetail(manuscriptId) });
    },
  });
}

export function useCreateRevisionMutation(manuscriptId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (payload: { label?: string | null; author_name?: string }) =>
      apiRequest<ManuscriptDetail>(`/api/manuscripts/${manuscriptId}/revisions`, {
        method: "POST",
        headers: actorHeaders(actingUserId),
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscriptDetail(manuscriptId) });
    },
  });
}

export function useRestoreRevisionMutation(manuscriptId: string, actingUserId?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (revisionId: string) =>
      apiRequest<ManuscriptDetail>(
        `/api/manuscripts/${manuscriptId}/revisions/${revisionId}/restore`,
        {
          method: "POST",
          headers: actorHeaders(actingUserId),
        }
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.manuscriptDetail(manuscriptId) });
    },
  });
}

export function useBackupsQuery() {
  return useQuery({
    queryKey: release4QueryKeys.backups,
    queryFn: () => apiRequest<BackupListResponse>("/api/system/backups"),
  });
}

export function useCreateBackupMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiRequest<BackupSnapshotItem>("/api/system/backups", { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: release4QueryKeys.backups });
    },
  });
}

export function useRestoreBackupMutation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (filename: string) =>
      apiRequest<BackupRestoreResponse>(
        `/api/system/backups/${encodeURIComponent(filename)}/restore`,
        {
          method: "POST",
          body: JSON.stringify({ confirm: true }),
        }
      ),
    onSuccess: () => {
      void qc.invalidateQueries();
    },
  });
}
