import { useState } from "react";
import { Archive, FolderKanban, Plus, RotateCcw, Search } from "lucide-react";
import { Link } from "react-router-dom";
import { apiRequest } from "../api/client";
import { queryKeys, useProjectsQuery } from "../api/projects";
import type { Project, ProjectStatus } from "../api/types";
import { CreateProjectDialog } from "../components/projects/CreateProjectDialog";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { Panel } from "../components/ui/Panel";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../components/ui/StateBlock";
import { useMutation, useQueryClient } from "@tanstack/react-query";

export function ProjectsPage() {
  const [statusFilter, setStatusFilter] = useState<ProjectStatus | "all">("active");
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [confirmTarget, setConfirmTarget] = useState<Project | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const queryClient = useQueryClient();
  const projectsQuery = useProjectsQuery(statusFilter, search);

  const toggleArchiveMutation = useMutation({
    mutationFn: (project: Project) => {
      const nextStatus: ProjectStatus = project.status === "active" ? "archived" : "active";
      return apiRequest<Project>(`/api/projects/${project.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus }),
      });
    },
    onSuccess: (updated) => {
      queryClient.setQueryData(queryKeys.project(updated.id), updated);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      setNotice(
        updated.status === "archived"
          ? `Archived "${updated.name}".`
          : `Restored "${updated.name}" to active projects.`
      );
      setConfirmTarget(null);
    },
  });

  const items = projectsQuery.data?.items ?? [];

  return (
    <div className="rp-stack" style={{ gap: 20 }}>
      <div className="rp-page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="rp-page-title">Research Projects</h1>
          <p className="rp-page-subtitle">
            Each project keeps its literature, extracted text, notes, and conversations isolated.
          </p>
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <Link to="/projects/new">
            <Button variant="secondary">Full page form</Button>
          </Link>
          <Button variant="primary" onClick={() => setCreateOpen(true)}>
            <Plus size={16} />
            New project
          </Button>
        </div>
      </div>

      {notice && (
        <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />
      )}
      {toggleArchiveMutation.error && (
        <NoticeBanner
          tone="error"
          message={toggleArchiveMutation.error.message}
          onDismiss={() => toggleArchiveMutation.reset()}
        />
      )}

      <Panel noPadding>
        <div
          style={{
            padding: "12px 16px",
            borderBottom: "1px solid var(--border-subtle)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
            flexWrap: "wrap",
          }}
        >
          <div className="rp-tabs" role="tablist" aria-label="Filter projects by status">
            {(["active", "archived", "all"] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                role="tab"
                aria-selected={statusFilter === tab}
                className={`rp-tab ${statusFilter === tab ? "active" : ""}`}
                onClick={() => setStatusFilter(tab)}
              >
                {tab === "active" ? "Active" : tab === "archived" ? "Archived" : "All"}
              </button>
            ))}
          </div>

          <div style={{ position: "relative", minWidth: 240, flex: "0 1 320px" }}>
            <Search
              size={15}
              style={{
                position: "absolute",
                left: 10,
                top: "50%",
                transform: "translateY(-50%)",
                color: "var(--text-muted)",
              }}
            />
            <input
              type="search"
              className="rp-input"
              style={{ paddingLeft: 32 }}
              placeholder="Search project name or objective..."
              aria-label="Search projects"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
        </div>

        {projectsQuery.isLoading ? (
          <LoadingState label="Loading projects..." />
        ) : projectsQuery.isError ? (
          <ErrorState
            message={projectsQuery.error.message}
            onRetry={() => void projectsQuery.refetch()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<FolderKanban size={18} />}
            title={search.trim() ? "No matching projects" : `No ${statusFilter === "all" ? "" : statusFilter + " "}projects`}
            description={
              search.trim()
                ? "Try clearing your search filter or switching tabs."
                : "Create a research project to begin structuring your literature and objectives."
            }
            action={
              !search.trim() ? (
                <Button variant="primary" size="sm" onClick={() => setCreateOpen(true)}>
                  <Plus size={14} />
                  Create project
                </Button>
              ) : undefined
            }
          />
        ) : (
          <div className="rp-table-wrap">
            <table className="rp-table">
              <thead>
                <tr>
                  <th>Project</th>
                  <th>Objective</th>
                  <th>Questions</th>
                  <th>Status</th>
                  <th>Updated</th>
                  <th style={{ textAlign: "right" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((project) => (
                  <tr key={project.id}>
                    <td>
                      <Link
                        to={`/projects/${project.id}`}
                        style={{ fontWeight: 600, color: "var(--accent)" }}
                      >
                        {project.name}
                      </Link>
                      {project.description && (
                        <div
                          style={{
                            fontSize: 12.5,
                            color: "var(--text-secondary)",
                            marginTop: 2,
                            maxWidth: 320,
                          }}
                        >
                          {project.description}
                        </div>
                      )}
                    </td>
                    <td style={{ maxWidth: 300, color: "var(--text-secondary)", fontSize: 13 }}>
                      {project.research_objective || "—"}
                    </td>
                    <td style={{ fontSize: 13 }}>{project.research_questions.length}</td>
                    <td>
                      <Badge tone={project.status}>
                        {project.status === "active" ? "Active" : "Archived"}
                      </Badge>
                    </td>
                    <td style={{ fontSize: 12.5, color: "var(--text-muted)", whiteSpace: "nowrap" }}>
                      {new Date(project.updated_at).toLocaleDateString()}
                    </td>
                    <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                      <div style={{ display: "inline-flex", gap: 6 }}>
                        <Link to={`/projects/${project.id}`}>
                          <Button variant="secondary" size="sm">
                            Open
                          </Button>
                        </Link>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setConfirmTarget(project)}
                          aria-label={
                            project.status === "active"
                              ? `Archive ${project.name}`
                              : `Restore ${project.name}`
                          }
                        >
                          {project.status === "active" ? (
                            <>
                              <Archive size={14} /> Archive
                            </>
                          ) : (
                            <>
                              <RotateCcw size={14} /> Restore
                            </>
                          )}
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <CreateProjectDialog open={createOpen} onClose={() => setCreateOpen(false)} />

      <ConfirmDialog
        open={Boolean(confirmTarget)}
        title={
          confirmTarget?.status === "active"
            ? `Archive "${confirmTarget.name}"?`
            : `Restore "${confirmTarget?.name}"?`
        }
        description={
          confirmTarget?.status === "active"
            ? "Archived projects are hidden from the active switcher but retain all records and can be restored anytime."
            : "This project will return to your active projects list and project switcher."
        }
        confirmLabel={confirmTarget?.status === "active" ? "Archive project" : "Restore project"}
        loading={toggleArchiveMutation.isPending}
        onCancel={() => setConfirmTarget(null)}
        onConfirm={() => {
          if (confirmTarget) {
            toggleArchiveMutation.mutate(confirmTarget);
          }
        }}
      />
    </div>
  );
}
