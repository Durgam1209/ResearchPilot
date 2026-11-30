import { useState } from "react";
import {
  AlertTriangle,
  Check,
  Edit3,
  ExternalLink,
  Lightbulb,
  PlusCircle,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  useDeleteInsightMutation,
  useDiscoverInsightsMutation,
  useInsightsQuery,
  usePromoteInsightMutation,
  useUpdateInsightMutation,
} from "../../api/release2";
import type {
  CandidateKind,
  CandidateStatus,
  DocumentItem,
  ResearchCandidateItem,
} from "../../api/types";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Panel } from "../ui/Panel";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../ui/StateBlock";

function kindLabel(kind: CandidateKind): string {
  const labels: Record<CandidateKind, string> = {
    contradiction: "Contradiction candidate",
    gap: "Research gap",
    research_question: "Research question",
    hypothesis: "Hypothesis",
  };
  return labels[kind];
}

function statusTone(status: CandidateStatus): "warning" | "ok" | "neutral" {
  if (status === "accepted") return "ok";
  if (status === "rejected") return "neutral";
  return "warning";
}

export function InsightsWorkspace({
  projectId,
  readyDocs,
  chosenProvider,
}: {
  projectId: string;
  readyDocs: DocumentItem[];
  chosenProvider: string;
}) {
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [kindFilter, setKindFilter] = useState<CandidateKind | "all">("all");
  const [statusFilter, setStatusFilter] = useState<CandidateStatus | "all">("all");
  const [editingItem, setEditingItem] = useState<ResearchCandidateItem | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editNote, setEditNote] = useState("");
  const [notice, setNotice] = useState<string | null>(null);

  const insightsQuery = useInsightsQuery(projectId);
  const discoverMutation = useDiscoverInsightsMutation(projectId);
  const updateMutation = useUpdateInsightMutation(projectId);
  const deleteMutation = useDeleteInsightMutation(projectId);
  const promoteMutation = usePromoteInsightMutation(projectId);

  const allItems = insightsQuery.data?.items ?? [];
  const filtered = allItems.filter((item) => {
    if (kindFilter !== "all" && item.kind !== kindFilter) return false;
    if (statusFilter !== "all" && item.status !== statusFilter) return false;
    return true;
  });

  const handleDiscover = async () => {
    const res = await discoverMutation.mutateAsync({
      document_ids: selectedDocIds,
      provider: chosenProvider || undefined,
    });
    setNotice(
      res.total > 0
        ? `Generated ${res.total} provisional candidate(s) backed by retrieved passages. Review and accept or reject below.`
        : "No evidence-backed candidates could be validated from the selected papers."
    );
  };

  const startEdit = (item: ResearchCandidateItem) => {
    setEditingItem(item);
    setEditTitle(item.title);
    setEditDesc(item.description);
    setEditNote(item.reviewer_note ?? "");
  };

  const saveEdit = async () => {
    if (!editingItem) return;
    await updateMutation.mutateAsync({
      candidateId: editingItem.id,
      payload: {
        title: editTitle.trim(),
        description: editDesc.trim(),
        reviewer_note: editNote.trim() || null,
      },
    });
    setEditingItem(null);
    setNotice("Candidate updated.");
  };

  const toggleDoc = (id: string) => {
    setSelectedDocIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  return (
    <div className="rp-stack" style={{ gap: 16 }}>
      {notice && <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
      {(discoverMutation.error || updateMutation.error || promoteMutation.error) && (
        <NoticeBanner
          tone="error"
          message={
            discoverMutation.error?.message ||
            updateMutation.error?.message ||
            promoteMutation.error?.message ||
            "Operation failed"
          }
        />
      )}

      <Panel title="Discover provisional contradictions, gaps & research questions">
        {readyDocs.length === 0 ? (
          <EmptyState
            icon={<Lightbulb size={18} />}
            title="No extracted papers available"
            description="Upload and extract papers in Literature Library first."
          />
        ) : (
          <div className="rp-stack" style={{ gap: 12 }}>
            <p style={{ fontSize: 13, color: "var(--text-secondary)" }}>
              Candidates are AI-proposed suggestions grounded in retrieved passages and{" "}
              <strong>require researcher validation</strong>. Contradiction candidates are only
              retained when supported by passages from at least two distinct papers.
            </p>

            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {readyDocs.map((doc) => (
                <label
                  key={doc.id}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    padding: "5px 10px",
                    borderRadius: "var(--radius-sm)",
                    border: "1px solid var(--border-subtle)",
                    background: selectedDocIds.includes(doc.id)
                      ? "var(--accent-tint)"
                      : "var(--bg-subtle)",
                    fontSize: 12.5,
                    cursor: "pointer",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={selectedDocIds.includes(doc.id)}
                    onChange={() => toggleDoc(doc.id)}
                  />
                  <span>{doc.title || doc.original_filename}</span>
                </label>
              ))}
            </div>

            <div>
              <Button
                variant="primary"
                size="sm"
                loading={discoverMutation.isPending}
                onClick={() => void handleDiscover()}
              >
                <Sparkles size={14} />{" "}
                {selectedDocIds.length > 0
                  ? `Analyze ${selectedDocIds.length} selected paper(s)`
                  : `Analyze all ready papers (${readyDocs.length})`}
              </Button>
            </div>
          </div>
        )}
      </Panel>

      <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
        <div className="rp-tabs">
          {(
            [
              ["all", "All"],
              ["contradiction", "Contradictions"],
              ["gap", "Gaps"],
              ["research_question", "Questions"],
              ["hypothesis", "Hypotheses"],
            ] as const
          ).map(([val, label]) => (
            <button
              key={val}
              type="button"
              className={`rp-tab ${kindFilter === val ? "active" : ""}`}
              onClick={() => setKindFilter(val)}
            >
              {label}
            </button>
          ))}
        </div>

        <select
          aria-label="Filter candidate review status"
          className="rp-select"
          style={{ width: 160, height: 34, padding: "0 10px" }}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as CandidateStatus | "all")}
        >
          <option value="all">All review states</option>
          <option value="candidate">Pending review</option>
          <option value="accepted">Accepted</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>

      {insightsQuery.isLoading ? (
        <LoadingState label="Loading research candidates..." />
      ) : insightsQuery.isError ? (
        <ErrorState message={insightsQuery.error.message} />
      ) : filtered.length === 0 ? (
        <Panel>
          <EmptyState
            icon={<Lightbulb size={18} />}
            title="No candidates yet"
            description="Run gap & contradiction discovery above to surface evidence-linked candidates for review."
          />
        </Panel>
      ) : (
        <div className="rp-stack" style={{ gap: 12 }}>
          {filtered.map((item) => (
            <Panel key={item.id}>
              {editingItem?.id === item.id ? (
                <div className="rp-stack" style={{ gap: 10 }}>
                  <input
                    className="rp-input"
                    value={editTitle}
                    onChange={(e) => setEditTitle(e.target.value)}
                  />
                  <textarea
                    className="rp-textarea"
                    rows={3}
                    value={editDesc}
                    onChange={(e) => setEditDesc(e.target.value)}
                  />
                  <input
                    className="rp-input"
                    placeholder="Reviewer note (optional)..."
                    value={editNote}
                    onChange={(e) => setEditNote(e.target.value)}
                  />
                  <div style={{ display: "flex", gap: 8 }}>
                    <Button variant="primary" size="sm" onClick={() => void saveEdit()}>
                      Save
                    </Button>
                    <Button variant="secondary" size="sm" onClick={() => setEditingItem(null)}>
                      Cancel
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="rp-stack" style={{ gap: 10 }}>
                  <div
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "flex-start",
                      gap: 10,
                      flexWrap: "wrap",
                    }}
                  >
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                      <Badge tone={item.kind === "contradiction" ? "error" : "neutral"}>
                        {item.kind === "contradiction" && <AlertTriangle size={11} />}
                        {kindLabel(item.kind)}
                      </Badge>
                      <Badge tone={statusTone(item.status)}>
                        {item.status === "candidate"
                          ? "Candidate · Needs review"
                          : item.status === "accepted"
                            ? "Accepted"
                            : "Rejected"}
                      </Badge>
                      <span className="rp-mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {item.provider}/{item.model}
                      </span>
                    </div>

                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {item.status !== "accepted" && (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() =>
                            updateMutation.mutate({
                              candidateId: item.id,
                              payload: { status: "accepted" },
                            })
                          }
                        >
                          <Check size={13} /> Accept
                        </Button>
                      )}
                      {item.status !== "rejected" && (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() =>
                            updateMutation.mutate({
                              candidateId: item.id,
                              payload: { status: "rejected" },
                            })
                          }
                        >
                          <X size={13} /> Reject
                        </Button>
                      )}
                      {item.kind !== "contradiction" && (
                        <Button
                          variant="secondary"
                          size="sm"
                          loading={promoteMutation.isPending}
                          onClick={() => {
                            promoteMutation.mutate(item.id, {
                              onSuccess: () =>
                                setNotice(`Added "${item.title}" to project research questions.`),
                            });
                          }}
                        >
                          <PlusCircle size={13} /> Add to Project Questions
                        </Button>
                      )}
                      <Button variant="ghost" size="sm" onClick={() => startEdit(item)}>
                        <Edit3 size={13} />
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => deleteMutation.mutate(item.id)}
                        aria-label="Delete candidate"
                      >
                        <Trash2 size={13} />
                      </Button>
                    </div>
                  </div>

                  <div>
                    <h3 style={{ fontSize: 15, fontWeight: 600 }}>{item.title}</h3>
                    <p style={{ marginTop: 4, color: "var(--text-secondary)", fontSize: 13.5 }}>
                      {item.description}
                    </p>
                    {item.rationale && (
                      <p style={{ marginTop: 4, fontSize: 12.5, color: "var(--text-muted)" }}>
                        <strong>Basis:</strong> {item.rationale}
                      </p>
                    )}
                    {item.reviewer_note && (
                      <p style={{ marginTop: 4, fontSize: 12.5, color: "var(--accent)" }}>
                        <strong>Researcher note:</strong> {item.reviewer_note}
                      </p>
                    )}
                  </div>

                  <div className="rp-stack" style={{ gap: 6 }}>
                    {item.citations.map((cit) => (
                      <div
                        key={`${item.id}-${cit.chunk_id}`}
                        style={{
                          padding: "8px 10px",
                          borderRadius: "var(--radius-sm)",
                          background: "var(--bg-subtle)",
                          border: "1px solid var(--border-subtle)",
                          fontSize: 12.5,
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                          <strong>
                            {cit.document_title} · Page {cit.page_number}
                          </strong>
                          <Link
                            to={`/projects/${projectId}/literature/${cit.document_id}?page=${cit.page_number}`}
                          >
                            <Button variant="ghost" size="sm">
                              <ExternalLink size={12} /> Inspect page
                            </Button>
                          </Link>
                        </div>
                        <div style={{ color: "var(--text-secondary)", marginTop: 4 }}>
                          &ldquo;{cit.quoted_excerpt}&rdquo;
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </Panel>
          ))}
        </div>
      )}
    </div>
  );
}
