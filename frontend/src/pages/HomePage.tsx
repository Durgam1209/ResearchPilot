import { useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  FolderKanban,
  Plus,
  RefreshCw,
  Server,
} from "lucide-react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "../api/client";
import { useAttentionJobsQuery } from "../api/documents";
import { useProjectsQuery, useSystemStatusQuery } from "../api/projects";
import type { ProcessingJob } from "../api/types";
import { CreateProjectDialog } from "../components/projects/CreateProjectDialog";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Panel } from "../components/ui/Panel";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/StateBlock";

function formatUtcDate(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

export function HomePage() {
  const [createOpen, setCreateOpen] = useState(false);
  const queryClient = useQueryClient();
  const projectsQuery = useProjectsQuery("active");
  const systemQuery = useSystemStatusQuery();
  const attentionJobsQuery = useAttentionJobsQuery();

  const retryMutation = useMutation({
    mutationFn: (jobId: string) =>
      apiRequest<ProcessingJob>(`/api/jobs/${jobId}/retry`, { method: "POST" }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["attentionJobs"] });
      void queryClient.invalidateQueries({ queryKey: ["systemStatus"] });
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });

  const projects = projectsQuery.data?.items ?? [];
  const recentProjects = projects.slice(0, 5);
  const attentionJobs = attentionJobsQuery.data?.items ?? [];

  return (
    <div className="rp-stack" style={{ gap: 24 }}>
      <div className="rp-page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="rp-page-title">Research Workspace</h1>
          <p className="rp-page-subtitle">
            Organize research questions, project literature, and traceable evidence in a calm,
            local-first environment.
          </p>
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <Link to="/projects">
            <Button variant="secondary">All projects</Button>
          </Link>
          <Button variant="primary" onClick={() => setCreateOpen(true)}>
            <Plus size={16} />
            Create project
          </Button>
        </div>
      </div>

      <div className="rp-grid-2">
        <Panel
          title="Active projects"
          actions={
            <Link
              to="/projects"
              style={{
                fontSize: 13,
                fontWeight: 500,
                color: "var(--accent)",
                display: "inline-flex",
                alignItems: "center",
                gap: 4,
              }}
            >
              Manage all <ArrowRight size={14} />
            </Link>
          }
          noPadding
        >
          {projectsQuery.isLoading ? (
            <LoadingState label="Loading your research projects..." />
          ) : projectsQuery.isError ? (
            <ErrorState
              message={projectsQuery.error.message}
              onRetry={() => void projectsQuery.refetch()}
            />
          ) : recentProjects.length === 0 ? (
            <EmptyState
              icon={<FolderKanban size={18} />}
              title="No research projects yet"
              description="Create your first project to define a research objective and scope future papers, notes, and analysis."
              action={
                <Button variant="primary" size="sm" onClick={() => setCreateOpen(true)}>
                  <Plus size={14} />
                  Create your first project
                </Button>
              }
            />
          ) : (
            <div>
              {recentProjects.map((project, index) => (
                <Link
                  key={project.id}
                  to={`/projects/${project.id}`}
                  style={{
                    display: "flex",
                    alignItems: "flex-start",
                    justifyContent: "space-between",
                    gap: 12,
                    padding: "14px 18px",
                    borderBottom:
                      index === recentProjects.length - 1
                        ? "none"
                        : "1px solid var(--border-subtle)",
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, color: "var(--text-primary)" }}>
                      {project.name}
                    </div>
                    <div
                      style={{
                        fontSize: 13,
                        color: "var(--text-secondary)",
                        marginTop: 2,
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                        maxWidth: 420,
                      }}
                    >
                      {project.research_objective || project.description || "No objective recorded yet."}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>
                      {project.research_questions.length} research question
                      {project.research_questions.length === 1 ? "" : "s"} · Updated{" "}
                      {formatUtcDate(project.updated_at)}
                    </div>
                  </div>
                  <Badge tone="active">Active</Badge>
                </Link>
              ))}
            </div>
          )}
        </Panel>

        <Panel
          title="Environment & foundation status"
          actions={
            <Link to="/settings" style={{ fontSize: 13, fontWeight: 500, color: "var(--accent)" }}>
              Diagnostics
            </Link>
          }
        >
          {systemQuery.isLoading ? (
            <LoadingState label="Checking backend & worker status..." />
          ) : systemQuery.isError ? (
            <ErrorState
              title="Backend API unreachable"
              message={systemQuery.error.message}
              onRetry={() => void systemQuery.refetch()}
            />
          ) : (
            <div className="rp-stack" style={{ gap: 14 }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8, fontWeight: 500 }}>
                  <Database size={15} color="var(--text-secondary)" />
                  SQLite persistence
                </span>
                <Badge tone={systemQuery.data?.database_status === "connected" ? "ok" : "error"}>
                  <CheckCircle2 size={12} />
                  {systemQuery.data?.database_status === "connected" ? "Connected" : "Error"}
                </Badge>
              </div>

              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8, fontWeight: 500 }}>
                  <Server size={15} color="var(--text-secondary)" />
                  Background job queue
                </span>
                <span className="rp-mono" style={{ color: "var(--text-secondary)" }}>
                  {systemQuery.data?.worker_queue.queued ?? 0} queued ·{" "}
                  {systemQuery.data?.worker_queue.running ?? 0} running
                </span>
              </div>

              <div
                style={{
                  padding: "12px 14px",
                  borderRadius: "var(--radius-sm)",
                  background: "var(--bg-subtle)",
                  border: "1px solid var(--border-subtle)",
                  fontSize: 13,
                  color: "var(--text-secondary)",
                }}
              >
                <div style={{ fontWeight: 600, color: "var(--text-primary)", marginBottom: 4 }}>
                  Release 1 literature workspace active
                </div>
                Project isolation, PDF upload &amp; PyMuPDF extraction, PDF.js reader with notes &amp;
                highlights, SQLite FTS5 search, and evidence-backed AI Q&amp;A are live.
              </div>
            </div>
          )}
        </Panel>
      </div>

      <Panel
        title={`Processing jobs requiring attention (${attentionJobs.length})`}
        noPadding={attentionJobs.length > 0}
      >
        {attentionJobsQuery.isLoading ? (
          <LoadingState label="Checking background jobs..." />
        ) : attentionJobsQuery.isError ? (
          <ErrorState
            message={attentionJobsQuery.error.message}
            onRetry={() => void attentionJobsQuery.refetch()}
          />
        ) : attentionJobs.length === 0 ? (
          <div style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--text-secondary)", fontSize: 13 }}>
            <CheckCircle2 size={16} color="var(--success-text)" />
            <span>No queued or failed extraction jobs right now. Failed or stalled PDF jobs will appear here with a Retry button.</span>
          </div>
        ) : (
          <div>
            {attentionJobs.map((job, idx) => (
              <div
                key={job.id}
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 12,
                  padding: "12px 18px",
                  borderBottom:
                    idx === attentionJobs.length - 1 ? "none" : "1px solid var(--border-subtle)",
                }}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    {job.status === "failed" && (
                      <AlertTriangle size={15} color="var(--danger-text)" />
                    )}
                    <Link
                      to={`/projects/${job.project_id}/literature`}
                      style={{ fontWeight: 600, color: "var(--accent)" }}
                    >
                      {job.document_title || job.job_type}
                    </Link>
                    <Badge tone={job.status === "failed" ? "error" : "warning"}>
                      {job.status}
                    </Badge>
                    <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                      {job.project_name}
                    </span>
                  </div>
                  {job.error_message && (
                    <div style={{ fontSize: 12.5, color: "var(--danger-text)", marginTop: 4 }}>
                      {job.error_message}
                    </div>
                  )}
                </div>

                {job.status === "failed" && (
                  <Button
                    variant="secondary"
                    size="sm"
                    loading={retryMutation.isPending}
                    onClick={() => retryMutation.mutate(job.id)}
                  >
                    <RefreshCw size={13} /> Retry
                  </Button>
                )}
              </div>
            ))}
          </div>
        )}
      </Panel>

      <CreateProjectDialog open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}
