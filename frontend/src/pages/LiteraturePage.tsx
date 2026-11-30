import { useState, type FormEvent } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Edit3,
  ExternalLink,
  FileText,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import { Link, useParams } from "react-router-dom";
import {
  getDocumentFileUrl,
  useDeleteDocumentMutation,
  useProjectDocumentsQuery,
  useProjectSearchQuery,
  useRebuildEmbeddingsMutation,
  useRetryJobMutation,
  useRunDocumentOcrMutation,
  useUpdateDocumentMutation,
} from "../api/documents";
import { useProjectQuery } from "../api/projects";
import type { DocumentItem, ExtractionStatus, ReadingStatus, SearchMode } from "../api/types";
import { EditDocumentModal } from "../components/literature/EditDocumentModal";
import { ExtractedTextModal } from "../components/literature/ExtractedTextModal";
import { UploadPapersDialog } from "../components/literature/UploadPapersDialog";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { Panel } from "../components/ui/Panel";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../components/ui/StateBlock";

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function statusBadgeTone(status: ExtractionStatus): "ok" | "warning" | "error" | "neutral" {
  if (status === "ready") return "ok";
  if (status === "failed") return "error";
  if (status === "extracting" || status === "indexing" || status === "queued") return "warning";
  return "neutral";
}

function statusLabel(status: ExtractionStatus): string {
  const labels: Record<ExtractionStatus, string> = {
    uploaded: "Uploaded",
    queued: "Queued",
    extracting: "Extracting",
    indexing: "Indexing",
    ready: "Ready",
    failed: "Failed",
  };
  return labels[status];
}

