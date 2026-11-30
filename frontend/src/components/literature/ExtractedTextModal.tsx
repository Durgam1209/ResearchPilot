import { useState } from "react";
import { AlertTriangle, ExternalLink, X } from "lucide-react";
import { getDocumentFileUrl, useDocumentPagesQuery } from "../../api/documents";
import type { DocumentItem } from "../../api/types";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { EmptyState, ErrorState, LoadingState } from "../ui/StateBlock";

export function ExtractedTextModal({
  documentItem,
  onClose,
}: {
  documentItem: DocumentItem | null;
  onClose: () => void;
}) {
  const [selectedIndex, setSelectedIndex] = useState(0);

  const pagesQuery = useDocumentPagesQuery(documentItem?.id, Boolean(documentItem));

  if (!documentItem) {
    return null;
  }

  const pages = pagesQuery.data?.pages ?? [];
  const activePage = pages[selectedIndex] ?? pages[0];

  return (
    <div
      className="rp-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="extracted-text-title"
    >
      <div className="rp-modal" style={{ maxWidth: 820 }}>
        <div className="rp-modal-header">
          <div style={{ minWidth: 0 }}>
            <h2
              id="extracted-text-title"
              className="rp-panel-title"
              style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
            >
              {documentItem.title || documentItem.original_filename}
            </h2>
            <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
              Inspectable page-by-page extracted text ({documentItem.page_count ?? "—"} pages)
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <a href={getDocumentFileUrl(documentItem.id)} target="_blank" rel="noreferrer">
              <Button variant="secondary" size="sm">
                <ExternalLink size={14} /> Open PDF
              </Button>
            </a>
            <Button variant="ghost" size="sm" onClick={onClose} aria-label="Close text inspector">
              <X size={16} />
            </Button>
          </div>
        </div>

        <div className="rp-modal-body rp-stack">
          {documentItem.extraction_warnings.length > 0 && (
            <div className="rp-banner" style={{ background: "var(--warning-bg)", borderColor: "var(--warning-border)", color: "var(--warning-text)" }}>
              <div style={{ display: "flex", gap: 8, alignItems: "flex-start" }}>
                <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
                <div>
                  {documentItem.extraction_warnings.map((warning, i) => (
                    <div key={i}>{warning}</div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {pagesQuery.isLoading ? (
            <LoadingState label="Loading extracted pages..." />
          ) : pagesQuery.isError ? (
            <ErrorState
              message={pagesQuery.error.message}
              onRetry={() => void pagesQuery.refetch()}
            />
          ) : pages.length === 0 ? (
            <EmptyState
              icon={<AlertTriangle size={18} />}
              title="No extracted text available"
              description={
                documentItem.extraction_status === "failed"
                  ? documentItem.extraction_error ||
                    "Extraction failed. The original PDF remains accessible."
                  : "Extraction has not completed yet."
              }
            />
          ) : (
            <div className="rp-stack" style={{ gap: 12 }}>
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 10,
                  flexWrap: "wrap",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <label htmlFor="page-jump-select" className="rp-label">
                    Page
                  </label>
                  <select
                    id="page-jump-select"
                    className="rp-select"
                    style={{ width: 140, height: 32, padding: "0 8px" }}
                    value={activePage?.page_index ?? 0}
                    onChange={(e) => setSelectedIndex(Number(e.target.value))}
                  >
                    {pages.map((p, idx) => (
                      <option key={p.id} value={idx}>
                        Page {p.page_number}
                      </option>
                    ))}
                  </select>
                  {activePage && (
                    <Badge tone={activePage.extraction_status === "success" ? "ok" : "warning"}>
                      {activePage.extraction_status}
                    </Badge>
                  )}
                </div>

                <div style={{ display: "flex", gap: 6 }}>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={selectedIndex <= 0}
                    onClick={() => setSelectedIndex((prev) => Math.max(0, prev - 1))}
                  >
                    Previous
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={selectedIndex >= pages.length - 1}
                    onClick={() => setSelectedIndex((prev) => Math.min(pages.length - 1, prev + 1))}
                  >
                    Next
                  </Button>
                </div>
              </div>

              {activePage?.extraction_metadata?.warning && (
                <div style={{ fontSize: 12.5, color: "var(--warning-text)" }}>
                  {activePage.extraction_metadata.warning}
                </div>
              )}

              <pre
                style={{
                  margin: 0,
                  padding: 16,
                  background: "var(--bg-subtle)",
                  border: "1px solid var(--border-subtle)",
                  borderRadius: "var(--radius-sm)",
                  fontFamily: "var(--font-mono)",
                  fontSize: 12.5,
                  lineHeight: 1.6,
                  whiteSpace: "pre-wrap",
                  maxHeight: "48vh",
                  overflowY: "auto",
                }}
              >
                {activePage?.extracted_text || "(No text extracted on this page)"}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
