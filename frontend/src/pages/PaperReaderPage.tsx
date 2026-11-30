import { Fragment, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Bookmark,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  Highlighter,
  List,
  Search,
  Sparkles,
  StickyNote,
  Trash2,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import {
  useCreateDocumentNoteMutation,
  useCreateHighlightMutation,
  useDeleteHighlightMutation,
  useDeleteNoteMutation,
  useDocumentHighlightsQuery,
  useDocumentNotesQuery,
  useDocumentQuery,
  useDocumentSearchQuery,
} from "../api/annotations";
import { getDocumentFileUrl, useDocumentPagesQuery } from "../api/documents";
import type { HighlightColor, HighlightItem } from "../api/types";
import {
  PdfPageViewport,
  PdfThumbnail,
  usePdfDocument,
  type PdfOutlineNode,
} from "../components/reader/PdfViewer";
import { PaperAiPanel } from "../components/reader/PaperAiPanel";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../components/ui/StateBlock";

const HIGHLIGHT_COLORS: { id: HighlightColor; label: string; bg: string }[] = [
  { id: "amber", label: "Amber", bg: "#fef08a" },
  { id: "blue", label: "Blue", bg: "#bfdbfe" },
  { id: "green", label: "Green", bg: "#bbf7d0" },
  { id: "pink", label: "Pink", bg: "#fbcfe8" },
];

function colorBg(color: HighlightColor): string {
  return HIGHLIGHT_COLORS.find((c) => c.id === color)?.bg ?? "#fef08a";
}

function renderAnnotatedText(
  text: string,
  pageHighlights: HighlightItem[],
  searchNeedle: string
) {
  const ranges: { start: number; end: number; bg: string; title?: string }[] = [];

  for (const hl of pageHighlights) {
    if (
      hl.start_offset !== null &&
      hl.end_offset !== null &&
      hl.start_offset >= 0 &&
      hl.end_offset <= text.length &&
      hl.end_offset > hl.start_offset
    ) {
      ranges.push({
        start: hl.start_offset,
        end: hl.end_offset,
        bg: colorBg(hl.color),
        title: hl.note ?? undefined,
      });
    }
  }

  if (searchNeedle.trim()) {
    const lower = text.toLowerCase();
    const q = searchNeedle.trim().toLowerCase();
    let idx = 0;
    while ((idx = lower.indexOf(q, idx)) !== -1) {
      ranges.push({ start: idx, end: idx + q.length, bg: "#fde047", title: "Search match" });
      idx += q.length;
    }
  }

  if (ranges.length === 0) {
    return text;
  }

  ranges.sort((a, b) => a.start - b.start);
  const nonOverlapping: typeof ranges = [];
  let cursor = 0;
  for (const r of ranges) {
    if (r.start >= cursor) {
      nonOverlapping.push(r);
      cursor = r.end;
    }
  }

  const parts: ReactNode[] = [];
  let pos = 0;
  nonOverlapping.forEach((range, index) => {
    if (range.start > pos) {
      parts.push(<Fragment key={`t-${index}`}>{text.slice(pos, range.start)}</Fragment>);
    }
    parts.push(
      <mark
        key={`m-${index}`}
        title={range.title}
        style={{
          backgroundColor: range.bg,
          color: "var(--text-primary)",
          borderRadius: 2,
          padding: "0 1px",
        }}
      >
        {text.slice(range.start, range.end)}
      </mark>
    );
    pos = range.end;
  });
  if (pos < text.length) {
    parts.push(<Fragment key="t-end">{text.slice(pos)}</Fragment>);
  }
  return parts;
}

function OutlineList({
  nodes,
  onJump,
  depth = 0,
}: {
  nodes: PdfOutlineNode[];
  onJump: (page: number) => void;
  depth?: number;
}) {
  return (
    <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {nodes.map((node, idx) => (
        <li key={`${depth}-${idx}-${node.title}`}>
          <button
            type="button"
            disabled={!node.pageNumber}
            onClick={() => node.pageNumber && onJump(node.pageNumber)}
            className="rp-outline-item"
            style={{ paddingLeft: 10 + depth * 12 }}
          >
            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {node.title}
            </span>
            {node.pageNumber && <span className="rp-mono">{node.pageNumber}</span>}
          </button>
          {node.items.length > 0 && (
            <OutlineList nodes={node.items} onJump={onJump} depth={depth + 1} />
          )}
        </li>
      ))}
    </ul>
  );
}

export function PaperReaderPage() {
  const { projectId = "", documentId = "" } = useParams<{
    projectId: string;
    documentId: string;
  }>();
  const [searchParams, setSearchParams] = useSearchParams();

  const initialPage = Math.max(1, Number(searchParams.get("page") || "1") || 1);
  const initialQuery = searchParams.get("q") ?? "";
  const [pageNumber, setPageNumber] = useState<number>(initialPage);
  const [pageInput, setPageInput] = useState<string>(String(initialPage));
  const [zoom, setZoom] = useState<number>(1.15);

  const [leftTab, setLeftTab] = useState<"pages" | "outline">("pages");
  const [rightTab, setRightTab] = useState<"text" | "search" | "notes" | "ai">("text");

  const [searchQuery, setSearchQuery] = useState(initialQuery);
  const [submittedSearch, setSubmittedSearch] = useState(initialQuery.replaceAll('"', "").trim());
  const [selectedPassage, setSelectedPassage] = useState<{
    text: string;
    startOffset: number | null;
    endOffset: number | null;
    anchorTop: number;
  } | null>(null);
  const [highlightColor, setHighlightColor] = useState<HighlightColor>("amber");
  const [highlightNote, setHighlightNote] = useState("");

  const [noteTitle, setNoteTitle] = useState("");
  const [noteContent, setNoteContent] = useState("");
  const [anchorNoteToPage, setAnchorNoteToPage] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);

  const extractedPreRef = useRef<HTMLPreElement | null>(null);
  const rightPaneRef = useRef<HTMLElement | null>(null);

  const docQuery = useDocumentQuery(documentId);
  const pagesQuery = useDocumentPagesQuery(
    documentId,
    docQuery.data?.extraction_status === "ready"
  );
  const highlightsQuery = useDocumentHighlightsQuery(documentId);
  const notesQuery = useDocumentNotesQuery(documentId);
  const searchResultsQuery = useDocumentSearchQuery(documentId, submittedSearch);

  const createHighlight = useCreateHighlightMutation(documentId);
  const deleteHighlight = useDeleteHighlightMutation(documentId);
  const createNote = useCreateDocumentNoteMutation(documentId);
  const deleteNote = useDeleteNoteMutation(documentId);

  const fileUrl = getDocumentFileUrl(documentId);
  const downloadUrl = getDocumentFileUrl(documentId, true);
  const pdfState = usePdfDocument(fileUrl);

  const totalPages = pdfState.numPages || docQuery.data?.page_count || 0;

  const goToPage = (target: number) => {
    const clamped = totalPages > 0 ? Math.min(Math.max(1, target), totalPages) : Math.max(1, target);
    setPageNumber(clamped);
    setPageInput(String(clamped));
    setSelectedPassage(null);
    setSearchParams({ page: String(clamped) }, { replace: true });
  };

  useEffect(() => {
    setPageInput(String(pageNumber));
  }, [pageNumber]);

  const currentPageIndex = pageNumber - 1;
  const extractedPages = pagesQuery.data?.pages ?? [];
  const currentExtractedPage = extractedPages.find((p) => p.page_index === currentPageIndex);
  const currentPageHighlights = useMemo(
    () => (highlightsQuery.data?.items ?? []).filter((h) => h.page_index === currentPageIndex),
    [highlightsQuery.data?.items, currentPageIndex]
  );

  const handleTextSelection = () => {
    const container = extractedPreRef.current;
    const selection = window.getSelection();
    if (!container || !selection || selection.rangeCount === 0) return;
    const selected = selection.toString().trim();
    if (!selected) {
      setSelectedPassage(null);
      return;
    }
    if (!container.contains(selection.anchorNode) || !container.contains(selection.focusNode)) {
      return;
    }
    const pageText = currentExtractedPage?.extracted_text ?? "";
    const idx = pageText.indexOf(selected);
    const range = selection.getRangeAt(0);
    const selRect = range.getBoundingClientRect();
    const paneRect = rightPaneRef.current?.getBoundingClientRect();
    let anchorTop = 48;
    if (paneRect) {
      const cardHeight = 148;
      const spaceAbove = selRect.top - paneRect.top;
      const preferred =
        spaceAbove >= cardHeight + 48
          ? spaceAbove - cardHeight - 8
          : selRect.bottom - paneRect.top + 8;
      anchorTop = Math.max(46, Math.min(preferred, Math.max(46, paneRect.height - cardHeight - 12)));
    }
    setSelectedPassage({
      text: selected,
      startOffset: idx >= 0 ? idx : null,
      endOffset: idx >= 0 ? idx + selected.length : null,
      anchorTop,
    });
  };

  const handleSaveHighlight = async () => {
    if (!selectedPassage) return;
    await createHighlight.mutateAsync({
      page_index: currentPageIndex,
      selected_text: selectedPassage.text,
      start_offset: selectedPassage.startOffset,
      end_offset: selectedPassage.endOffset,
      color: highlightColor,
      note: highlightNote.trim() || null,
    });
    setSelectedPassage(null);
    setHighlightNote("");
    window.getSelection()?.removeAllRanges();
    setNotice(`Saved highlight on page ${pageNumber}.`);
  };

  const handleSaveSelectionAsNote = async () => {
    if (!selectedPassage) return;
    await createNote.mutateAsync({
      title: `Passage from page ${pageNumber}`,
      content: selectedPassage.text,
      page_index: currentPageIndex,
    });
    setSelectedPassage(null);
    window.getSelection()?.removeAllRanges();
    setNotice(`Saved passage as a note anchored to page ${pageNumber}.`);
  };

  const handleCreateNote = async (e: FormEvent) => {
    e.preventDefault();
    if (!noteContent.trim()) return;
    await createNote.mutateAsync({
      title: noteTitle.trim() || null,
      content: noteContent.trim(),
      page_index: anchorNoteToPage ? currentPageIndex : null,
    });
    setNoteTitle("");
    setNoteContent("");
    setNotice("Note saved.");
  };

  if (docQuery.isLoading) {
    return <LoadingState label="Opening paper reader..." />;
  }

  if (docQuery.isError) {
    return (
      <ErrorState
        title="Document not found"
        message={docQuery.error.message}
        onRetry={() => void docQuery.refetch()}
      />
    );
  }

  const doc = docQuery.data;
  if (!doc) return null;

  return (
    <div className="rp-reader-shell">
      <div className="rp-reader-toolbar">
        <div className="rp-reader-toolbar-left">
          <Link to={`/projects/${projectId}/literature`}>
            <Button variant="ghost" size="sm">
              <ArrowLeft size={15} /> Library
            </Button>
          </Link>
          <div style={{ minWidth: 0 }}>
            <div className="rp-reader-doc-title">{doc.title || doc.original_filename}</div>
            <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
              {doc.authors.length > 0 ? doc.authors.join(", ") : doc.original_filename}
            </div>
          </div>
        </div>

        <div className="rp-reader-controls">
          <Button
            variant="secondary"
            size="sm"
            disabled={pageNumber <= 1}
            onClick={() => goToPage(pageNumber - 1)}
            aria-label="Previous page"
          >
            <ChevronLeft size={15} />
          </Button>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const parsed = Number(pageInput);
              if (!Number.isNaN(parsed)) goToPage(parsed);
            }}
            style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
          >
            <input
              aria-label="Current page number"
              className="rp-input"
              style={{ width: 54, height: 30, textAlign: "center", padding: "0 6px" }}
              value={pageInput}
              onChange={(e) => setPageInput(e.target.value)}
            />
            <span style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
              / {totalPages || "—"}
            </span>
          </form>
          <Button
            variant="secondary"
            size="sm"
            disabled={totalPages > 0 ? pageNumber >= totalPages : false}
            onClick={() => goToPage(pageNumber + 1)}
            aria-label="Next page"
          >
            <ChevronRight size={15} />
          </Button>
        </div>

        <div className="rp-reader-controls">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setZoom((z) => Math.max(0.6, Number((z - 0.15).toFixed(2))))}
            aria-label="Zoom out"
          >
            <ZoomOut size={14} />
          </Button>
          <span className="rp-mono" style={{ minWidth: 46, textAlign: "center" }}>
            {Math.round(zoom * 100)}%
          </span>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setZoom((z) => Math.min(2.5, Number((z + 0.15).toFixed(2))))}
            aria-label="Zoom in"
          >
            <ZoomIn size={14} />
          </Button>
          <a href={downloadUrl}>
            <Button variant="secondary" size="sm" title="Download original PDF">
              <Download size={14} /> Original
            </Button>
          </a>
        </div>
      </div>

      {notice && (
        <div style={{ padding: "8px 14px 0" }}>
          <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />
        </div>
      )}

      <div className="rp-reader-grid">
        {/* Left Navigation Panel */}
        <aside className="rp-reader-pane rp-reader-left" aria-label="Document navigation">
          <div className="rp-pane-tabs">
            <button
              type="button"
              className={`rp-pane-tab ${leftTab === "pages" ? "active" : ""}`}
              onClick={() => setLeftTab("pages")}
            >
              <List size={13} /> Pages
            </button>
            <button
              type="button"
              className={`rp-pane-tab ${leftTab === "outline" ? "active" : ""}`}
              onClick={() => setLeftTab("outline")}
            >
              <Bookmark size={13} /> Outline
            </button>
          </div>

          <div className="rp-pane-scroll">
            {leftTab === "pages" ? (
              pdfState.pdfDoc ? (
                <div className="rp-thumb-list">
                  {Array.from({ length: pdfState.numPages }, (_, i) => i + 1).map((num) => (
                    <PdfThumbnail
                      key={num}
                      pdfDoc={pdfState.pdfDoc!}
                      pageNumber={num}
                      active={num === pageNumber}
                      onSelect={() => goToPage(num)}
                    />
                  ))}
                </div>
              ) : (
                <div style={{ padding: 14, fontSize: 12.5, color: "var(--text-muted)" }}>
                  Loading page thumbnails...
                </div>
              )
            ) : pdfState.outline.length > 0 ? (
              <OutlineList nodes={pdfState.outline} onJump={goToPage} />
            ) : (
              <div style={{ padding: 14, fontSize: 12.5, color: "var(--text-muted)" }}>
                This PDF has no embedded outline bookmarks.
              </div>
            )}
          </div>
        </aside>

        {/* Center Original PDF Viewport */}
        <section className="rp-reader-center" aria-label="PDF viewer">
          <PdfPageViewport
            pdfDoc={pdfState.pdfDoc}
            pageNumber={pageNumber}
            zoom={zoom}
            loading={pdfState.loading}
            error={pdfState.error}
            downloadUrl={downloadUrl}
          />
        </section>

        {/* Right Contextual Evidence & Annotations Panel */}
        <aside
          ref={rightPaneRef}
          className="rp-reader-pane rp-reader-right"
          aria-label="Extracted text and annotations"
        >
          <div className="rp-pane-tabs">
            <button
              type="button"
              className={`rp-pane-tab ${rightTab === "text" ? "active" : ""}`}
              onClick={() => {
                setRightTab("text");
              }}
            >
              <FileText size={13} /> Text
            </button>
            <button
              type="button"
              className={`rp-pane-tab ${rightTab === "search" ? "active" : ""}`}
              onClick={() => {
                setSelectedPassage(null);
                setRightTab("search");
              }}
            >
              <Search size={13} /> Search
            </button>
            <button
              type="button"
              className={`rp-pane-tab ${rightTab === "notes" ? "active" : ""}`}
              onClick={() => {
                setSelectedPassage(null);
                setRightTab("notes");
              }}
            >
              <StickyNote size={13} /> Notes
            </button>
            <button
              type="button"
              className={`rp-pane-tab ${rightTab === "ai" ? "active" : ""}`}
              onClick={() => {
                setSelectedPassage(null);
                setRightTab("ai");
              }}
            >
              <Sparkles size={13} /> AI
            </button>
          </div>

          {rightTab === "text" && selectedPassage && (
            <div
              className="rp-selection-card rp-selection-floating"
              style={{ top: selectedPassage.anchorTop }}
              role="dialog"
              aria-label="Highlight or save selected passage"
            >
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  marginBottom: 6,
                }}
              >
                <span style={{ fontSize: 12, fontWeight: 600 }}>
                  Selected passage ({selectedPassage.text.length} chars)
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedPassage(null);
                    window.getSelection()?.removeAllRanges();
                  }}
                  aria-label="Dismiss selection toolbar"
                  style={{
                    background: "none",
                    border: "none",
                    padding: 2,
                    cursor: "pointer",
                    color: "var(--text-secondary)",
                    display: "inline-flex",
                  }}
                >
                  <X size={14} />
                </button>
              </div>
              <div style={{ display: "flex", gap: 6, marginBottom: 8, alignItems: "center" }}>
                {HIGHLIGHT_COLORS.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => setHighlightColor(c.id)}
                    aria-label={`Highlight color ${c.label}`}
                    style={{
                      width: 20,
                      height: 20,
                      borderRadius: 999,
                      background: c.bg,
                      border:
                        highlightColor === c.id
                          ? "2px solid var(--text-primary)"
                          : "1px solid var(--border-strong)",
                      cursor: "pointer",
                    }}
                  />
                ))}
              </div>
              <input
                className="rp-input"
                style={{ marginBottom: 8, padding: "6px 8px", fontSize: 12.5 }}
                placeholder="Optional annotation note..."
                value={highlightNote}
                onChange={(e) => setHighlightNote(e.target.value)}
              />
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <Button
                  variant="primary"
                  size="sm"
                  loading={createHighlight.isPending}
                  onClick={() => void handleSaveHighlight()}
                >
                  <Highlighter size={13} /> Highlight
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  loading={createNote.isPending}
                  onClick={() => void handleSaveSelectionAsNote()}
                >
                  Save as note
                </Button>
              </div>
            </div>
          )}

          <div className="rp-pane-scroll" style={{ padding: 14 }}>
            {rightTab === "text" && (
              <div className="rp-stack" style={{ gap: 12 }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                  <span style={{ fontWeight: 600, fontSize: 13 }}>Page {pageNumber} extracted text</span>
                  {currentExtractedPage && (
                    <Badge tone={currentExtractedPage.extraction_status === "success" ? "ok" : "warning"}>
                      {currentExtractedPage.extraction_status}
                    </Badge>
                  )}
                </div>

                {doc.extraction_status !== "ready" ? (
                  <EmptyState
                    icon={<AlertTriangle size={18} />}
                    title={
                      doc.extraction_status === "failed"
                        ? "Text extraction unavailable"
                        : `Extraction is ${doc.extraction_status}`
                    }
                    description={
                      doc.extraction_error ||
                      "The original PDF remains readable on the left while text extraction completes or is retried."
                    }
                  />
                ) : pagesQuery.isLoading ? (
                  <LoadingState label="Loading extracted text..." />
                ) : (
                  <>
                    {currentExtractedPage?.extraction_metadata?.warning && (
                      <NoticeBanner
                        tone="info"
                        message={currentExtractedPage.extraction_metadata.warning}
                      />
                    )}

                    <pre
                      ref={extractedPreRef}
                      onMouseUp={handleTextSelection}
                      className="rp-extracted-pre"
                    >
                      {currentExtractedPage?.extracted_text
                        ? renderAnnotatedText(
                            currentExtractedPage.extracted_text,
                            currentPageHighlights,
                            submittedSearch
                          )
                        : "(No extractable text found on this page)"}
                    </pre>
                    <p style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                      Tip: Select text above to save a persistent highlight or note anchored to page{" "}
                      {pageNumber}.
                    </p>
                  </>
                )}
              </div>
            )}

            {rightTab === "search" && (
              <div className="rp-stack" style={{ gap: 12 }}>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    setSubmittedSearch(searchQuery.trim());
                  }}
                  style={{ display: "flex", gap: 8 }}
                >
                  <input
                    type="search"
                    className="rp-input"
                    placeholder="Search inside this paper..."
                    aria-label="Search within paper"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                  />
                  <Button type="submit" variant="primary" size="sm" disabled={!searchQuery.trim()}>
                    Search
                  </Button>
                </form>

                {!submittedSearch ? (
                  <p style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                    Enter a keyword or exact phrase to find matching pages in this document.
                  </p>
                ) : searchResultsQuery.isLoading ? (
                  <LoadingState label="Searching pages..." />
                ) : searchResultsQuery.isError ? (
                  <ErrorState message={searchResultsQuery.error.message} />
                ) : (searchResultsQuery.data?.matches.length ?? 0) === 0 ? (
                  <EmptyState
                    icon={<Search size={18} />}
                    title="No matches found"
                    description={`"${submittedSearch}" did not appear in the extracted text of this document.`}
                  />
                ) : (
                  <div className="rp-stack" style={{ gap: 8 }}>
                    <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                      {searchResultsQuery.data!.total_matches} match(es) across{" "}
                      {searchResultsQuery.data!.matches.length} page(s)
                    </div>
                    {searchResultsQuery.data!.matches.map((match) => (
                      <button
                        key={match.page_id}
                        type="button"
                        className="rp-search-hit"
                        onClick={() => {
                          goToPage(match.page_number);
                          setRightTab("text");
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 600 }}>
                          <span>Page {match.page_number}</span>
                          <span style={{ fontSize: 11.5, color: "var(--accent)" }}>
                            {match.match_count} hit{match.match_count === 1 ? "" : "s"}
                          </span>
                        </div>
                        <div style={{ fontSize: 12.5, color: "var(--text-secondary)", marginTop: 4 }}>
                          {match.snippet}
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {rightTab === "notes" && (
              <div className="rp-stack" style={{ gap: 16 }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>
                    Saved highlights ({highlightsQuery.data?.total ?? 0})
                  </div>
                  {(highlightsQuery.data?.items.length ?? 0) === 0 ? (
                    <p style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                      No highlights yet. Select text in the Text tab to create one.
                    </p>
                  ) : (
                    <div className="rp-stack" style={{ gap: 8 }}>
                      {highlightsQuery.data!.items.map((hl) => (
                        <div
                          key={hl.id}
                          style={{
                            border: "1px solid var(--border-subtle)",
                            borderLeft: `4px solid ${colorBg(hl.color)}`,
                            borderRadius: "var(--radius-sm)",
                            padding: "8px 10px",
                            background: "var(--bg-surface)",
                          }}
                        >
                          <div style={{ display: "flex", justifyContent: "space-between", gap: 6 }}>
                            <button
                              type="button"
                              onClick={() => goToPage(hl.page_index + 1)}
                              style={{
                                background: "none",
                                border: "none",
                                padding: 0,
                                color: "var(--accent)",
                                fontWeight: 600,
                                fontSize: 12,
                                cursor: "pointer",
                              }}
                            >
                              Page {hl.page_index + 1}
                            </button>
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => deleteHighlight.mutate(hl.id)}
                              aria-label="Delete highlight"
                            >
                              <Trash2 size={13} />
                            </Button>
                          </div>
                          <div style={{ fontSize: 12.5, marginTop: 4 }}>&ldquo;{hl.selected_text}&rdquo;</div>
                          {hl.note && (
                            <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 4 }}>
                              {hl.note}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div style={{ borderTop: "1px solid var(--border-subtle)", paddingTop: 14 }}>
                  <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>
                    Paper notes ({notesQuery.data?.total ?? 0})
                  </div>

                  <form onSubmit={handleCreateNote} className="rp-stack" style={{ gap: 8, marginBottom: 12 }}>
                    <input
                      className="rp-input"
                      placeholder="Note title (optional)"
                      value={noteTitle}
                      onChange={(e) => setNoteTitle(e.target.value)}
                    />
                    <textarea
                      className="rp-textarea"
                      rows={3}
                      placeholder="Write a research note..."
                      value={noteContent}
                      onChange={(e) => setNoteContent(e.target.value)}
                    />
                    <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12.5 }}>
                      <input
                        type="checkbox"
                        checked={anchorNoteToPage}
                        onChange={(e) => setAnchorNoteToPage(e.target.checked)}
                      />
                      Link note to page {pageNumber}
                    </label>
                    <Button
                      type="submit"
                      variant="primary"
                      size="sm"
                      loading={createNote.isPending}
                      disabled={!noteContent.trim()}
                    >
                      Save note
                    </Button>
                  </form>

                  <div className="rp-stack" style={{ gap: 8 }}>
                    {(notesQuery.data?.items ?? []).map((note) => (
                      <div
                        key={note.id}
                        style={{
                          border: "1px solid var(--border-subtle)",
                          borderRadius: "var(--radius-sm)",
                          padding: "8px 10px",
                          background: "var(--bg-subtle)",
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", gap: 6 }}>
                          <div style={{ fontWeight: 600, fontSize: 13 }}>
                            {note.title || "Research note"}
                          </div>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => deleteNote.mutate(note.id)}
                            aria-label="Delete note"
                          >
                            <Trash2 size={13} />
                          </Button>
                        </div>
                        {note.page_index !== null && (
                          <button
                            type="button"
                            onClick={() => goToPage(note.page_index! + 1)}
                            style={{
                              background: "none",
                              border: "none",
                              padding: 0,
                              color: "var(--accent)",
                              fontSize: 11.5,
                              fontWeight: 600,
                              cursor: "pointer",
                              marginTop: 2,
                            }}
                          >
                            Page {note.page_index + 1}
                          </button>
                        )}
                        <div style={{ fontSize: 13, marginTop: 4, whiteSpace: "pre-wrap" }}>
                          {note.content}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {rightTab === "ai" && (
              <PaperAiPanel
                projectId={projectId}
                documentItem={doc}
                onJumpToPage={goToPage}
              />
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
