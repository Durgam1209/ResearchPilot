import { useEffect, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  BookMarked,
  CheckCircle2,
  Download,
  FileText,
  FlaskConical,
  History,
  ImagePlus,
  Plus,
  RotateCcw,
  Save,
  Trash2,
  Users,
} from "lucide-react";
import { useParams } from "react-router-dom";
import { useDraftLiteratureReviewMutation } from "../api/agents";
import { apiUrl } from "../api/client";
import { useProjectDocumentsQuery } from "../api/documents";
import { useDatasetsQuery, useExperimentsQuery, useFindingsQuery } from "../api/release3";
import {
  useAddFigureMutation,
  useAddProjectMemberMutation,
  useAddSectionMutation,
  useCreateManuscriptMutation,
  useCreateRevisionMutation,
  useCreateUserMutation,
  useDeleteFigureMutation,
  useDeleteManuscriptMutation,
  useDeleteSectionMutation,
  useManuscriptDetailQuery,
  useManuscriptsQuery,
  useProjectMembersQuery,
  useRemoveProjectMemberMutation,
  useRestoreRevisionMutation,
  useUpdateManuscriptMutation,
  useUpdateProjectMemberMutation,
  useUpdateSectionMutation,
  useUsersQuery,
} from "../api/release4";
import type {
  ExportFormat,
  FigureKind,
  ManuscriptItem,
  ManuscriptStatus,
  MemberRole,
  SectionType,
} from "../api/types";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { Panel } from "../components/ui/Panel";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../components/ui/StateBlock";

