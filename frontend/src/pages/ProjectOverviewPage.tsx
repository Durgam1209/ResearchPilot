import { useState } from "react";
import {
  Archive,
  BarChart3,
  BookOpen,
  Database,
  Edit3,
  FlaskConical,
  RotateCcw,
  Sparkles,
  Trash2,
} from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useProjectDocumentsQuery } from "../api/documents";
import { useConversationsQuery } from "../api/intelligence";
import {
  useDeleteProjectMutation,
  useProjectQuery,
  useUpdateProjectMutation,
} from "../api/projects";
import { useDatasetsQuery, useExperimentsQuery } from "../api/release3";
import type { ProjectCreateInput } from "../api/types";
import { ProjectForm } from "../components/projects/ProjectForm";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { Panel } from "../components/ui/Panel";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../components/ui/StateBlock";

export function ProjectOverviewPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const navigate = useNavigate();

  const [editing, setEditing] = useState(false);
  const [confirmArchiveOpen, setConfirmArchiveOpen] = useState(false);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const projectQuery = useProjectQuery(projectId);
  const documentsQuery = useProjectDocumentsQuery(projectId);
  const conversationsQuery = useConversationsQuery(projectId);
  const datasetsQuery = useDatasetsQuery(projectId);
  const experimentsQuery = useExperimentsQuery(projectId);
  const updateMutation = useUpdateProjectMutation(projectId ?? "");
  const deleteMutation = useDeleteProjectMutation();

  if (projectQuery.isLoading) {
    return <LoadingState label="Loading project overview..." />;
  }

  if (projectQuery.isError) {
    return (
      <Panel>
        <ErrorState
          title="Could not load project"
          message={projectQuery.error.message}
          onRetry={() => void projectQuery.refetch()}
        />
        <div style={{ textAlign: "center", paddingBottom: 20 }}>
          <Link to="/projects">
            <Button variant="secondary" size="sm">
              Return to projects
            </Button>
          </Link>
        </div>
      </Panel>
    );
  }

  const project = projectQuery.data;
  if (!project) {
    return null;
  }

  const handleSaveEdit = async (values: ProjectCreateInput) => {
    await updateMutation.mutateAsync(values);
    setEditing(false);
    setNotice("Project details updated.");
  };

  const handleToggleArchive = async () => {
    const nextStatus = project.status === "active" ? "archived" : "active";
    await updateMutation.mutateAsync({ status: nextStatus });
    setConfirmArchiveOpen(false);
    setNotice(
      nextStatus === "archived"
        ? "Project archived. It remains preserved and can be restored anytime."
        : "Project restored to active status."
    );
  };

  const handleDelete = async () => {
    await deleteMutation.mutateAsync(project.id);
    navigate("/projects");
  };

  return (
    <div className="rp-stack" style={{ gap: 20 }}>
      <div className="rp-page-header" style={{ marginBottom: 0 }}>
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <h1 className="rp-page-title">{project.name}</h1>
            <Badge tone={project.status}>
              {project.status === "active" ? "Active" : "Archived"}
            </Badge>
          </div>
          {project.description && <p className="rp-page-subtitle">{project.description}</p>}
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <Button variant="secondary" size="sm" onClick={() => setEditing((prev) => !prev)}>
            <Edit3 size={14} />
            {editing ? "Close editor" : "Edit project"}
          </Button>
          <Button variant="secondary" size="sm" onClick={() => setConfirmArchiveOpen(true)}>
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
          <Button variant="danger" size="sm" onClick={() => setConfirmDeleteOpen(true)}>
            <Trash2 size={14} /> Delete
          </Button>
        </div>
      </div>

      {notice && <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
      {deleteMutation.error && (
        <NoticeBanner tone="error" message={deleteMutation.error.message} />
      )}

      {editing ? (
        <Panel title="Edit project details">
          <ProjectForm
            initialValues={{
              name: project.name,
              description: project.description ?? "",
              research_objective: project.research_objective ?? "",
              research_questions: project.research_questions,
            }}
            submitLabel="Save changes"
            submitting={updateMutation.isPending}
            serverError={updateMutation.error?.message ?? null}
            onCancel={() => setEditing(false)}
            onSubmit={handleSaveEdit}
          />
        </Panel>
      ) : (
        <div className="rp-grid-2">
          <Panel title="Research objective & questions">
            <div className="rp-stack" style={{ gap: 16 }}>
              <div>
                <div className="rp-kv-key" style={{ fontSize: 12, marginBottom: 4 }}>
                  Research objective
                </div>
                <p style={{ color: project.research_objective ? "var(--text-primary)" : "var(--text-muted)" }}>
                  {project.research_objective || "No research objective recorded yet."}
                </p>
              </div>

              <div>
                <div className="rp-kv-key" style={{ fontSize: 12, marginBottom: 6 }}>
                  Research questions ({project.research_questions.length})
                </div>
                {project.research_questions.length === 0 ? (
                  <p style={{ color: "var(--text-muted)" }}>
                    No research questions added yet. Edit the project to add guiding questions.
                  </p>
                ) : (
                  <ol style={{ margin: 0, paddingLeft: 18, display: "flex", flexDirection: "column", gap: 6 }}>
                    {project.research_questions.map((question, idx) => (
                      <li key={`${idx}-${question.slice(0, 12)}`}>{question}</li>
                    ))}
                  </ol>
                )}
              </div>
            </div>
          </Panel>

          <Panel title="Project record">
            <div className="rp-kv-list">
              <div className="rp-kv-key">Project ID</div>
              <div className="rp-mono">{project.id}</div>

              <div className="rp-kv-key">Status</div>
              <div>
                <Badge tone={project.status}>
                  {project.status === "active" ? "Active" : "Archived"}
                </Badge>
              </div>

              <div className="rp-kv-key">Created (UTC)</div>
              <div className="rp-mono">{project.created_at}</div>

              <div className="rp-kv-key">Updated (UTC)</div>
              <div className="rp-mono">{project.updated_at}</div>
            </div>
          </Panel>
        </div>
      )}

      <div className="rp-grid-2">
        <Panel
          title={`Literature Library (${documentsQuery.data?.total ?? 0})`}
          actions={
            <Link to={`/projects/${project.id}/literature`}>
              <Button variant="secondary" size="sm">
                Open library
              </Button>
            </Link>
          }
        >
          {documentsQuery.isLoading ? (
            <LoadingState label="Checking project papers..." />
          ) : (documentsQuery.data?.total ?? 0) === 0 ? (
            <EmptyState
              icon={<BookOpen size={18} />}
              title="No papers uploaded yet"
              description="Upload PDFs to preserve original files, run background text extraction, and inspect page text."
              action={
                <Link to={`/projects/${project.id}/literature`}>
                  <Button variant="primary" size="sm">
                    Go to Literature Library
                  </Button>
                </Link>
              }
            />
          ) : (
            <div className="rp-stack" style={{ gap: 8 }}>
              {documentsQuery.data!.items.slice(0, 4).map((doc) => (
                <div
                  key={doc.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 10,
                    padding: "8px 0",
                    borderBottom: "1px solid var(--border-subtle)",
                  }}
                >
                  <span style={{ fontWeight: 500, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {doc.title || doc.original_filename}
                  </span>
                  <Badge tone={doc.extraction_status === "ready" ? "ok" : doc.extraction_status === "failed" ? "error" : "warning"}>
                    {doc.extraction_status}
                  </Badge>
                </div>
              ))}
            </div>
          )}
        </Panel>

        <Panel
          title={`Research Intelligence (${conversationsQuery.data?.total ?? 0})`}
          actions={
            <Link to={`/projects/${project.id}/intelligence`}>
              <Button variant="secondary" size="sm">
                Open workspace
              </Button>
            </Link>
          }
        >
          {conversationsQuery.isLoading ? (
            <LoadingState label="Checking conversations..." />
          ) : (conversationsQuery.data?.total ?? 0) === 0 ? (
            <EmptyState
              icon={<Sparkles size={18} />}
              title="No conversations yet"
              description="Ask evidence-backed questions across your project papers with validated page citations."
              action={
                <Link to={`/projects/${project.id}/intelligence`}>
                  <Button variant="primary" size="sm">
                    Ask a research question
                  </Button>
                </Link>
              }
            />
          ) : (
            <div className="rp-stack" style={{ gap: 8 }}>
              {conversationsQuery.data!.items.slice(0, 4).map((conv) => (
                <Link
                  key={conv.id}
                  to={`/projects/${project.id}/intelligence`}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 10,
                    padding: "8px 0",
                    borderBottom: "1px solid var(--border-subtle)",
                  }}
                >
                  <span style={{ fontWeight: 500, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {conv.title}
                  </span>
                  <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    {conv.message_count} msg
                  </span>
                </Link>
              ))}
            </div>
          )}
        </Panel>
      </div>

      <div className="rp-grid-2">
        <Panel
          title={`Datasets (${datasetsQuery.data?.total ?? 0})`}
          actions={
            <Link to={`/projects/${project.id}/datasets`}>
              <Button variant="secondary" size="sm">
                Open datasets
              </Button>
            </Link>
          }
        >
          {datasetsQuery.isLoading ? (
            <LoadingState label="Checking project datasets..." />
          ) : (datasetsQuery.data?.total ?? 0) === 0 ? (
            <EmptyState
              icon={<Database size={18} />}
              title="No datasets uploaded"
              description="Upload CSV/TSV/JSON datasets to inspect schemas, missing values, and link them to experiments."
              action={
                <Link to={`/projects/${project.id}/datasets`}>
                  <Button variant="primary" size="sm">
                    Upload dataset
                  </Button>
                </Link>
              }
            />
          ) : (
            <div className="rp-stack" style={{ gap: 8 }}>
              {datasetsQuery.data!.items.slice(0, 4).map((ds) => (
                <Link
                  key={ds.id}
                  to={`/projects/${project.id}/datasets`}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 10,
                    padding: "8px 0",
                    borderBottom: "1px solid var(--border-subtle)",
                  }}
                >
                  <span style={{ fontWeight: 500 }}>{ds.name}</span>
                  <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    {ds.row_count} rows · {ds.column_count} cols
                  </span>
                </Link>
              ))}
            </div>
          )}
        </Panel>

        <Panel
          title={`Recent Experiments (${experimentsQuery.data?.total ?? 0})`}
          actions={
            <div style={{ display: "flex", gap: 6 }}>
              <Link to={`/projects/${project.id}/results`}>
                <Button variant="ghost" size="sm">
                  <BarChart3 size={14} /> Results
                </Button>
              </Link>
              <Link to={`/projects/${project.id}/experiments`}>
                <Button variant="secondary" size="sm">
                  Open studio
                </Button>
              </Link>
            </div>
          }
        >
          {experimentsQuery.isLoading ? (
            <LoadingState label="Checking experiments..." />
          ) : (experimentsQuery.data?.total ?? 0) === 0 ? (
            <EmptyState
              icon={<FlaskConical size={18} />}
              title="No experiments recorded"
              description="Plan hypotheses, record runs, compare metrics, and run statistical tests in Research Studio."
              action={
                <Link to={`/projects/${project.id}/experiments`}>
                  <Button variant="primary" size="sm">
                    Create experiment
                  </Button>
                </Link>
              }
            />
          ) : (
            <div className="rp-stack" style={{ gap: 8 }}>
              {experimentsQuery.data!.items.slice(0, 4).map((exp) => (
                <Link
                  key={exp.id}
                  to={`/projects/${project.id}/experiments`}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    gap: 10,
                    padding: "8px 0",
                    borderBottom: "1px solid var(--border-subtle)",
                  }}
                >
                  <span style={{ fontWeight: 500 }}>{exp.name}</span>
                  <Badge tone={exp.status === "completed" ? "ok" : exp.status === "failed" ? "error" : "neutral"}>
                    {exp.has_executed_runs ? `${exp.status} (${exp.run_count})` : "planned"}
                  </Badge>
                </Link>
              ))}
            </div>
          )}
        </Panel>
      </div>

      <ConfirmDialog
        open={confirmArchiveOpen}
        title={project.status === "active" ? "Archive project?" : "Restore project?"}
        description={
          project.status === "active"
            ? "Archiving hides this project from the active switcher while preserving all stored data."
            : "Restoring makes this project active again in your workspace."
        }
        confirmLabel={project.status === "active" ? "Archive project" : "Restore project"}
        loading={updateMutation.isPending}
        onCancel={() => setConfirmArchiveOpen(false)}
        onConfirm={() => void handleToggleArchive()}
      />

      <ConfirmDialog
        open={confirmDeleteOpen}
        title={`Permanently delete "${project.name}"?`}
        description="This deletes the project record and any queued jobs scoped to it. This action cannot be undone."
        confirmLabel="Delete permanently"
        confirmVariant="danger"
        loading={deleteMutation.isPending}
        onCancel={() => setConfirmDeleteOpen(false)}
        onConfirm={() => void handleDelete()}
      />
    </div>
  );
}
