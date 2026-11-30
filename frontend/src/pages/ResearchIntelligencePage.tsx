import { useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertCircle,
  BookmarkPlus,
  BookOpen,
  ExternalLink,
  MessageSquarePlus,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useProjectDocumentsQuery } from "../api/documents";
import {
  useAskQuestionMutation,
  useConversationDetailQuery,
  useConversationsQuery,
  useCreateConversationMutation,
  useDeleteConversationMutation,
  useProvidersStatusQuery,
  useSaveProjectNoteMutation,
} from "../api/intelligence";
import { useProjectQuery } from "../api/projects";
import type { MessageItem, ScopeMode } from "../api/types";
import { AgentRunsWorkspace } from "../components/intelligence/AgentRunsWorkspace";
import { ComparisonWorkspace } from "../components/intelligence/ComparisonWorkspace";
import { InsightsWorkspace } from "../components/intelligence/InsightsWorkspace";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../components/ui/StateBlock";

export function ResearchIntelligencePage() {
  const { projectId = "" } = useParams<{ projectId: string }>();
  const [searchParams] = useSearchParams();
  const initialTab = searchParams.get("tab");
  const validInitialTab =
    initialTab === "compare" || initialTab === "gaps" || initialTab === "agents"
      ? initialTab
      : "qa";

  const [workspaceMode, setWorkspaceMode] = useState<"qa" | "compare" | "gaps" | "agents">(validInitialTab);
  const [activeConvId, setActiveConvId] = useState<string>("");
  const [selectedMessageId, setSelectedMessageId] = useState<string | null>(null);
  const [scopeMode, setScopeMode] = useState<ScopeMode>("all_papers");
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [question, setQuestion] = useState("");
  const [chosenProvider, setChosenProvider] = useState<string>("");
  const [notice, setNotice] = useState<string | null>(null);

  const projectQuery = useProjectQuery(projectId);
  const documentsQuery = useProjectDocumentsQuery(projectId, { extractionStatus: "ready" });
  const providersQuery = useProvidersStatusQuery();
  const conversationsQuery = useConversationsQuery(projectId);
  const activeConversationQuery = useConversationDetailQuery(activeConvId || undefined);

  const createConv = useCreateConversationMutation(projectId);
  const deleteConv = useDeleteConversationMutation(projectId);
  const askMutation = useAskQuestionMutation(projectId);
  const saveNoteMutation = useSaveProjectNoteMutation(projectId);

  const readyDocs = documentsQuery.data?.items ?? [];
  const conversations = conversationsQuery.data?.items ?? [];
  const messages = activeConversationQuery.data?.messages ?? [];

  useEffect(() => {
    if (!activeConvId && conversations.length > 0) {
      setActiveConvId(conversations[0].id);
    }
  }, [activeConvId, conversations]);

  useEffect(() => {
    const active = providersQuery.data?.active_provider;
    if (active && !chosenProvider) {
      setChosenProvider(active);
    }
  }, [providersQuery.data?.active_provider, chosenProvider]);

  const inspectedMessage: MessageItem | undefined = useMemo(() => {
    const assistantMessages = messages.filter((m) => m.role === "assistant");
    if (selectedMessageId) {
      const found = assistantMessages.find((m) => m.id === selectedMessageId);
      if (found) return found;
    }
    return assistantMessages[assistantMessages.length - 1];
  }, [messages, selectedMessageId]);

  const activeProviderHealth = providersQuery.data?.providers.find(
    (p) => p.provider === (chosenProvider || providersQuery.data?.active_provider)
  );

  const handleNewConversation = async () => {
    const created = await createConv.mutateAsync({
      mode: scopeMode,
      document_ids: scopeMode === "selected_papers" ? selectedDocIds : [],
    });
    setActiveConvId(created.id);
    setSelectedMessageId(null);
  };

  const handleSend = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) return;

    let convId = activeConvId;
    if (!convId) {
      const created = await createConv.mutateAsync({
        title: trimmed.slice(0, 80),
        mode: scopeMode,
        document_ids: scopeMode === "selected_papers" ? selectedDocIds : [],
      });
      convId = created.id;
      setActiveConvId(convId);
    }

    const res = await askMutation.mutateAsync({
      conversationId: convId,
      content: trimmed,
      provider: chosenProvider || undefined,
    });
    setSelectedMessageId(res.assistant_message.id);
    setQuestion("");
  };

  const handleSaveAsNote = async (msg: MessageItem) => {
    const citationLines = msg.citations
      .map((c) => `${c.citation_label ?? "[*]"} ${c.document_title} (p. ${c.page_number}): "${c.quoted_excerpt}"`)
      .join("\n");
    const content = citationLines
      ? `${msg.content}\n\nVerified evidence:\n${citationLines}`
      : msg.content;
    await saveNoteMutation.mutateAsync({
      title: `Intelligence note (${new Date(msg.created_at).toLocaleDateString()})`,
      content,
    });
    setNotice("Saved answer and verified citations as a project note.");
  };

  const toggleDocSelection = (docId: string) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  return (
    <div className="rp-stack" style={{ gap: 16 }}>
      <div className="rp-page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="rp-page-title">Research Intelligence</h1>
          <p className="rp-page-subtitle">
            {projectQuery.data ? `Project: ${projectQuery.data.name} · ` : ""}
            Ask evidence-grounded questions across one or multiple papers with validated page
            citations.
          </p>
        </div>

        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          {providersQuery.data && (
            <select
              aria-label="Select AI provider"
              className="rp-select"
              style={{ width: 165, height: 34, padding: "0 10px" }}
              value={chosenProvider}
              onChange={(e) => setChosenProvider(e.target.value)}
            >
              {providersQuery.data.providers.map((p) => (
                <option key={p.provider} value={p.provider}>
                  {p.provider} ({p.status})
                </option>
              ))}
            </select>
          )}
          <Button
            variant="primary"
            size="sm"
            loading={createConv.isPending}
            disabled={scopeMode === "selected_papers" && selectedDocIds.length === 0}
            onClick={() => {
              setWorkspaceMode("qa");
              void handleNewConversation();
            }}
          >
            <MessageSquarePlus size={14} /> New conversation
          </Button>
        </div>
      </div>

      <div className="rp-tabs" role="tablist" aria-label="Research intelligence modes">
        <button
          type="button"
          role="tab"
          aria-selected={workspaceMode === "qa"}
          className={`rp-tab ${workspaceMode === "qa" ? "active" : ""}`}
          onClick={() => setWorkspaceMode("qa")}
        >
          Q&amp;A &amp; Synthesis
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={workspaceMode === "compare"}
          className={`rp-tab ${workspaceMode === "compare" ? "active" : ""}`}
          onClick={() => setWorkspaceMode("compare")}
        >
          Paper Comparison
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={workspaceMode === "gaps"}
          className={`rp-tab ${workspaceMode === "gaps" ? "active" : ""}`}
          onClick={() => setWorkspaceMode("gaps")}
        >
          Contradictions &amp; Gaps
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={workspaceMode === "agents"}
          className={`rp-tab ${workspaceMode === "agents" ? "active" : ""}`}
          onClick={() => setWorkspaceMode("agents")}
        >
          Agent Activity
        </button>
      </div>

      {notice && <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />}

      {activeProviderHealth && activeProviderHealth.status !== "available" && (
        <div className="rp-banner" style={{ background: "var(--warning-bg)", borderColor: "var(--warning-border)", color: "var(--warning-text)" }}>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <AlertCircle size={16} />
            <span>
              <strong>AI provider ({activeProviderHealth.provider}):</strong>{" "}
              {activeProviderHealth.detail} Core PDF reading, search, and existing conversations
              remain available.
            </span>
          </div>
        </div>
      )}

      {workspaceMode === "compare" ? (
        <ComparisonWorkspace
          projectId={projectId}
          readyDocs={readyDocs}
          chosenProvider={chosenProvider}
        />
      ) : workspaceMode === "gaps" ? (
        <InsightsWorkspace
          projectId={projectId}
          readyDocs={readyDocs}
          chosenProvider={chosenProvider}
        />
      ) : workspaceMode === "agents" ? (
        <AgentRunsWorkspace
          projectId={projectId}
          readyDocs={readyDocs}
          chosenProvider={chosenProvider}
        />
      ) : (
      <div className="rp-intel-grid">
        {/* Left: Conversation History & Paper Scope */}
        <aside className="rp-intel-pane rp-intel-left">
          <div className="rp-panel-header" style={{ padding: "12px 14px" }}>
            <span className="rp-panel-title">Conversations</span>
            <span className="rp-mono" style={{ color: "var(--text-muted)" }}>
              {conversations.length}
            </span>
          </div>

          <div className="rp-pane-scroll" style={{ padding: 10 }}>
            {conversationsQuery.isLoading ? (
              <LoadingState label="Loading history..." />
            ) : conversations.length === 0 ? (
              <p style={{ fontSize: 12.5, color: "var(--text-muted)", padding: 8 }}>
                No conversations yet. Ask a question below or click New conversation.
              </p>
            ) : (
              <div className="rp-stack" style={{ gap: 4 }}>
                {conversations.map((conv) => (
                  <div
                    key={conv.id}
                    className={`rp-conv-item ${conv.id === activeConvId ? "active" : ""}`}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        setActiveConvId(conv.id);
                        setSelectedMessageId(null);
                      }}
                      style={{
                        flex: 1,
                        textAlign: "left",
                        background: "none",
                        border: "none",
                        padding: 0,
                        cursor: "pointer",
                        minWidth: 0,
                      }}
                    >
                      <div
                        style={{
                          fontWeight: 600,
                          fontSize: 13,
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {conv.title}
                      </div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 2 }}>
                        {conv.scope.mode === "all_papers"
                          ? "All papers"
                          : `${conv.scope.document_ids.length} paper(s)`}{" "}
                        · {conv.message_count} msg
                      </div>
                    </button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        if (activeConvId === conv.id) setActiveConvId("");
                        deleteConv.mutate(conv.id);
                      }}
                      aria-label={`Delete conversation ${conv.title}`}
                    >
                      <Trash2 size={13} />
                    </Button>
                  </div>
                ))}
              </div>
            )}

            <div style={{ borderTop: "1px solid var(--border-subtle)", marginTop: 14, paddingTop: 12 }}>
              <div className="rp-label" style={{ fontSize: 12, marginBottom: 6 }}>
                New conversation scope
              </div>
              <div style={{ display: "flex", gap: 6, marginBottom: 8 }}>
                <button
                  type="button"
                  className={`rp-tab ${scopeMode === "all_papers" ? "active" : ""}`}
                  onClick={() => setScopeMode("all_papers")}
                >
                  All ({readyDocs.length})
                </button>
                <button
                  type="button"
                  className={`rp-tab ${scopeMode === "selected_papers" ? "active" : ""}`}
                  onClick={() => setScopeMode("selected_papers")}
                >
                  Select papers
                </button>
              </div>

              {scopeMode === "selected_papers" && (
                <div className="rp-stack" style={{ gap: 6, maxHeight: 180, overflowY: "auto" }}>
                  {readyDocs.length === 0 ? (
                    <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                      No ready papers available.
                    </span>
                  ) : (
                    readyDocs.map((doc) => (
                      <label
                        key={doc.id}
                        style={{ display: "flex", alignItems: "flex-start", gap: 6, fontSize: 12 }}
                      >
                        <input
                          type="checkbox"
                          checked={selectedDocIds.includes(doc.id)}
                          onChange={() => toggleDocSelection(doc.id)}
                        />
                        <span>{doc.title || doc.original_filename}</span>
                      </label>
                    ))
                  )}
                </div>
              )}
            </div>
          </div>
        </aside>

        {/* Center: Messages & Composer */}
        <section className="rp-intel-pane rp-intel-center">
          <div className="rp-panel-header" style={{ padding: "12px 16px" }}>
            <div style={{ minWidth: 0 }}>
              <div className="rp-panel-title" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {activeConversationQuery.data?.title || "Start a literature conversation"}
              </div>
              {activeConversationQuery.data && (
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                  Scope:{" "}
                  {activeConversationQuery.data.scope.mode === "all_papers"
                    ? `All ready project papers (${readyDocs.length})`
                    : `${activeConversationQuery.data.scope.document_ids.length} selected paper(s)`}
                </div>
              )}
            </div>
          </div>

          <div className="rp-pane-scroll" style={{ padding: 16 }}>
            {activeConvId && activeConversationQuery.isLoading ? (
              <LoadingState label="Loading conversation..." />
            ) : activeConversationQuery.isError ? (
              <ErrorState message={activeConversationQuery.error.message} />
            ) : messages.length === 0 ? (
              <EmptyState
                icon={<Sparkles size={18} />}
                title="Ask a research question across your library"
                description={
                  readyDocs.length === 0
                    ? "Upload and extract at least one PDF in Literature Library before asking AI questions."
                    : "Questions retrieve relevant passages first, then synthesize an answer linked only to verified paper pages."
                }
                action={
                  readyDocs.length === 0 ? (
                    <Link to={`/projects/${projectId}/literature`}>
                      <Button variant="primary" size="sm">
                        <BookOpen size={14} /> Go to Literature Library
                      </Button>
                    </Link>
                  ) : undefined
                }
              />
            ) : (
              <div className="rp-stack" style={{ gap: 14 }}>
                {messages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`rp-chat-msg ${msg.role === "user" ? "user" : "assistant"}`}
                    onClick={() => msg.role === "assistant" && setSelectedMessageId(msg.id)}
                  >
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        marginBottom: 6,
                        fontSize: 11.5,
                        color: "var(--text-muted)",
                      }}
                    >
                      <span style={{ fontWeight: 600, color: "var(--text-primary)" }}>
                        {msg.role === "user" ? "Researcher" : "ResearchPilot"}
                      </span>
                      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                        {msg.structured?.status === "insufficient_evidence" && (
                          <Badge tone="warning">Insufficient evidence</Badge>
                        )}
                        {msg.provider && msg.model && (
                          <span className="rp-mono">
                            {msg.provider}/{msg.model}
                          </span>
                        )}
                      </div>
                    </div>

                    <div style={{ whiteSpace: "pre-wrap", lineHeight: 1.55 }}>{msg.content}</div>

                    {msg.structured && msg.structured.direct_evidence.length > 0 && (
                      <div style={{ marginTop: 10 }}>
                        <div style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)" }}>
                          Direct retrieved evidence
                        </div>
                        <ul style={{ margin: "4px 0 0", paddingLeft: 18, fontSize: 13 }}>
                          {msg.structured.direct_evidence.map((point, idx) => (
                            <li key={idx}>{point}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {msg.structured?.interpretation && (
                      <div style={{ marginTop: 8, fontSize: 13, color: "var(--text-secondary)" }}>
                        <strong>Interpretation:</strong> {msg.structured.interpretation}
                      </div>
                    )}

                    {msg.structured?.limitations && (
                      <div style={{ marginTop: 6, fontSize: 12.5, color: "var(--warning-text)" }}>
                        <strong>Limitations / uncertainty:</strong> {msg.structured.limitations}
                      </div>
                    )}

                    {msg.role === "assistant" && (
                      <div
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: 8,
                          marginTop: 10,
                          flexWrap: "wrap",
                        }}
                      >
                        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                          {msg.citations.map((cit) => (
                            <Link
                              key={cit.id}
                              to={`/projects/${projectId}/literature/${cit.document_id}?page=${cit.page_number}`}
                              onClick={(e) => e.stopPropagation()}
                              className="rp-citation-chip"
                              title={cit.quoted_excerpt}
                            >
                              {cit.citation_label ?? "[*]"} {cit.document_title} · p. {cit.page_number}
                            </Link>
                          ))}
                        </div>

                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={(e) => {
                            e.stopPropagation();
                            void handleSaveAsNote(msg);
                          }}
                        >
                          <BookmarkPlus size={13} /> Save as note
                        </Button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div style={{ padding: 12, borderTop: "1px solid var(--border-subtle)" }}>
            {(askMutation.error || createConv.error) && (
              <div style={{ marginBottom: 8 }}>
                <NoticeBanner
                  tone="error"
                  message={
                    askMutation.error?.message ||
                    createConv.error?.message ||
                    "Request failed"
                  }
                />
              </div>
            )}
            <form onSubmit={handleSend} style={{ display: "flex", gap: 8 }}>
              <input
                className="rp-input"
                placeholder={
                  readyDocs.length === 0
                    ? "Upload & extract a PDF first..."
                    : "Ask a research question across your selected papers..."
                }
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                disabled={readyDocs.length === 0 || askMutation.isPending}
              />
              <Button
                type="submit"
                variant="primary"
                loading={askMutation.isPending || createConv.isPending}
                disabled={
                  readyDocs.length === 0 ||
                  !question.trim() ||
                  (scopeMode === "selected_papers" && selectedDocIds.length === 0 && !activeConvId)
                }
              >
                <Send size={14} /> Ask
              </Button>
            </form>
          </div>
        </section>

        {/* Right: Validated Evidence & Citations Panel */}
        <aside className="rp-intel-pane rp-intel-right">
          <div className="rp-panel-header" style={{ padding: "12px 14px" }}>
            <span className="rp-panel-title">Evidence & Citations</span>
            {inspectedMessage && (
              <span className="rp-mono" style={{ color: "var(--text-muted)" }}>
                {inspectedMessage.citations.length} source(s)
              </span>
            )}
          </div>

          <div className="rp-pane-scroll" style={{ padding: 14 }}>
            {!inspectedMessage ? (
              <p style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                Verified passages supporting the selected assistant answer will appear here for
                direct inspection.
              </p>
            ) : inspectedMessage.citations.length === 0 ? (
              <EmptyState
                icon={<BookOpen size={18} />}
                title="No supporting citations"
                description="Either no passages matched the query or no specific passage IDs were validated."
              />
            ) : (
              <div className="rp-stack" style={{ gap: 10 }}>
                {inspectedMessage.citations.map((cit) => (
                  <div
                    key={cit.id}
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
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: 8,
                        marginBottom: 4,
                      }}
                    >
                      <span style={{ fontWeight: 600, fontSize: 12.5 }}>
                        {cit.citation_label ?? "[*]"} {cit.document_title}
                      </span>
                      <Badge tone="neutral">Page {cit.page_number}</Badge>
                    </div>
                    <p style={{ fontSize: 12.5, color: "var(--text-secondary)", lineHeight: 1.5 }}>
                      &ldquo;{cit.quoted_excerpt}&rdquo;
                    </p>
                    <div style={{ marginTop: 8 }}>
                      <Link
                        to={`/projects/${projectId}/literature/${cit.document_id}?page=${cit.page_number}`}
                      >
                        <Button variant="secondary" size="sm">
                          <ExternalLink size={12} /> Open page {cit.page_number}
                        </Button>
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>
      </div>
      )}
    </div>
  );
}
