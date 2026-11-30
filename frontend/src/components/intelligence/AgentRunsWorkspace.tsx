import { useEffect, useState, type FormEvent } from "react";
import { Activity, Bot, Check, CheckCircle2, Play, ShieldCheck, Terminal, XCircle } from "lucide-react";
import { Link } from "react-router-dom";
import {
  useAgentRunDetailQuery,
  useAgentRunLogsQuery,
  useAgentRunsQuery,
  useApproveAgentRunMutation,
  useCancelAgentRunMutation,
  useLaunchAgentRunMutation,
} from "../../api/agents";
import type { DocumentItem, EvidenceReference, WorkflowType } from "../../api/types";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Panel } from "../ui/Panel";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../ui/StateBlock";

function runStatusTone(status: string): "ok" | "warning" | "error" | "active" | "neutral" {
  switch (status) {
    case "completed":
    case "passed":
      return "ok";
    case "running":
    case "queued":
      return "active";
    case "failed":
      return "error";
    case "waiting_for_approval":
    case "needs_review":
    case "cancelled":
      return "warning";
    default:
      return "neutral";
  }
}

export function AgentRunsWorkspace({
  projectId,
  readyDocs,
  chosenProvider,
}: {
  projectId: string;
  readyDocs: DocumentItem[];
  chosenProvider: string;
}) {
  const [workflowType, setWorkflowType] = useState<WorkflowType>("multi_paper_synthesis");
  const [requestText, setRequestText] = useState("");
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [executeAsync, setExecuteAsync] = useState(true);
  const [requireApproval, setRequireApproval] = useState(false);
  const [activeRunId, setActiveRunId] = useState<string>("");
  const [notice, setNotice] = useState<string | null>(null);
  const [showLogs, setShowLogs] = useState(false);

  const runsQuery = useAgentRunsQuery(projectId);
  const detailQuery = useAgentRunDetailQuery(activeRunId || undefined);
  const logsQuery = useAgentRunLogsQuery(activeRunId || undefined, showLogs);
  const launchMutation = useLaunchAgentRunMutation(projectId);
  const approveMutation = useApproveAgentRunMutation(projectId);
  const cancelMutation = useCancelAgentRunMutation(projectId);

  const runs = runsQuery.data?.items ?? [];
  const detail = detailQuery.data;

  useEffect(() => {
    if (!activeRunId && runs.length > 0) {
      setActiveRunId(runs[0].id);
    }
  }, [activeRunId, runs]);

  const toggleDoc = (docId: string) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((d) => d !== docId) : [...prev, docId]
    );
  };

  const handleLaunch = async (e: FormEvent) => {
    e.preventDefault();
    if (!requestText.trim() || launchMutation.isPending) return;
    const created = await launchMutation.mutateAsync({
      workflow_type: workflowType,
      request_text: requestText.trim(),
      document_ids: selectedDocIds,
      provider: chosenProvider || undefined,
      execute_async: executeAsync,
      require_approval: requireApproval,
    });
    setActiveRunId(created.id);
    setRequestText("");
    setNotice(
      created.status === "queued"
        ? `Queued "${created.workflow_type}" for background execution.`
        : `Agent workflow "${created.workflow_type}" updated: ${created.status}.`
    );
  };

  if (runsQuery.isLoading) {
    return <LoadingState label="Loading multi-agent runs..." />;
  }
  if (runsQuery.isError) {
    return <ErrorState message={runsQuery.error.message} />;
  }

  return (
    <div className="rp-stack" style={{ gap: 16 }}>
      {notice && <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
      {launchMutation.error && <NoticeBanner tone="error" message={launchMutation.error.message} />}
      {approveMutation.error && <NoticeBanner tone="error" message={approveMutation.error.message} />}
      {cancelMutation.error && <NoticeBanner tone="error" message={cancelMutation.error.message} />}

      <Panel title="Run orchestrated multi-agent workflow">
        <form onSubmit={(e) => void handleLaunch(e)} className="rp-stack" style={{ gap: 10 }}>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            <select
              className="rp-select"
              style={{ maxWidth: 260 }}
              value={workflowType}
              onChange={(e) => setWorkflowType(e.target.value as WorkflowType)}
            >
              <option value="single_paper_qa">Workflow A · Single-Paper Q&A</option>
              <option value="multi_paper_synthesis">Workflow B · Multi-Paper Synthesis</option>
              <option value="paper_comparison">Workflow C · Paper Comparison</option>
              <option value="research_gap_discovery">Workflow D · Research-Gap Discovery</option>
              <option value="literature_review_draft">Workflow E · Literature Review Draft</option>
              <option value="studio_advisory">Workflow F · Studio Advisory (Datasets & Stats)</option>
            </select>
            <input
              className="rp-input"
              style={{ flex: 1, minWidth: 240 }}
              placeholder="Research request or question for the Orchestrator..."
              value={requestText}
              onChange={(e) => setRequestText(e.target.value)}
              required
            />
            <Button
              type="submit"
              variant="primary"
              size="sm"
              loading={launchMutation.isPending}
              disabled={!requestText.trim() || (workflowType !== "studio_advisory" && readyDocs.length === 0)}
            >
              <Play size={14} /> Run workflow
            </Button>
          </div>

          <div style={{ display: "flex", gap: 16, flexWrap: "wrap", alignItems: "center", fontSize: 12.5 }}>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={executeAsync}
                onChange={(e) => setExecuteAsync(e.target.checked)}
              />
              <span>Run in background worker (live polling)</span>
            </label>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={requireApproval}
                onChange={(e) => setRequireApproval(e.target.checked)}
              />
              <span>Require researcher approval before finalizing</span>
            </label>
          </div>

          {readyDocs.length > 0 && (
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {readyDocs.map((doc) => (
                <label
                  key={doc.id}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    padding: "4px 8px",
                    borderRadius: "var(--radius-sm)",
                    border: "1px solid var(--border-subtle)",
                    background: selectedDocIds.includes(doc.id) ? "var(--accent-tint)" : "var(--bg-subtle)",
                    fontSize: 12,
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
          )}
        </form>
      </Panel>

      <div className="rp-agent-split">
        <Panel title={`Orchestrator runs (${runs.length})`}>
          {runs.length === 0 ? (
            <EmptyState
              icon={<Bot size={18} />}
              title="No agent runs recorded"
              description="Ask a question, compare papers, discover gaps, or launch a workflow above to inspect multi-agent orchestration."
            />
          ) : (
            <div className="rp-stack" style={{ gap: 8 }}>
              {runs.map((run) => (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => setActiveRunId(run.id)}
                  style={{
                    textAlign: "left",
                    padding: "9px 11px",
                    borderRadius: "var(--radius-sm)",
                    border: activeRunId === run.id ? "1px solid var(--accent)" : "1px solid var(--border-subtle)",
                    background: activeRunId === run.id ? "var(--accent-tint)" : "var(--bg-subtle)",
                    cursor: "pointer",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 6, alignItems: "center" }}>
                    <strong style={{ fontSize: 12.5 }}>{run.workflow_type}</strong>
                    <Badge tone={runStatusTone(run.status)}>{run.status}</Badge>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-secondary)", marginTop: 4 }}>
                    {run.request_text.slice(0, 72)}
                  </div>
                  <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 4, display: "flex", gap: 6 }}>
                    <span>Tasks: {run.completed_tasks}/{run.task_count}</span>
                    <span>·</span>
                    <Badge tone={runStatusTone(run.validation_status)}>Reviewer: {run.validation_status}</Badge>
                  </div>
                </button>
              ))}
            </div>
          )}
        </Panel>

        <div className="rp-stack" style={{ gap: 16 }}>
          {!detail ? (
            <Panel>
              <EmptyState
                icon={<Activity size={18} />}
                title="Select an agent run"
                description="Inspect execution plan steps, per-agent subtasks, evidence counts, and Reviewer validation."
              />
            </Panel>
          ) : (
            <>
              <Panel
                title={`Run: ${detail.workflow_type}`}
                actions={
                  <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <Badge tone={runStatusTone(detail.status)}>{detail.status}</Badge>
                    <Badge tone={runStatusTone(detail.validation_status)}>
                      Reviewer: {detail.validation_status}
                    </Badge>
                    {detail.status === "waiting_for_approval" && (
                      <Button
                        variant="primary"
                        size="sm"
                        loading={approveMutation.isPending}
                        onClick={() => void approveMutation.mutateAsync(detail.id)}
                      >
                        <Check size={13} /> Approve & finalize
                      </Button>
                    )}
                    {(detail.status === "queued" ||
                      detail.status === "running" ||
                      detail.status === "waiting_for_approval") && (
                      <Button
                        variant="danger"
                        size="sm"
                        loading={cancelMutation.isPending}
                        onClick={() => void cancelMutation.mutateAsync(detail.id)}
                      >
                        <XCircle size={13} /> {detail.status === "waiting_for_approval" ? "Reject" : "Cancel"}
                      </Button>
                    )}
                  </div>
                }
              >
                <div className="rp-stack" style={{ gap: 10 }}>
                  <div style={{ fontSize: 13 }}>
                    <strong>Request:</strong> {detail.request_text}
                  </div>
                  <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: 12, color: "var(--text-muted)" }}>
                    <span>
                      <strong>Stage:</strong> {detail.current_stage ?? detail.status}
                    </span>
                    {detail.started_at && (
                      <span>
                        <strong>Started:</strong> {new Date(detail.started_at).toLocaleTimeString()}
                      </span>
                    )}
                    {detail.finished_at && (
                      <span>
                        <strong>Finished:</strong> {new Date(detail.finished_at).toLocaleTimeString()}
                      </span>
                    )}
                    {typeof detail.elapsed_ms === "number" && (
                      <span>
                        <strong>Elapsed:</strong> {(detail.elapsed_ms / 1000).toFixed(1)}s
                      </span>
                    )}
                  </div>
                  {(detail.status === "queued" || detail.status === "running") && (
                    <NoticeBanner
                      tone="info"
                      message={`Workflow is ${detail.status} (stage: ${detail.current_stage ?? "preparing"}). Polling live every 2s...`}
                    />
                  )}
                  {detail.status === "waiting_for_approval" && (
                    <NoticeBanner
                      tone="info"
                      message="Workflow paused for researcher review. Inspect Reviewer validation and subtasks below, then click 'Approve & finalize' to save outputs or 'Reject' to discard."
                    />
                  )}
                  {detail.error_message && (
                    <NoticeBanner tone="error" message={`Execution failed: ${detail.error_message}`} />
                  )}
                  <div>
                    <div className="rp-label">Orchestrator execution plan</div>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      {detail.plan.map((s) => (
                        <Badge key={s.step} tone="neutral">
                          {s.step}. {s.agent}: {s.title}
                        </Badge>
                      ))}
                    </div>
                  </div>
                </div>
              </Panel>

              {detail.result && (
                <Panel title="Final response & verified citations">
                  <div className="rp-stack" style={{ gap: 10 }}>
                    {typeof detail.result.answer === "string" && detail.result.answer && (
                      <div style={{ fontSize: 13.5, lineHeight: 1.6, whiteSpace: "pre-wrap" }}>
                        {detail.result.answer}
                      </div>
                    )}
                    {typeof detail.result.scientific_summary === "string" && detail.result.scientific_summary && (
                      <div style={{ fontSize: 13.5, lineHeight: 1.6 }}>
                        {detail.result.scientific_summary}
                      </div>
                    )}
                    {Array.isArray(detail.result.direct_evidence) && detail.result.direct_evidence.length > 0 && (
                      <div>
                        <div className="rp-label">Direct evidence</div>
                        <ul style={{ margin: "4px 0 0 18px", fontSize: 12.5 }}>
                          {(detail.result.direct_evidence as unknown[]).map((item, idx) => (
                            <li key={idx}>{String(item)}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {typeof detail.result.interpretation === "string" && detail.result.interpretation && (
                      <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                        <strong>Interpretation:</strong> {detail.result.interpretation}
                      </div>
                    )}
                    {typeof detail.result.limitations === "string" && detail.result.limitations && (
                      <div style={{ fontSize: 12.5, color: "var(--warning-text)" }}>
                        <strong>Limitations / uncertainty:</strong> {detail.result.limitations}
                      </div>
                    )}
                    {Array.isArray(detail.result.differences) && detail.result.differences.length > 0 && (
                      <div>
                        <div className="rp-label">Key differences</div>
                        <ul style={{ margin: "4px 0 0 18px", fontSize: 12.5 }}>
                          {(detail.result.differences as unknown[]).map((d, idx) => (
                            <li key={idx}>{String(d)}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {Array.isArray(detail.result.evidence) && detail.result.evidence.length > 0 && (
                      <div>
                        <div className="rp-label">Verified source passages</div>
                        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                          {(detail.result.evidence as EvidenceReference[]).map((ev, idx) => (
                            <Link
                              key={`${ev.chunk_id}-${idx}`}
                              to={`/projects/${projectId}/literature/${ev.document_id}?page=${ev.page_number}`}
                              className="rp-citation-chip"
                              title={ev.quoted_excerpt}
                            >
                              {ev.document_title} · p. {ev.page_number}
                            </Link>
                          ))}
                        </div>
                      </div>
                    )}
                    {!detail.result.answer &&
                      !detail.result.scientific_summary &&
                      detail.status === "completed" && (
                        <pre
                          className="rp-mono"
                          style={{ fontSize: 11.5, overflowX: "auto", margin: 0, whiteSpace: "pre-wrap" }}
                        >
                          {JSON.stringify(detail.result, null, 2)}
                        </pre>
                      )}
                  </div>
                </Panel>
              )}

              <Panel title={`Agent subtasks (${detail.tasks.length})`}>
                <div className="rp-stack" style={{ gap: 8 }}>
                  {detail.tasks.map((task) => (
                    <div
                      key={task.id}
                      style={{
                        padding: 10,
                        borderRadius: "var(--radius-sm)",
                        border: "1px solid var(--border-subtle)",
                        background: "var(--bg-subtle)",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                          <Badge tone="active">{task.agent_name}</Badge>
                          <strong style={{ fontSize: 13 }}>{task.title}</strong>
                        </div>
                        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                          <span style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                            {task.evidence.length} evidence · attempt {task.attempts}/{task.max_attempts}
                          </span>
                          <Badge tone={runStatusTone(task.status)}>{task.status}</Badge>
                        </div>
                      </div>
                      {task.error_message && (
                        <div style={{ marginTop: 6, fontSize: 12, color: "#9c2626" }}>{task.error_message}</div>
                      )}
                      {task.agent_name !== "reviewer" &&
                        task.output_data &&
                        typeof task.output_data.summary === "string" &&
                        task.output_data.summary && (
                          <div style={{ marginTop: 6, fontSize: 12.5, color: "var(--text-secondary)" }}>
                            {task.output_data.summary}
                          </div>
                        )}
                      {task.agent_name === "reviewer" && task.output_data && (
                        <div style={{ marginTop: 8, fontSize: 12.5 }}>
                          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                            <ShieldCheck size={14} />
                            <span>{String(task.output_data.summary || "")}</span>
                          </div>
                          {Array.isArray(task.output_data.issues) && task.output_data.issues.length > 0 && (
                            <ul style={{ margin: "6px 0 0 18px", fontSize: 12 }}>
                              {(task.output_data.issues as { severity?: string; category?: string; message?: string }[]).map((iss, idx) => (
                                <li key={idx}>
                                  <strong>[{iss.severity}/{iss.category}]</strong> {iss.message}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </Panel>

              <Panel
                title={`Operational events (${detail.events.length})`}
                actions={
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setShowLogs((prev) => !prev)}
                  >
                    <Terminal size={13} /> {showLogs ? "Hide execution logs" : "Inspect execution logs"}
                  </Button>
                }
              >
                <div className="rp-stack" style={{ gap: 6 }}>
                  {showLogs && (
                    <div
                      className="rp-mono"
                      style={{
                        padding: 10,
                        borderRadius: "var(--radius-sm)",
                        background: "var(--bg-subtle)",
                        border: "1px solid var(--border-subtle)",
                        fontSize: 11.5,
                        maxHeight: 220,
                        overflowY: "auto",
                        whiteSpace: "pre-wrap",
                      }}
                    >
                      {logsQuery.isLoading
                        ? "Loading execution logs..."
                        : logsQuery.data?.log_lines.length
                          ? logsQuery.data.log_lines.join("\n")
                          : "No log lines recorded yet."}
                    </div>
                  )}
                  {detail.events.map((ev) => (
                    <div
                      key={ev.id}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        gap: 8,
                        fontSize: 12,
                        padding: "5px 8px",
                        borderBottom: "1px solid var(--border-subtle)",
                      }}
                    >
                      <span>
                        <CheckCircle2 size={12} style={{ verticalAlign: "middle", marginRight: 6 }} />
                        <strong>{ev.event_type}</strong>: {ev.summary}
                      </span>
                      <span style={{ color: "var(--text-muted)", whiteSpace: "nowrap" }}>
                        {new Date(ev.created_at).toLocaleTimeString()}
                      </span>
                    </div>
                  ))}
                </div>
              </Panel>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
