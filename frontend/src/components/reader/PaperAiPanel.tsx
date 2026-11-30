import { useEffect, useState, type FormEvent } from "react";
import { BookmarkPlus, FileCheck2, Layers, Send, Sparkles } from "lucide-react";
import {
  useAskQuestionMutation,
  useConversationDetailQuery,
  useConversationsQuery,
  useCreateConversationMutation,
  useProvidersStatusQuery,
  useSaveProjectNoteMutation,
  useSummarizePaperMutation,
} from "../../api/intelligence";
import { useAnalyzeDocumentMutation, useDocumentAnalysisQuery } from "../../api/release2";
import type { DocumentItem, PaperSummaryResponse } from "../../api/types";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { EmptyState, LoadingState, NoticeBanner } from "../ui/StateBlock";

export function PaperAiPanel({
  projectId,
  documentItem,
  onJumpToPage,
}: {
  projectId: string;
  documentItem: DocumentItem;
  onJumpToPage: (pageNumber: number) => void;
}) {
  const [question, setQuestion] = useState("");
  const [summary, setSummary] = useState<PaperSummaryResponse | null>(null);
  const [noteNotice, setNoteNotice] = useState<string | null>(null);

  const providersQuery = useProvidersStatusQuery();
  const conversationsQuery = useConversationsQuery(projectId);

  const matchingConv = (conversationsQuery.data?.items ?? []).find(
    (c) =>
      c.scope.mode === "single_paper" &&
      c.scope.document_ids.length === 1 &&
      c.scope.document_ids[0] === documentItem.id
  );
  const [convId, setConvId] = useState<string>("");

  useEffect(() => {
    if (!convId && matchingConv) {
      setConvId(matchingConv.id);
    }
  }, [convId, matchingConv]);

  const convDetailQuery = useConversationDetailQuery(convId || undefined);
  const analysisQuery = useDocumentAnalysisQuery(
    documentItem.id,
    documentItem.extraction_status === "ready"
  );
  const analyzeMutation = useAnalyzeDocumentMutation(documentItem.id);
  const createConv = useCreateConversationMutation(projectId);
  const askMutation = useAskQuestionMutation(projectId);
  const summarizeMutation = useSummarizePaperMutation(documentItem.id);
  const saveNoteMutation = useSaveProjectNoteMutation(projectId);

  if (documentItem.extraction_status !== "ready") {
    return (
      <EmptyState
        icon={<Sparkles size={18} />}
        title="Extraction required for AI Q&A"
        description="Wait for PDF text extraction to finish (or retry a failed job) before asking AI questions about this paper."
      />
    );
  }

  const activeProvider = providersQuery.data?.providers.find(
    (p) => p.provider === providersQuery.data?.active_provider
  );

  const handleSummarize = async () => {
    const result = await summarizeMutation.mutateAsync({});
    setSummary(result);
  };

  const handleSaveSummaryNote = async () => {
    if (!summary) return;
    const findings = summary.key_findings.map((f) => `- ${f}`).join("\n");
    const citations = summary.citations
      .map((c) => `${c.citation_label} Page ${c.page_number}: "${c.quoted_excerpt}"`)
      .join("\n");
    await saveNoteMutation.mutateAsync({
      title: `Summary: ${summary.document_title}`,
      content: `${summary.overview}\n\nKey findings:\n${findings}\n\nMethodology: ${summary.methodology}\n\nLimitations: ${summary.limitations}\n\nCitations:\n${citations}`,
    });
    setNoteNotice("Summary saved to project notes.");
  };

  const handleAsk = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) return;

    let targetConvId = convId;
    if (!targetConvId) {
      const created = await createConv.mutateAsync({
        title: `${documentItem.title || documentItem.original_filename}`,
        mode: "single_paper",
        document_ids: [documentItem.id],
      });
      targetConvId = created.id;
      setConvId(targetConvId);
    }

    await askMutation.mutateAsync({ conversationId: targetConvId, content: trimmed });
    setQuestion("");
  };

  const messages = convDetailQuery.data?.messages ?? [];

  return (
    <div className="rp-stack" style={{ gap: 14 }}>
      {activeProvider && activeProvider.status !== "available" && (
        <NoticeBanner
          tone="info"
          message={`AI provider (${activeProvider.provider}) is ${activeProvider.status}. Reading and search still work offline.`}
        />
      )}

      {noteNotice && (
        <NoticeBanner tone="success" message={noteNotice} onDismiss={() => setNoteNotice(null)} />
      )}

      {/* Paper summary section */}
      <div
        style={{
          border: "1px solid var(--border-subtle)",
          borderRadius: "var(--radius-sm)",
          padding: 10,
          background: "var(--bg-subtle)",
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
          }}
        >
          <span style={{ fontWeight: 600, fontSize: 12.5 }}>Paper summary</span>
          <Button
            variant="secondary"
            size="sm"
            loading={summarizeMutation.isPending}
            onClick={() => void handleSummarize()}
          >
            <FileCheck2 size={13} /> {summary ? "Regenerate" : "Summarize"}
          </Button>
        </div>

        {summarizeMutation.error && (
          <div style={{ marginTop: 8 }}>
            <NoticeBanner tone="error" message={summarizeMutation.error.message} />
          </div>
        )}

        {summary && (
          <div className="rp-stack" style={{ gap: 8, marginTop: 10, fontSize: 12.5 }}>
            <p>{summary.overview}</p>
            {summary.key_findings.length > 0 && (
              <ul style={{ margin: 0, paddingLeft: 16 }}>
                {summary.key_findings.map((f, i) => (
                  <li key={i}>{f}</li>
                ))}
              </ul>
            )}
            <div>
              <strong>Methodology:</strong> {summary.methodology}
            </div>
            <div>
              <strong>Limitations:</strong> {summary.limitations}
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              {summary.citations.map((c) => (
                <button
                  key={c.chunk_id}
                  type="button"
                  onClick={() => onJumpToPage(c.page_number)}
                  className="rp-citation-chip"
                >
                  {c.citation_label} Page {c.page_number}
                </button>
              ))}
              <Button variant="ghost" size="sm" onClick={() => void handleSaveSummaryNote()}>
                <BookmarkPlus size={12} /> Save note
              </Button>
            </div>
          </div>
        )}
      </div>

      {/* Structured Paper Profile (Release 2) */}
      <div
        style={{
          border: "1px solid var(--border-subtle)",
          borderRadius: "var(--radius-sm)",
          padding: 10,
          background: "var(--bg-subtle)",
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 8,
          }}
        >
          <span style={{ fontWeight: 600, fontSize: 12.5 }}>Structured profile</span>
          <Button
            variant="secondary"
            size="sm"
            loading={analyzeMutation.isPending}
            onClick={() => void analyzeMutation.mutateAsync({ refresh: Boolean(analysisQuery.data) })}
          >
            <Layers size={13} /> {analysisQuery.data ? "Re-analyze" : "Extract profile"}
          </Button>
        </div>

        {analyzeMutation.error && (
          <div style={{ marginTop: 8 }}>
            <NoticeBanner tone="error" message={analyzeMutation.error.message} />
          </div>
        )}

        {analysisQuery.data && (
          <div className="rp-stack" style={{ gap: 6, marginTop: 10, fontSize: 12 }}>
            {analysisQuery.data.fields.map((field) => (
              <div
                key={field.field}
                style={{
                  padding: "6px 8px",
                  borderRadius: "var(--radius-sm)",
                  background: "var(--bg-surface)",
                  border: "1px solid var(--border-subtle)",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", gap: 6 }}>
                  <strong>{field.label}</strong>
                  <div style={{ display: "flex", gap: 4 }}>
                    {field.citations.map((cit) => (
                      <button
                        key={cit.chunk_id}
                        type="button"
                        className="rp-citation-chip"
                        style={{ padding: "1px 6px", fontSize: 11 }}
                        onClick={() => onJumpToPage(cit.page_number)}
                      >
                        p. {cit.page_number}
                      </button>
                    ))}
                  </div>
                </div>
                <div
                  style={{
                    marginTop: 2,
                    color: field.status === "identified" ? "var(--text-primary)" : "var(--text-muted)",
                    fontStyle: field.status === "identified" ? "normal" : "italic",
                  }}
                >
                  {field.status === "identified" && field.value ? field.value : "Not identified"}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Single-paper Q&A */}
      <div style={{ fontWeight: 600, fontSize: 12.5 }}>Ask about this paper</div>

      {convId && convDetailQuery.isLoading ? (
        <LoadingState label="Loading paper conversation..." />
      ) : messages.length === 0 ? (
        <p style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
          Ask a question scoped strictly to this paper. Clicking any citation jumps the PDF viewer
          to that page.
        </p>
      ) : (
        <div className="rp-stack" style={{ gap: 10 }}>
          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`rp-chat-msg ${msg.role === "user" ? "user" : "assistant"}`}
              style={{ padding: 10, fontSize: 12.5 }}
            >
              <div style={{ fontWeight: 600, marginBottom: 4, fontSize: 11.5 }}>
                {msg.role === "user" ? "You" : "ResearchPilot"}
                {msg.structured?.status === "insufficient_evidence" && (
                  <span style={{ marginLeft: 6 }}>
                    <Badge tone="warning">Insufficient evidence</Badge>
                  </span>
                )}
              </div>
              <div style={{ whiteSpace: "pre-wrap" }}>{msg.content}</div>
              {msg.citations.length > 0 && (
                <div style={{ display: "flex", gap: 5, flexWrap: "wrap", marginTop: 8 }}>
                  {msg.citations.map((cit) => (
                    <button
                      key={cit.id}
                      type="button"
                      className="rp-citation-chip"
                      title={cit.quoted_excerpt}
                      onClick={() => onJumpToPage(cit.page_number)}
                    >
                      {cit.citation_label ?? "[*]"} Page {cit.page_number}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {(askMutation.error || createConv.error) && (
        <NoticeBanner
          tone="error"
          message={askMutation.error?.message || createConv.error?.message || "Request failed"}
        />
      )}

      <form onSubmit={handleAsk} style={{ display: "flex", gap: 6 }}>
        <input
          className="rp-input"
          style={{ padding: "6px 9px", fontSize: 12.5 }}
          placeholder="Ask about methods, findings..."
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          disabled={askMutation.isPending}
        />
        <Button
          type="submit"
          variant="primary"
          size="sm"
          loading={askMutation.isPending || createConv.isPending}
          disabled={!question.trim()}
        >
          <Send size={13} />
        </Button>
      </form>
    </div>
  );
}