export function ManuscriptPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const pid = projectId ?? "";

  const [actingUserId, setActingUserId] = useState<string>("");
  const [selectedMsId, setSelectedMsId] = useState<string>("");
  const [activeSectionId, setActiveSectionId] = useState<string>("");

  const [sectionTitleDraft, setSectionTitleDraft] = useState("");
  const [sectionContentDraft, setSectionContentDraft] = useState("");

  const [newTitle, setNewTitle] = useState("");
  const [newVenue, setNewVenue] = useState("");

  const [newSecTitle, setNewSecTitle] = useState("");
  const [newSecType, setNewSecType] = useState<SectionType>("custom");

  const [figKind, setFigKind] = useState<FigureKind>("table");
  const [figLabel, setFigLabel] = useState("Table 1");
  const [figCaption, setFigCaption] = useState("");
  const [figExpId, setFigExpId] = useState("");
  const [figDsId, setFigDsId] = useState("");
  const [figMarkdown, setFigMarkdown] = useState("");

  const [revLabel, setRevLabel] = useState("");
  const [userNameDraft, setUserNameDraft] = useState("");
  const [userEmailDraft, setUserEmailDraft] = useState("");
  const [memberUserId, setMemberUserId] = useState("");
  const [memberRole, setMemberRole] = useState<MemberRole>("researcher");

  const [confirmDeleteMs, setConfirmDeleteMs] = useState<ManuscriptItem | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const actor = actingUserId || undefined;
  const usersQuery = useUsersQuery();
  const membersQuery = useProjectMembersQuery(projectId, actor);
  const manuscriptsQuery = useManuscriptsQuery(projectId, actor);
  const docsQuery = useProjectDocumentsQuery(projectId);
  const experimentsQuery = useExperimentsQuery(projectId);
  const datasetsQuery = useDatasetsQuery(projectId);
  const findingsQuery = useFindingsQuery(projectId);

  const detailQuery = useManuscriptDetailQuery(selectedMsId || undefined, actor);

  const createMsMutation = useCreateManuscriptMutation(pid, actor);
  const draftReviewMutation = useDraftLiteratureReviewMutation(pid);
  const updateMsMutation = useUpdateManuscriptMutation(pid, actor);
  const deleteMsMutation = useDeleteManuscriptMutation(pid, actor);
  const addSectionMutation = useAddSectionMutation(selectedMsId, actor);
  const updateSectionMutation = useUpdateSectionMutation(selectedMsId, actor);
  const deleteSectionMutation = useDeleteSectionMutation(selectedMsId, actor);
  const addFigureMutation = useAddFigureMutation(selectedMsId, actor);
  const deleteFigureMutation = useDeleteFigureMutation(selectedMsId, actor);
  const createRevisionMutation = useCreateRevisionMutation(selectedMsId, actor);
  const restoreRevisionMutation = useRestoreRevisionMutation(selectedMsId, actor);

  const createUserMutation = useCreateUserMutation();
  const addMemberMutation = useAddProjectMemberMutation(pid, actor);
  const updateMemberMutation = useUpdateProjectMemberMutation(pid, actor);
  const removeMemberMutation = useRemoveProjectMemberMutation(pid, actor);

  const manuscripts = manuscriptsQuery.data?.items ?? [];
  const detail = detailQuery.data;
  const sections = detail?.sections ?? [];
  const activeSection = sections.find((s) => s.id === activeSectionId) ?? sections[0] ?? null;

  useEffect(() => {
    if (!selectedMsId && manuscripts.length > 0) {
      setSelectedMsId(manuscripts[0].id);
    }
  }, [manuscripts, selectedMsId]);

  useEffect(() => {
    if (activeSection) {
      if (!activeSectionId || !sections.some((s) => s.id === activeSectionId)) {
        setActiveSectionId(activeSection.id);
      }
      setSectionTitleDraft(activeSection.title);
      setSectionContentDraft(activeSection.content);
    } else {
      setSectionTitleDraft("");
      setSectionContentDraft("");
    }
  }, [activeSection, activeSectionId, sections]);

  const handleCreateManuscript = async (e: FormEvent) => {
    e.preventDefault();
    if (!newTitle.trim()) return;
    const created = await createMsMutation.mutateAsync({
      title: newTitle.trim(),
      target_venue: newVenue.trim() || null,
      include_starter_sections: true,
    });
    setSelectedMsId(created.id);
    setActiveSectionId(created.sections[0]?.id ?? "");
    setNewTitle("");
    setNewVenue("");
    setNotice(`Created manuscript "${created.title}".`);
  };

  const handleSaveSection = async () => {
    if (!activeSection) return;
    await updateSectionMutation.mutateAsync({
      sectionId: activeSection.id,
      payload: {
        title: sectionTitleDraft.trim() || activeSection.title,
        content: sectionContentDraft,
      },
    });
    setNotice(`Saved "${sectionTitleDraft.trim() || activeSection.title}".`);
  };

  const handleInsertCitation = (docId: string) => {
    const token = ` [@cite:${docId}]`;
    setSectionContentDraft((prev) => `${prev}${token}`);
  };

  const handleInsertFinding = (title: string, summary: string, expName: string, dsName: string | null) => {
    const snippet = `\n\n${title}: ${summary} [Source Experiment: ${expName}${dsName ? `, Dataset: ${dsName}` : ""}]`;
    setSectionContentDraft((prev) => `${prev}${snippet}`);
  };

  const handleAddSection = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedMsId || !newSecTitle.trim()) return;
    const updated = await addSectionMutation.mutateAsync({
      section_type: newSecType,
      title: newSecTitle.trim(),
      content: "",
    });
    const lastSec = updated.sections[updated.sections.length - 1];
    if (lastSec) setActiveSectionId(lastSec.id);
    setNewSecTitle("");
    setNotice("Added manuscript section.");
  };

  const handleAddFigure = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedMsId || !figLabel.trim()) return;
    await addFigureMutation.mutateAsync({
      kind: figKind,
      label: figLabel.trim(),
      caption: figCaption.trim(),
      experiment_id: figExpId || null,
      dataset_id: figDsId || null,
      content_markdown: figMarkdown.trim() || null,
    });
    setFigCaption("");
    setFigMarkdown("");
    setNotice(`Added ${figLabel.trim()}.`);
  };

  const handleCreateRevision = async () => {
    if (!selectedMsId) return;
    const actorUser = (usersQuery.data?.items ?? []).find((u) => u.id === actingUserId);
    await createRevisionMutation.mutateAsync({
      label: revLabel.trim() || null,
      author_name: actorUser?.display_name ?? "Local Researcher",
    });
    setRevLabel("");
    setNotice("Saved manuscript revision snapshot.");
  };

  const handleCreateUser = async (e: FormEvent) => {
    e.preventDefault();
    if (!userNameDraft.trim()) return;
    const created = await createUserMutation.mutateAsync({
      display_name: userNameDraft.trim(),
      email: userEmailDraft.trim() || null,
    });
    setMemberUserId(created.id);
    setUserNameDraft("");
    setUserEmailDraft("");
    setNotice(`Added workspace user "${created.display_name}".`);
  };

  const handleAddMember = async () => {
    if (!memberUserId) return;
    await addMemberMutation.mutateAsync({ user_id: memberUserId, role: memberRole });
    setNotice("Added project collaborator.");
  };

  const anyError =
    createMsMutation.error ||
    draftReviewMutation.error ||
    updateMsMutation.error ||
    updateSectionMutation.error ||
    addSectionMutation.error ||
    addFigureMutation.error ||
    createRevisionMutation.error ||
    restoreRevisionMutation.error ||
    addMemberMutation.error ||
    updateMemberMutation.error ||
    removeMemberMutation.error;

  const docs = docsQuery.data?.items ?? [];
  const members = membersQuery.data?.items ?? [];
  const users = usersQuery.data?.items ?? [];

  if (manuscriptsQuery.isLoading) {
    return <LoadingState label="Loading manuscript studio..." />;
  }

  if (manuscriptsQuery.isError) {
    return (
      <ErrorState
        title="Could not load manuscripts"
        message={manuscriptsQuery.error.message}
        onRetry={() => void manuscriptsQuery.refetch()}
      />
    );
  }

  return (
    <div className="rp-stack" style={{ gap: 20 }}>
      <div className="rp-page-header">
        <div>
          <h1 className="rp-page-title">Manuscript & Collaboration</h1>
          <p className="rp-page-subtitle">
            Draft structured research sections, insert verified library citations & experiment findings, manage collaborators, preserve revision history, and export.
          </p>
        </div>

        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <label className="rp-label" style={{ margin: 0, fontSize: 12 }}>
            Acting as:
          </label>
          <select
            className="rp-select"
            style={{ width: 210, height: 34 }}
            value={actingUserId}
            onChange={(e) => setActingUserId(e.target.value)}
          >
            <option value="">Local Workspace Owner</option>
            {users.map((u) => {
              const mem = members.find((m) => m.user_id === u.id);
              return (
                <option key={u.id} value={u.id}>
                  {u.display_name} {mem ? `(${mem.role})` : "(not a member)"}
                </option>
              );
            })}
          </select>
        </div>
      </div>

      {notice && <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
      {anyError && <NoticeBanner tone="error" message={anyError.message} />}

      <div className="rp-manuscript-grid">
        {/* Left column: Manuscripts, Sections & Collaborators */}
        <div className="rp-stack" style={{ gap: 16 }}>
          <Panel title="New manuscript">
            <form onSubmit={(e) => void handleCreateManuscript(e)} className="rp-stack" style={{ gap: 8 }}>
              <input
                className="rp-input"
                placeholder="Manuscript title *"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                required
              />
              <input
                className="rp-input"
                placeholder="Target venue (optional)"
                value={newVenue}
                onChange={(e) => setNewVenue(e.target.value)}
              />
              <Button type="submit" variant="primary" size="sm" loading={createMsMutation.isPending}>
                <Plus size={14} /> Create draft
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={draftReviewMutation.isPending}
                disabled={docs.filter((d) => d.extraction_status === "ready").length === 0}
                onClick={async () => {
                  const res = await draftReviewMutation.mutateAsync({
                    topic: newTitle.trim() || "Synthesize project literature and experimental findings",
                    title: newTitle.trim() || undefined,
                  });
                  setSelectedMsId(res.manuscript.id);
                  setActiveSectionId(res.manuscript.sections[0]?.id ?? "");
                  setNewTitle("");
                  setNotice(
                    `Writing + Reviewer Agents created "${res.manuscript.title}" (validation: ${res.agent_run.validation_status}).`
                  );
                }}
              >
                <BookMarked size={14} /> Draft review via Agents
              </Button>
            </form>
          </Panel>

          <Panel title={`Drafts (${manuscripts.length})`}>
            {manuscripts.length === 0 ? (
              <EmptyState
                icon={<FileText size={18} />}
                title="No manuscripts"
                description="Create your first manuscript draft above."
              />
            ) : (
              <div className="rp-stack" style={{ gap: 6 }}>
                {manuscripts.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => {
                      setSelectedMsId(m.id);
                      setActiveSectionId("");
                    }}
                    style={{
                      textAlign: "left",
                      padding: "8px 10px",
                      borderRadius: "var(--radius-sm)",
                      border: selectedMsId === m.id ? "1px solid var(--accent)" : "1px solid var(--border-subtle)",
                      background: selectedMsId === m.id ? "var(--accent-tint)" : "var(--bg-subtle)",
                      cursor: "pointer",
                    }}
                  >
                    <strong style={{ fontSize: 13 }}>{m.title}</strong>
                    <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 3 }}>
                      <Badge tone={m.status === "ready_for_submission" ? "ok" : "neutral"}>{m.status}</Badge> · {m.section_count} sec
                    </div>
                  </button>
                ))}
              </div>
            )}
          </Panel>

          {detail && (
            <Panel title="Sections">
              <div className="rp-stack" style={{ gap: 6 }}>
                {sections.map((sec) => (
                  <div
                    key={sec.id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 4,
                      padding: "6px 8px",
                      borderRadius: "var(--radius-sm)",
                      border: activeSection?.id === sec.id ? "1px solid var(--accent)" : "1px solid var(--border-subtle)",
                      background: activeSection?.id === sec.id ? "var(--accent-tint)" : "var(--bg-subtle)",
                    }}
                  >
                    <button
                      type="button"
                      onClick={() => setActiveSectionId(sec.id)}
                      style={{
                        border: "none",
                        background: "transparent",
                        textAlign: "left",
                        flex: 1,
                        cursor: "pointer",
                        fontWeight: activeSection?.id === sec.id ? 600 : 400,
                        fontSize: 12.5,
                      }}
                    >
                      {sec.title}
                    </button>
                    <button
                      type="button"
                      aria-label="Delete section"
                      onClick={() => void deleteSectionMutation.mutateAsync(sec.id)}
                      style={{ border: "none", background: "transparent", cursor: "pointer", color: "var(--text-muted)" }}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                ))}

                <form onSubmit={(e) => void handleAddSection(e)} className="rp-stack" style={{ gap: 6, marginTop: 8 }}>
                  <input
                    className="rp-input"
                    placeholder="New section title"
                    value={newSecTitle}
                    onChange={(e) => setNewSecTitle(e.target.value)}
                  />
                  <div style={{ display: "flex", gap: 6 }}>
                    <select
                      className="rp-select"
                      value={newSecType}
                      onChange={(e) => setNewSecType(e.target.value as SectionType)}
                    >
                      <option value="custom">custom</option>
                      <option value="abstract">abstract</option>
                      <option value="introduction">introduction</option>
                      <option value="related_work">related_work</option>
                      <option value="methods">methods</option>
                      <option value="results">results</option>
                      <option value="discussion">discussion</option>
                      <option value="conclusion">conclusion</option>
                      <option value="appendix">appendix</option>
                    </select>
                    <Button type="submit" variant="secondary" size="sm" disabled={!newSecTitle.trim()}>
                      + Add
                    </Button>
                  </div>
                </form>
              </div>
            </Panel>
          )}

          <Panel title={`Team & roles (${members.length})`}>
            <div className="rp-stack" style={{ gap: 8 }}>
              {members.map((m) => (
                <div
                  key={m.id}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 6,
                    fontSize: 12,
                    padding: "6px 8px",
                    borderRadius: "var(--radius-sm)",
                    background: "var(--bg-subtle)",
                  }}
                >
                  <div>
                    <strong>{m.display_name}</strong>
                    {m.email && <div style={{ color: "var(--text-muted)", fontSize: 11 }}>{m.email}</div>}
                  </div>
                  <div style={{ display: "flex", gap: 4, alignItems: "center" }}>
                    <select
                      className="rp-select"
                      style={{ height: 26, fontSize: 11, width: 92 }}
                      value={m.role}
                      onChange={(e) =>
                        void updateMemberMutation.mutateAsync({
                          userId: m.user_id,
                          role: e.target.value as MemberRole,
                        })
                      }
                    >
                      <option value="owner">owner</option>
                      <option value="researcher">researcher</option>
                      <option value="viewer">viewer</option>
                    </select>
                    <button
                      type="button"
                      aria-label="Remove member"
                      onClick={() => void removeMemberMutation.mutateAsync(m.user_id)}
                      style={{ border: "none", background: "transparent", cursor: "pointer", color: "var(--text-muted)" }}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                </div>
              ))}

              {users.length > 0 && (
                <div style={{ display: "flex", gap: 4 }}>
                  <select
                    className="rp-select"
                    style={{ height: 30, fontSize: 12 }}
                    value={memberUserId}
                    onChange={(e) => setMemberUserId(e.target.value)}
                  >
                    <option value="">Select user...</option>
                    {users.map((u) => (
                      <option key={u.id} value={u.id}>{u.display_name}</option>
                    ))}
                  </select>
                  <select
                    className="rp-select"
                    style={{ height: 30, fontSize: 12, width: 98 }}
                    value={memberRole}
                    onChange={(e) => setMemberRole(e.target.value as MemberRole)}
                  >
                    <option value="researcher">researcher</option>
                    <option value="viewer">viewer</option>
                    <option value="owner">owner</option>
                  </select>
                  <Button variant="secondary" size="sm" disabled={!memberUserId} onClick={() => void handleAddMember()}>
                    <Users size={12} />
                  </Button>
                </div>
              )}

              <form onSubmit={(e) => void handleCreateUser(e)} className="rp-stack" style={{ gap: 6, marginTop: 4 }}>
                <input
                  className="rp-input"
                  style={{ height: 30, fontSize: 12 }}
                  placeholder="New collaborator name"
                  value={userNameDraft}
                  onChange={(e) => setUserNameDraft(e.target.value)}
                />
                <div style={{ display: "flex", gap: 6 }}>
                  <input
                    className="rp-input"
                    style={{ height: 30, fontSize: 12 }}
                    placeholder="Email (optional)"
                    value={userEmailDraft}
                    onChange={(e) => setUserEmailDraft(e.target.value)}
                  />
                  <Button type="submit" variant="secondary" size="sm" disabled={!userNameDraft.trim()}>
                    + User
                  </Button>
                </div>
              </form>
            </div>
          </Panel>
        </div>

        {/* Center column: Document Editor + Citation Audit + Figures/Tables */}
        <div className="rp-stack" style={{ gap: 16 }}>
          {!detail ? (
            <Panel>
              <EmptyState
                icon={<FileText size={20} />}
                title="Select or create a manuscript"
                description="Write sections, insert verified citations from your literature library, and export Markdown, LaTeX, BibTeX, or HTML."
              />
            </Panel>
          ) : (
            <>
              <Panel
                title={detail.title}
                actions={
                  <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                    <select
                      className="rp-select"
                      style={{ height: 30, width: 170 }}
                      value={detail.status}
                      onChange={(e) =>
                        void updateMsMutation.mutateAsync({
                          manuscriptId: detail.id,
                          payload: { status: e.target.value as ManuscriptStatus },
                        })
                      }
                    >
                      <option value="draft">draft</option>
                      <option value="in_review">in_review</option>
                      <option value="ready_for_submission">ready_for_submission</option>
                    </select>
                    <Button variant="danger" size="sm" onClick={() => setConfirmDeleteMs(detail)}>
                      <Trash2 size={14} /> Delete
                    </Button>
                  </div>
                }
              >
                {detail.citation_audit.all_citations_valid ? (
                  <div style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 12.5, color: "#1f5c4b" }}>
                    <CheckCircle2 size={15} />
                    <span>
                      Citation audit passed ({detail.citation_audit.resolved_references.length} verified library reference(s)).
                    </span>
                  </div>
                ) : (
                  <div
                    style={{
                      padding: 10,
                      borderRadius: "var(--radius-sm)",
                      background: "#fdf2f2",
                      border: "1px solid #f0b6b6",
                      color: "#8a2222",
                      fontSize: 12.5,
                    }}
                  >
                    <div style={{ display: "flex", gap: 6, alignItems: "center", fontWeight: 600 }}>
                      <AlertTriangle size={15} />
                      <span>
                        {detail.citation_audit.unsupported_citations.length} unsupported citation(s) flagged:
                      </span>
                    </div>
                    <ul style={{ margin: "6px 0 0 18px" }}>
                      {detail.citation_audit.unsupported_citations.map((u, idx) => (
                        <li key={idx}>
                          <code>{u.raw_token}</code> in <strong>{u.section_title}</strong>: {u.reason}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </Panel>

              {activeSection ? (
                <Panel
                  title={`Editing: ${activeSection.title}`}
                  actions={
                    <Button
                      variant="primary"
                      size="sm"
                      loading={updateSectionMutation.isPending}
                      onClick={() => void handleSaveSection()}
                    >
                      <Save size={14} /> Save section
                    </Button>
                  }
                >
                  <div className="rp-stack" style={{ gap: 10 }}>
                    <input
                      className="rp-input"
                      value={sectionTitleDraft}
                      onChange={(e) => setSectionTitleDraft(e.target.value)}
                      placeholder="Section heading"
                    />
                    <textarea
                      className="rp-textarea"
                      rows={14}
                      value={sectionContentDraft}
                      onChange={(e) => setSectionContentDraft(e.target.value)}
                      placeholder="Write Markdown prose here. Use the Reference Manager on the right to insert [@cite:<document_id>] tags..."
                    />
                  </div>
                </Panel>
              ) : (
                <Panel>
                  <EmptyState
                    icon={<FileText size={18} />}
                    title="No sections"
                    description="Add a section in the left sidebar to begin drafting."
                  />
                </Panel>
              )}

              <Panel title={`Figures & Tables (${detail.figures.length})`}>
                <div className="rp-stack" style={{ gap: 12 }}>
                  {detail.figures.map((fig) => (
                    <div
                      key={fig.id}
                      style={{
                        padding: 10,
                        borderRadius: "var(--radius-sm)",
                        border: "1px solid var(--border-subtle)",
                        background: "var(--bg-subtle)",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                          <Badge tone="active">{fig.kind}</Badge>
                          <strong>{fig.label}</strong>
                          {fig.experiment_name && <Badge tone="neutral">Exp: {fig.experiment_name}</Badge>}
                          {fig.dataset_name && <Badge tone="neutral">Data: {fig.dataset_name}</Badge>}
                        </div>
                        <button
                          type="button"
                          aria-label="Delete figure"
                          onClick={() => void deleteFigureMutation.mutateAsync(fig.id)}
                          style={{ border: "none", background: "transparent", cursor: "pointer", color: "var(--text-muted)" }}
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                      {fig.caption && <p style={{ margin: "6px 0 4px", fontSize: 13 }}>{fig.caption}</p>}
                      {fig.content_markdown && (
                        <pre style={{ margin: 0, fontSize: 12, overflowX: "auto" }}>{fig.content_markdown}</pre>
                      )}
                    </div>
                  ))}

                  <form onSubmit={(e) => void handleAddFigure(e)} className="rp-stack" style={{ gap: 8 }}>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      <select
                        className="rp-select"
                        style={{ maxWidth: 110 }}
                        value={figKind}
                        onChange={(e) => setFigKind(e.target.value as FigureKind)}
                      >
                        <option value="table">table</option>
                        <option value="figure">figure</option>
                      </select>
                      <input
                        className="rp-input"
                        style={{ maxWidth: 130 }}
                        placeholder="Label (Table 1)"
                        value={figLabel}
                        onChange={(e) => setFigLabel(e.target.value)}
                        required
                      />
                      <select
                        className="rp-select"
                        style={{ maxWidth: 180 }}
                        value={figExpId}
                        onChange={(e) => setFigExpId(e.target.value)}
                      >
                        <option value="">Link experiment (optional)</option>
                        {(experimentsQuery.data?.items ?? []).map((exp) => (
                          <option key={exp.id} value={exp.id}>{exp.name}</option>
                        ))}
                      </select>
                      <select
                        className="rp-select"
                        style={{ maxWidth: 180 }}
                        value={figDsId}
                        onChange={(e) => setFigDsId(e.target.value)}
                      >
                        <option value="">Link dataset (optional)</option>
                        {(datasetsQuery.data?.items ?? []).map((ds) => (
                          <option key={ds.id} value={ds.id}>{ds.name}</option>
                        ))}
                      </select>
                    </div>
                    <input
                      className="rp-input"
                      placeholder="Caption *"
                      value={figCaption}
                      onChange={(e) => setFigCaption(e.target.value)}
                    />
                    <textarea
                      className="rp-textarea"
                      rows={2}
                      placeholder="Optional Markdown table or figure notes..."
                      value={figMarkdown}
                      onChange={(e) => setFigMarkdown(e.target.value)}
                    />
                    <div>
                      <Button type="submit" variant="secondary" size="sm" loading={addFigureMutation.isPending}>
                        <ImagePlus size={14} /> Add figure / table
                      </Button>
                    </div>
                  </form>
                </div>
              </Panel>
            </>
          )}
        </div>

        {/* Right column: Reference Manager, Verified Findings, Revisions & Export */}
        <div className="rp-stack" style={{ gap: 16 }}>
          {detail && (
            <Panel title="Export manuscript">
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {(["markdown", "latex", "bibtex", "html"] as ExportFormat[]).map((fmt) => (
                  <a
                    key={fmt}
                    href={apiUrl(`/api/manuscripts/${detail.id}/export?format=${fmt}`)}
                    download
                  >
                    <Button variant="secondary" size="sm">
                      <Download size={13} /> {fmt.toUpperCase()}
                    </Button>
                  </a>
                ))}
              </div>
            </Panel>
          )}

          <Panel title={`Reference manager (${docs.length})`}>
            {docs.length === 0 ? (
              <EmptyState
                icon={<BookMarked size={18} />}
                title="No library papers"
                description="Upload papers in Literature Library to insert verified citations."
              />
            ) : (
              <div className="rp-stack" style={{ gap: 8 }}>
                {docs.map((doc) => (
                  <div
                    key={doc.id}
                    style={{
                      padding: 8,
                      borderRadius: "var(--radius-sm)",
                      border: "1px solid var(--border-subtle)",
                      background: "var(--bg-subtle)",
                      fontSize: 12.5,
                    }}
                  >
                    <div style={{ fontWeight: 600 }}>{doc.title || doc.original_filename}</div>
                    <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 2 }}>
                      {doc.authors.slice(0, 2).join(", ") || "Unknown author"}
                      {doc.publication_year ? ` (${doc.publication_year})` : ""}
                    </div>
                    {activeSection && (
                      <Button
                        variant="ghost"
                        size="sm"
                        style={{ marginTop: 4 }}
                        onClick={() => handleInsertCitation(doc.id)}
                      >
                        + Insert cite
                      </Button>
                    )}
                  </div>
                ))}

                {detail && detail.citation_audit.resolved_references.length > 0 && (
                  <div style={{ marginTop: 6, paddingTop: 8, borderTop: "1px solid var(--border-subtle)" }}>
                    <div className="rp-label">Bibliography preview</div>
                    <ol style={{ margin: "4px 0 0 18px", fontSize: 12 }}>
                      {detail.citation_audit.resolved_references.map((r) => (
                        <li key={r.document_id}>
                          {r.title} <span className="rp-mono">({r.bibtex_key})</span>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
              </div>
            )}
          </Panel>

          <Panel title={`Insert verified findings (${findingsQuery.data?.total ?? 0})`}>
            {(findingsQuery.data?.items.length ?? 0) === 0 ? (
              <EmptyState
                icon={<FlaskConical size={18} />}
                title="No saved findings"
                description="Record verified experimental findings on the Results screen to insert them here."
              />
            ) : (
              <div className="rp-stack" style={{ gap: 8 }}>
                {findingsQuery.data?.items.map((f) => (
                  <div
                    key={f.id}
                    style={{
                      padding: 8,
                      borderRadius: "var(--radius-sm)",
                      border: "1px solid var(--border-subtle)",
                      background: "var(--bg-subtle)",
                      fontSize: 12,
                    }}
                  >
                    <strong>{f.title}</strong>
                    <div style={{ color: "var(--text-muted)", marginTop: 2 }}>
                      Exp: {f.experiment_name}
                    </div>
                    {activeSection && (
                      <Button
                        variant="ghost"
                        size="sm"
                        style={{ marginTop: 4 }}
                        onClick={() =>
                          handleInsertFinding(f.title, f.summary, f.experiment_name, f.dataset_name)
                        }
                      >
                        + Insert finding
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Panel>

          {detail && (
            <Panel title={`Revision history (${detail.revisions.length})`}>
              <div className="rp-stack" style={{ gap: 8 }}>
                <div style={{ display: "flex", gap: 6 }}>
                  <input
                    className="rp-input"
                    placeholder="Snapshot label (optional)"
                    value={revLabel}
                    onChange={(e) => setRevLabel(e.target.value)}
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    loading={createRevisionMutation.isPending}
                    onClick={() => void handleCreateRevision()}
                  >
                    <History size={13} /> Save
                  </Button>
                </div>

                {detail.revisions.length === 0 ? (
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    No snapshots saved yet.
                  </div>
                ) : (
                  detail.revisions.map((rev) => (
                    <div
                      key={rev.id}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: 8,
                        padding: "6px 8px",
                        borderRadius: "var(--radius-sm)",
                        background: "var(--bg-subtle)",
                        fontSize: 12,
                      }}
                    >
                      <div>
                        <strong>v{rev.version_number}</strong> · {rev.label || "Snapshot"}
                        <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                          {rev.author_name} · {new Date(rev.created_at).toLocaleString()}
                        </div>
                      </div>
                      <Button
                        variant="ghost"
                        size="sm"
                        loading={restoreRevisionMutation.isPending}
                        onClick={() => void restoreRevisionMutation.mutateAsync(rev.id)}
                      >
                        <RotateCcw size={12} /> Restore
                      </Button>
                    </div>
                  ))
                )}
              </div>
            </Panel>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(confirmDeleteMs)}
        title="Delete manuscript?"
        description={`Delete "${confirmDeleteMs?.title}" including all sections, figures, and revision snapshots?`}
        confirmLabel="Delete manuscript"
        confirmVariant="danger"
        loading={deleteMsMutation.isPending}
        onCancel={() => setConfirmDeleteMs(null)}
        onConfirm={async () => {
          if (!confirmDeleteMs) return;
          await deleteMsMutation.mutateAsync(confirmDeleteMs.id);
          setConfirmDeleteMs(null);
          setSelectedMsId("");
          setActiveSectionId("");
          setNotice("Manuscript deleted.");
        }}
      />
    </div>
  );
}