export function LiteraturePage() {
  const { projectId = "" } = useParams<{ projectId: string }>();

  const [searchMode, setSearchMode] = useState<"metadata" | "passages">("metadata");
  const [passageRetrievalMode, setPassageRetrievalMode] = useState<SearchMode>("hybrid");
  const [search, setSearch] = useState("");
  const [passageInput, setPassageInput] = useState("");
  const [submittedPassageQuery, setSubmittedPassageQuery] = useState("");
  const [passageOffset, setPassageOffset] = useState(0);
  const PASSAGE_LIMIT = 15;

  const [extractionFilter, setExtractionFilter] = useState("all");
  const [readingFilter, setReadingFilter] = useState("all");
  const [sort, setSort] = useState<"newest" | "oldest" | "title">("newest");

  const [uploadOpen, setUploadOpen] = useState(false);
  const [inspectDoc, setInspectDoc] = useState<DocumentItem | null>(null);
  const [editDoc, setEditDoc] = useState<DocumentItem | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<DocumentItem | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const projectQuery = useProjectQuery(projectId);
  const documentsQuery = useProjectDocumentsQuery(projectId, {
    extractionStatus: extractionFilter,
    readingStatus: readingFilter,
    search: searchMode === "metadata" ? search : "",
    sort,
  });
  const passageSearchQuery = useProjectSearchQuery(
    projectId,
    searchMode === "passages" ? submittedPassageQuery : "",
    passageOffset,
    PASSAGE_LIMIT,
    passageRetrievalMode
  );

  const retryMutation = useRetryJobMutation(projectId);
  const updateMutation = useUpdateDocumentMutation(projectId);
  const deleteMutation = useDeleteDocumentMutation(projectId);
  const rebuildEmbeddingsMutation = useRebuildEmbeddingsMutation(projectId);
  const runOcrMutation = useRunDocumentOcrMutation(projectId);

  const items = documentsQuery.data?.items ?? [];

  const handlePassageSubmit = (e: FormEvent) => {
    e.preventDefault();
    setPassageOffset(0);
    setSubmittedPassageQuery(passageInput.trim());
  };

  const handleRetry = async (doc: DocumentItem) => {
    if (!doc.latest_job) return;
    await retryMutation.mutateAsync(doc.latest_job.id);
    setNotice(`Re-queued extraction for "${doc.title || doc.original_filename}".`);
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    const label = deleteTarget.title || deleteTarget.original_filename;
    await deleteMutation.mutateAsync(deleteTarget.id);
    setDeleteTarget(null);
    setNotice(`Removed "${label}" from the project library.`);
  };

  const handleRebuildEmbeddings = async () => {
    const result = await rebuildEmbeddingsMutation.mutateAsync();
    setNotice(
      `Indexed semantic embeddings for ${result.indexed_chunks} passage(s) in this project.`
    );
  };

  const handleRunOcr = async (doc: DocumentItem) => {
    await runOcrMutation.mutateAsync({ documentId: doc.id });
    setNotice(`Queued background OCR fallback for "${doc.title || doc.original_filename}".`);
  };

  return (
    <div className="rp-stack" style={{ gap: 20 }}>
      <div className="rp-page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="rp-page-title">Literature Library</h1>
          <p className="rp-page-subtitle">
            {projectQuery.data ? `Project: ${projectQuery.data.name} · ` : ""}
            Upload research PDFs, track extraction status, inspect extracted page text, and open
            original documents.
          </p>
        </div>

        <Button variant="primary" onClick={() => setUploadOpen(true)}>
          <Upload size={15} />
          Upload papers
        </Button>
      </div>

      {notice && <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
      {(retryMutation.error ||
        deleteMutation.error ||
        updateMutation.error ||
        rebuildEmbeddingsMutation.error ||
        runOcrMutation.error) && (
        <NoticeBanner
          tone="error"
          message={
            retryMutation.error?.message ||
            deleteMutation.error?.message ||
            updateMutation.error?.message ||
            rebuildEmbeddingsMutation.error?.message ||
            runOcrMutation.error?.message ||
            "Operation failed."
          }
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
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            <div className="rp-tabs" role="tablist" aria-label="Search mode">
              <button
                type="button"
                role="tab"
                aria-selected={searchMode === "metadata"}
                className={`rp-tab ${searchMode === "metadata" ? "active" : ""}`}
                onClick={() => setSearchMode("metadata")}
              >
                Papers
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={searchMode === "passages"}
                className={`rp-tab ${searchMode === "passages" ? "active" : ""}`}
                onClick={() => setSearchMode("passages")}
              >
                Full-Text Passages
              </button>
            </div>

            {searchMode === "metadata" ? (
              <>
                <div style={{ position: "relative", minWidth: 220 }}>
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
                    style={{ paddingLeft: 32, height: 34 }}
                    placeholder="Filter by title or filename..."
                    aria-label="Filter papers"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </div>

                <select
                  aria-label="Filter by extraction status"
                  className="rp-select"
                  style={{ width: 155, height: 34, padding: "0 10px" }}
                  value={extractionFilter}
                  onChange={(e) => setExtractionFilter(e.target.value)}
                >
                  <option value="all">All statuses</option>
                  <option value="ready">Ready</option>
                  <option value="processing">In progress</option>
                  <option value="failed">Failed</option>
                </select>

                <select
                  aria-label="Filter by reading status"
                  className="rp-select"
                  style={{ width: 145, height: 34, padding: "0 10px" }}
                  value={readingFilter}
                  onChange={(e) => setReadingFilter(e.target.value)}
                >
                  <option value="all">All reading</option>
                  <option value="unread">Unread</option>
                  <option value="reading">Reading</option>
                  <option value="read">Read</option>
                </select>
              </>
            ) : (
              <form
                onSubmit={handlePassageSubmit}
                style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}
              >
                <div style={{ position: "relative", minWidth: 280 }}>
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
                    style={{ paddingLeft: 32, height: 34 }}
                    placeholder='Search phrases or terms (e.g. "neural scaling")'
                    aria-label="Full-text passage search"
                    value={passageInput}
                    onChange={(e) => setPassageInput(e.target.value)}
                  />
                </div>
                <select
                  aria-label="Passage retrieval mode"
                  className="rp-select"
                  style={{ width: 205, height: 34, padding: "0 10px" }}
                  value={passageRetrievalMode}
                  onChange={(e) => {
                    setPassageOffset(0);
                    setPassageRetrievalMode(e.target.value as SearchMode);
                  }}
                >
                  <option value="hybrid">Hybrid (FTS5 + Semantic)</option>
                  <option value="lexical">Lexical (FTS5 only)</option>
                </select>
                <Button type="submit" variant="primary" size="sm" disabled={!passageInput.trim()}>
                  Search literature
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  loading={rebuildEmbeddingsMutation.isPending}
                  onClick={() => void handleRebuildEmbeddings()}
                >
                  Index embeddings
                </Button>
              </form>
            )}
          </div>

          {searchMode === "metadata" && (
            <select
              aria-label="Sort papers"
              className="rp-select"
              style={{ width: 145, height: 34, padding: "0 10px" }}
              value={sort}
              onChange={(e) => setSort(e.target.value as "newest" | "oldest" | "title")}
            >
              <option value="newest">Newest first</option>
              <option value="oldest">Oldest first</option>
              <option value="title">Title (A–Z)</option>
            </select>
          )}
        </div>

        {searchMode === "passages" ? (
          !submittedPassageQuery ? (
            <EmptyState
              icon={<Search size={18} />}
              title="Project-scoped full-text search"
              description='Search across all extracted papers in this project. Wrap words in quotes like "exact phrase" for exact phrase matching, or enter multiple terms.'
            />
          ) : passageSearchQuery.isLoading ? (
            <LoadingState label={`Searching project literature for "${submittedPassageQuery}"...`} />
          ) : passageSearchQuery.isError ? (
            <ErrorState
              message={passageSearchQuery.error.message}
              onRetry={() => void passageSearchQuery.refetch()}
            />
          ) : (passageSearchQuery.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              icon={<Search size={18} />}
              title="No matching passages found"
              description={`No extracted passages in this project matched "${submittedPassageQuery}". Only ready documents are searchable.`}
            />
          ) : (
            <div>
              <div
                style={{
                  padding: "10px 18px",
                  borderBottom: "1px solid var(--border-subtle)",
                  background: "var(--bg-subtle)",
                  fontSize: 12.5,
                  color: "var(--text-secondary)",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                }}
              >
                <span>
                  Showing {passageOffset + 1}–
                  {Math.min(passageOffset + PASSAGE_LIMIT, passageSearchQuery.data!.total)} of{" "}
                  {passageSearchQuery.data!.total} matching passage(s)
                </span>
                {passageSearchQuery.data!.total > PASSAGE_LIMIT && (
                  <div style={{ display: "flex", gap: 6 }}>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={passageOffset === 0}
                      onClick={() => setPassageOffset((o) => Math.max(0, o - PASSAGE_LIMIT))}
                    >
                      Previous
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={passageOffset + PASSAGE_LIMIT >= passageSearchQuery.data!.total}
                      onClick={() => setPassageOffset((o) => o + PASSAGE_LIMIT)}
                    >
                      Next
                    </Button>
                  </div>
                )}
              </div>

              {passageSearchQuery.data!.items.map((hit, idx) => (
                <div
                  key={hit.chunk_id}
                  style={{
                    padding: "14px 18px",
                    borderBottom:
                      idx === passageSearchQuery.data!.items.length - 1
                        ? "none"
                        : "1px solid var(--border-subtle)",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "flex-start",
                    gap: 16,
                  }}
                >
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <Link
                        to={`/projects/${projectId}/literature/${hit.document_id}?page=${hit.page_number}&q=${encodeURIComponent(submittedPassageQuery)}`}
                        style={{ fontWeight: 600, color: "var(--accent)" }}
                      >
                        {hit.document_title}
                      </Link>
                      <Badge tone="neutral">Page {hit.page_number}</Badge>
                      {hit.match_type && (
                        <Badge
                          tone={
                            hit.match_type === "hybrid"
                              ? "ok"
                              : hit.match_type === "semantic"
                                ? "warning"
                                : "neutral"
                          }
                        >
                          {hit.match_type === "hybrid"
                            ? "Hybrid match"
                            : hit.match_type === "semantic"
                              ? "Semantic match"
                              : "Lexical match"}
                        </Badge>
                      )}
                      {hit.publication_year && (
                        <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                          {hit.publication_year}
                        </span>
                      )}
                    </div>
                    {hit.authors.length > 0 && (
                      <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
                        {hit.authors.join(", ")}
                      </div>
                    )}
                    <p
                      style={{
                        marginTop: 6,
                        fontSize: 13.5,
                        color: "var(--text-primary)",
                        lineHeight: 1.55,
                      }}
                    >
                      {hit.snippet_parts.map((part, pIdx) =>
                        part.matched ? (
                          <mark
                            key={pIdx}
                            style={{
                              backgroundColor: "#fef08a",
                              color: "var(--text-primary)",
                              borderRadius: 2,
                              padding: "0 2px",
                              fontWeight: 600,
                            }}
                          >
                            {part.text}
                          </mark>
                        ) : (
                          <span key={pIdx}>{part.text}</span>
                        )
                      )}
                    </p>
                  </div>

                  <Link
                    to={`/projects/${projectId}/literature/${hit.document_id}?page=${hit.page_number}&q=${encodeURIComponent(submittedPassageQuery)}`}
                    style={{ flexShrink: 0 }}
                  >
                    <Button variant="secondary" size="sm">
                      Open page {hit.page_number} <ArrowRight size={13} />
                    </Button>
                  </Link>
                </div>
              ))}
            </div>
          )
        ) : documentsQuery.isLoading ? (
          <LoadingState label="Loading project literature..." />
        ) : documentsQuery.isError ? (
          <ErrorState
            message={documentsQuery.error.message}
            onRetry={() => void documentsQuery.refetch()}
          />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<BookOpen size={18} />}
            title={
              search.trim() || extractionFilter !== "all" || readingFilter !== "all"
                ? "No matching papers"
                : "No papers in this project yet"
            }
            description={
              search.trim() || extractionFilter !== "all" || readingFilter !== "all"
                ? "Clear your filters or upload additional PDFs."
                : "Upload one or more research PDFs. Originals are accessible immediately while background extraction runs."
            }
            action={
              <Button variant="primary" size="sm" onClick={() => setUploadOpen(true)}>
                <Upload size={14} />
                Upload papers
              </Button>
            }
          />
        ) : (
          <div className="rp-table-wrap">
            <table className="rp-table">
              <thead>
                <tr>
                  <th>Paper</th>
                  <th>Pages / Size</th>
                  <th>Processing</th>
                  <th>Reading</th>
                  <th style={{ textAlign: "right" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((doc) => (
                  <tr key={doc.id}>
                    <td style={{ maxWidth: 380 }}>
                      <Link
                        to={`/projects/${projectId}/literature/${doc.id}`}
                        style={{ fontWeight: 600, color: "var(--accent)" }}
                      >
                        {doc.title || doc.original_filename}
                      </Link>
                      <div style={{ fontSize: 12.5, color: "var(--text-secondary)", marginTop: 2 }}>
                        {doc.authors.length > 0 ? doc.authors.join(", ") : doc.original_filename}
                        {doc.publication_year ? ` · ${doc.publication_year}` : ""}
                      </div>
                      {doc.tags.length > 0 && (
                        <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginTop: 6 }}>
                          {doc.tags.map((tag) => (
                            <Badge key={tag} tone="neutral">
                              {tag}
                            </Badge>
                          ))}
                        </div>
                      )}
                      {doc.extraction_error && (
                        <div style={{ fontSize: 12, color: "var(--danger-text)", marginTop: 6 }}>
                          {doc.extraction_error}
                        </div>
                      )}
                      {doc.extraction_warnings.length > 0 && (
                        <div
                          style={{
                            fontSize: 12,
                            color: "var(--warning-text)",
                            marginTop: 6,
                            display: "flex",
                            alignItems: "center",
                            gap: 4,
                          }}
                        >
                          <AlertTriangle size={13} />
                          <span>{doc.extraction_warnings[0]}</span>
                        </div>
                      )}
                    </td>

                    <td style={{ fontSize: 12.5, color: "var(--text-secondary)", whiteSpace: "nowrap" }}>
                      <div>{doc.page_count !== null ? `${doc.page_count} pp.` : "—"}</div>
                      <div style={{ color: "var(--text-muted)" }}>{formatFileSize(doc.file_size)}</div>
                    </td>

                    <td style={{ whiteSpace: "nowrap" }}>
                      <Badge tone={statusBadgeTone(doc.extraction_status)}>
                        {statusLabel(doc.extraction_status)}
                      </Badge>
                    </td>

                    <td>
                      <select
                        aria-label={`Reading status for ${doc.title || doc.original_filename}`}
                        className="rp-select"
                        style={{ width: 112, height: 30, padding: "0 8px", fontSize: 12.5 }}
                        value={doc.reading_status}
                        onChange={(e) =>
                          updateMutation.mutate({
                            documentId: doc.id,
                            payload: { reading_status: e.target.value as ReadingStatus },
                          })
                        }
                      >
                        <option value="unread">Unread</option>
                        <option value="reading">Reading</option>
                        <option value="read">Read</option>
                      </select>
                    </td>

                    <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                      <div style={{ display: "inline-flex", gap: 6 }}>
                        <Link to={`/projects/${projectId}/literature/${doc.id}`}>
                          <Button variant="primary" size="sm" title="Open Paper Reader">
                            <BookOpen size={13} /> Read
                          </Button>
                        </Link>
                        <a href={getDocumentFileUrl(doc.id)} target="_blank" rel="noreferrer">
                          <Button variant="secondary" size="sm" title="Open raw PDF">
                            <ExternalLink size={13} /> PDF
                          </Button>
                        </a>

                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={doc.extraction_status !== "ready"}
                          onClick={() => setInspectDoc(doc)}
                          title="Inspect extracted page text"
                        >
                          <FileText size={13} /> Text
                        </Button>

                        {doc.extraction_status === "ready" &&
                          doc.extraction_warnings.some((w) =>
                            w.toLowerCase().includes("ocr")
                          ) && (
                            <Button
                              variant="secondary"
                              size="sm"
                              loading={runOcrMutation.isPending}
                              onClick={() => void handleRunOcr(doc)}
                              title="Queue OCR fallback for scanned/low-text pages"
                            >
                              Run OCR
                            </Button>
                          )}

                        {doc.extraction_status === "failed" && doc.latest_job && (
                          <Button
                            variant="secondary"
                            size="sm"
                            loading={retryMutation.isPending}
                            onClick={() => void handleRetry(doc)}
                          >
                            <RefreshCw size={13} /> Retry
                          </Button>
                        )}

                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setEditDoc(doc)}
                          aria-label={`Edit metadata for ${doc.title || doc.original_filename}`}
                        >
                          <Edit3 size={14} />
                        </Button>

                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setDeleteTarget(doc)}
                          aria-label={`Delete ${doc.title || doc.original_filename}`}
                        >
                          <Trash2 size={14} />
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

      <UploadPapersDialog
        open={uploadOpen}
        projectId={projectId}
        onClose={() => setUploadOpen(false)}
      />

      <ExtractedTextModal
        key={`inspect-${inspectDoc?.id ?? "none"}`}
        documentItem={inspectDoc}
        onClose={() => setInspectDoc(null)}
      />

      <EditDocumentModal
        key={`edit-${editDoc?.id ?? "none"}`}
        documentItem={editDoc}
        projectId={projectId}
        onClose={() => setEditDoc(null)}
      />

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title={`Remove "${deleteTarget?.title || deleteTarget?.original_filename}"?`}
        description="This permanently deletes the paper, its original PDF file, and its extracted text from this project."
        confirmLabel="Remove paper"
        confirmVariant="danger"
        loading={deleteMutation.isPending}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void handleDelete()}
      />
    </div>
  );
}
