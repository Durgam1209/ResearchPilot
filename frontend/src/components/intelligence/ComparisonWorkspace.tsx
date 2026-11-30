import { useEffect, useState } from "react";
import { BookmarkPlus, Columns3, ExternalLink, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import { apiRequest } from "../../api/client";
import { useSaveProjectNoteMutation } from "../../api/intelligence";
import {
  useComparePapersMutation,
  useComparisonsQuery,
  useDeleteComparisonMutation,
} from "../../api/release2";
import type { DocumentItem, EvidenceReference, PaperAnalysisResponse } from "../../api/types";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Panel } from "../ui/Panel";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../ui/StateBlock";

export function ComparisonWorkspace({
  projectId,
  readyDocs,
  chosenProvider,
}: {
  projectId: string;
  readyDocs: DocumentItem[];
  chosenProvider: string;
}) {
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [titleDraft, setTitleDraft] = useState("");
  const [activeCompId, setActiveCompId] = useState<string>("");
  const [inspectedRefs, setInspectedRefs] = useState<{
    heading: string;
    refs: EvidenceReference[];
  } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [prepError, setPrepError] = useState<string | null>(null);
  const [progressLabel, setProgressLabel] = useState<string | null>(null);
  const [refreshAnalysis, setRefreshAnalysis] = useState(false);

  const comparisonsQuery = useComparisonsQuery(projectId);
  const compareMutation = useComparePapersMutation(projectId);
  const deleteCompMutation = useDeleteComparisonMutation(projectId);
  const saveNoteMutation = useSaveProjectNoteMutation(projectId);

  const comparisons = comparisonsQuery.data?.items ?? [];
  const activeComparison =
    comparisons.find((c) => c.id === activeCompId) ?? comparisons[0] ?? null;

  useEffect(() => {
    if (!activeCompId && comparisons.length > 0) {
      setActiveCompId(comparisons[0].id);
    }
  }, [activeCompId, comparisons]);

  const toggleDoc = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const handleCompare = async () => {
    setPrepError(null);
    try {
      // Analyze each paper individually first so local CPU inference never stacks
      // N separate LLM calls inside a single /compare HTTP request timeout.
      for (let i = 0; i < selectedIds.length; i += 1) {
        const docId = selectedIds[i];
        const doc = readyDocs.find((d) => d.id === docId);
        const docName = doc?.title || doc?.original_filename || `Paper ${i + 1}`;
        setProgressLabel(`Checking analysis (${i + 1}/${selectedIds.length}): ${docName}...`);
        const cached = await apiRequest<PaperAnalysisResponse | null>(
          `/api/documents/${docId}/analysis`
        );
        if (!cached || refreshAnalysis) {
          setProgressLabel(`Extracting structured facts (${i + 1}/${selectedIds.length}): ${docName}...`);
          await apiRequest<PaperAnalysisResponse>(`/api/documents/${docId}/analyze`, {
            method: "POST",
            body: JSON.stringify({
              provider: chosenProvider || undefined,
              refresh: refreshAnalysis,
            }),
          });
        }
      }
      setProgressLabel("Building side-by-side comparison matrix...");
      const created = await compareMutation.mutateAsync({
        document_ids: selectedIds,
        title: titleDraft.trim() || null,
        provider: chosenProvider || undefined,
        refresh: refreshAnalysis,
      });
      setActiveCompId(created.id);
      setTitleDraft("");
      setInspectedRefs(null);
      setNotice("Comparison matrix generated with verified page references.");
    } catch (err) {
      setPrepError(err instanceof Error ? err.message : "Failed to compare selected papers.");
    } finally {
      setProgressLabel(null);
    }
  };

  const handleSaveAsNote = async () => {
    if (!activeComparison) return;
    const lines = activeComparison.dimensions.map((row) => {
      const cellsText = row.cells
        .map((c) => {
          const val = c.status === "identified" && c.value ? c.value : "Not identified";
          const pages = c.citations.map((cit) => `p. ${cit.page_number}`).join(", ");
          return `- ${c.document_title}: ${val}${pages ? ` [${pages}]` : ""}`;
        })
        .join("\n");
      return `## ${row.label}\n${cellsText}`;
    });
    await saveNoteMutation.mutateAsync({
      title: `Comparison: ${activeComparison.title}`,
      content: lines.join("\n\n"),
    });
    setNotice("Saved comparison table to project notes.");
  };

  return (
    <div className="rp-stack" style={{ gap: 16 }}>
      {notice && <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
      {(prepError || compareMutation.error) && (
        <NoticeBanner tone="error" message={prepError || compareMutation.error?.message || ""} />
      )}
      {progressLabel && <NoticeBanner tone="info" message={progressLabel} />}

      <Panel title="Compare papers side by side">
        {readyDocs.length < 2 ? (
          <EmptyState
            icon={<Columns3 size={18} />}
            title="At least two extracted papers required"
            description="Upload and extract two or more PDFs in the Literature Library to compare methodology, datasets, metrics, findings, and limitations."
          />
        ) : (
          <div className="rp-stack" style={{ gap: 12 }}>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
              <input
                className="rp-input"
                style={{ maxWidth: 320 }}
                placeholder="Optional comparison title..."
                value={titleDraft}
                onChange={(e) => setTitleDraft(e.target.value)}
              />
              <Button
                variant="primary"
                size="sm"
                loading={Boolean(progressLabel) || compareMutation.isPending}
                disabled={selectedIds.length < 2 || Boolean(progressLabel)}
                onClick={() => void handleCompare()}
              >
                <Columns3 size={14} /> Compare {selectedIds.length} selected paper(s)
              </Button>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5, cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={refreshAnalysis}
                  onChange={(e) => setRefreshAnalysis(e.target.checked)}
                />
                <span>Re-extract paper facts (ignore cache)</span>
              </label>
            </div>

            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              {readyDocs.map((doc) => (
                <label
                  key={doc.id}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    padding: "6px 10px",
                    borderRadius: "var(--radius-sm)",
                    border: "1px solid var(--border-subtle)",
                    background: selectedIds.includes(doc.id) ? "var(--accent-tint)" : "var(--bg-subtle)",
                    fontSize: 12.5,
                    cursor: "pointer",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(doc.id)}
                    onChange={() => toggleDoc(doc.id)}
                  />
                  <span>{doc.title || doc.original_filename}</span>
                </label>
              ))}
            </div>
          </div>
        )}
      </Panel>

      {comparisonsQuery.isLoading ? (
        <LoadingState label="Loading saved comparisons..." />
      ) : comparisonsQuery.isError ? (
        <ErrorState message={comparisonsQuery.error.message} />
      ) : comparisons.length > 0 && activeComparison ? (
        <div className="rp-stack" style={{ gap: 16 }}>
          <Panel
            title={activeComparison.title}
            actions={
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <Badge tone="warning">Provisional AI extraction · Verify sources</Badge>
                {comparisons.length > 1 && (
                  <select
                    aria-label="Select saved comparison"
                    className="rp-select"
                    style={{ width: 210, height: 30, padding: "0 8px", fontSize: 12.5 }}
                    value={activeComparison.id}
                    onChange={(e) => {
                      setActiveCompId(e.target.value);
                      setInspectedRefs(null);
                    }}
                  >
                    {comparisons.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.title}
                      </option>
                    ))}
                  </select>
                )}
                <Button
                  variant="secondary"
                  size="sm"
                  loading={saveNoteMutation.isPending}
                  onClick={() => void handleSaveAsNote()}
                >
                  <BookmarkPlus size={13} /> Save as note
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => deleteCompMutation.mutate(activeComparison.id)}
                  aria-label="Delete comparison"
                >
                  <Trash2 size={14} />
                </Button>
              </div>
            }
            noPadding
          >
            <div className="rp-table-wrap">
              <table className="rp-table">
                <thead>
                  <tr>
                    <th style={{ width: 160 }}>Dimension</th>
                    {activeComparison.document_titles.map((title, idx) => (
                      <th key={activeComparison.document_ids[idx]}>{title}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {activeComparison.dimensions.map((row) => (
                    <tr key={row.dimension}>
                      <td style={{ fontWeight: 600 }}>{row.label}</td>
                      {row.cells.map((cell) => (
                        <td key={cell.document_id} style={{ minWidth: 220 }}>
                          {cell.status === "identified" && cell.value ? (
                            <div className="rp-stack" style={{ gap: 6 }}>
                              <div style={{ fontSize: 13 }}>{cell.value}</div>
                              <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                                {cell.citations.map((cit) => (
                                  <button
                                    key={cit.chunk_id}
                                    type="button"
                                    className="rp-citation-chip"
                                    onClick={() =>
                                      setInspectedRefs({
                                        heading: `${row.label} — ${cell.document_title}`,
                                        refs: cell.citations,
                                      })
                                    }
                                  >
                                    Page {cit.page_number}
                                  </button>
                                ))}
                              </div>
                            </div>
                          ) : (
                            <span style={{ color: "var(--text-muted)", fontStyle: "italic", fontSize: 12.5 }}>
                              Not reported
                            </span>
                          )}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          {inspectedRefs && (
            <Panel
              title={`Supporting evidence: ${inspectedRefs.heading}`}
              actions={
                <Button variant="ghost" size="sm" onClick={() => setInspectedRefs(null)}>
                  Close
                </Button>
              }
            >
              <div className="rp-stack" style={{ gap: 10 }}>
                {inspectedRefs.refs.map((ref) => (
                  <div
                    key={ref.chunk_id}
                    style={{
                      padding: 10,
                      borderRadius: "var(--radius-sm)",
                      background: "var(--bg-subtle)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong>
                        {ref.document_title} · Page {ref.page_number}
                      </strong>
                      <Link
                        to={`/projects/${projectId}/literature/${ref.document_id}?page=${ref.page_number}`}
                      >
                        <Button variant="secondary" size="sm">
                          <ExternalLink size={12} /> Open page {ref.page_number}
                        </Button>
                      </Link>
                    </div>
                    <p style={{ marginTop: 6, fontSize: 12.5, color: "var(--text-secondary)" }}>
                      &ldquo;{ref.quoted_excerpt}&rdquo;
                    </p>
                  </div>
                ))}
              </div>
            </Panel>
          )}
        </div>
      ) : null}
    </div>
  );
}
