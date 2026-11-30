import { useEffect, useState, type FormEvent } from "react";
import { BarChart3, Download, FlaskConical, PlayCircle, Plus, Trash2, Upload } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { apiUrl } from "../api/client";
import {
  useCreateExperimentMutation,
  useCreateRunMutation,
  useDatasetsQuery,
  useDeleteArtifactMutation,
  useDeleteExperimentMutation,
  useExperimentDetailQuery,
  useExperimentsQuery,
  useRecordMetricsMutation,
  useUploadArtifactMutation,
} from "../api/release3";
import type { ArtifactKind, ExperimentItem, RunStatus } from "../api/types";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { Panel } from "../components/ui/Panel";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../components/ui/StateBlock";

function statusTone(status: string): "ok" | "warning" | "error" | "active" | "neutral" {
  switch (status) {
    case "completed":
      return "ok";
    case "running":
      return "active";
    case "failed":
      return "error";
    case "cancelled":
      return "warning";
    default:
      return "neutral";
  }
}

export function ExperimentsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const pid = projectId ?? "";

  const datasetsQuery = useDatasetsQuery(projectId);
  const experimentsQuery = useExperimentsQuery(projectId);
  const createExpMutation = useCreateExperimentMutation(pid);
  const deleteExpMutation = useDeleteExperimentMutation(pid);
  const createRunMutation = useCreateRunMutation(pid);

  const [selectedExpId, setSelectedExpId] = useState<string>("");
  const detailQuery = useExperimentDetailQuery(selectedExpId || undefined);
  const recordMetricsMutation = useRecordMetricsMutation(pid, selectedExpId);
  const uploadArtifactMutation = useUploadArtifactMutation(selectedExpId);
  const deleteArtifactMutation = useDeleteArtifactMutation(selectedExpId);

  const [nameDraft, setNameDraft] = useState("");
  const [hypothesisDraft, setHypothesisDraft] = useState("");
  const [objectiveDraft, setObjectiveDraft] = useState("");
  const [datasetDraft, setDatasetDraft] = useState("");
  const [codeVerDraft, setCodeVerDraft] = useState("");
  const [configDraft, setConfigDraft] = useState('{"model": "ResNet-50", "lr": 0.001}');
  const [configError, setConfigError] = useState<string | null>(null);

  const [runProvider, setRunProvider] = useState("external_local");
  const [runStatus, setRunStatus] = useState<RunStatus>("completed");
  const [runNotes, setRunNotes] = useState("");
  const [runMetricName, setRunMetricName] = useState("accuracy");
  const [runMetricVal, setRunMetricVal] = useState("");
  const [runMetricStep, setRunMetricStep] = useState("1");

  const [metricDrafts, setMetricDrafts] = useState<
    Record<string, { name: string; value: string; step: string }>
  >({});
  const [artifactFiles, setArtifactFiles] = useState<Record<string, File | null>>({});
  const [artifactKinds, setArtifactKinds] = useState<Record<string, ArtifactKind>>({});
  const [confirmDelete, setConfirmDelete] = useState<ExperimentItem | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const experiments = experimentsQuery.data?.items ?? [];
  const datasets = datasetsQuery.data?.items ?? [];

  useEffect(() => {
    if (!selectedExpId && experiments.length > 0) {
      setSelectedExpId(experiments[0].id);
    }
  }, [experiments, selectedExpId]);

  const handleCreateExperiment = async (e: FormEvent) => {
    e.preventDefault();
    setConfigError(null);
    let parsedConfig: Record<string, unknown> = {};
    if (configDraft.trim()) {
      try {
        const val = JSON.parse(configDraft);
        if (!val || typeof val !== "object" || Array.isArray(val)) {
          setConfigError("Configuration must be a JSON object.");
          return;
        }
        parsedConfig = val as Record<string, unknown>;
      } catch {
        setConfigError("Invalid JSON in configuration field.");
        return;
      }
    }
    const created = await createExpMutation.mutateAsync({
      name: nameDraft.trim(),
      hypothesis: hypothesisDraft.trim() || null,
      objective: objectiveDraft.trim() || null,
      dataset_id: datasetDraft || null,
      code_version: codeVerDraft.trim() || null,
      configuration: parsedConfig,
    });
    setSelectedExpId(created.id);
    setNameDraft("");
    setHypothesisDraft("");
    setObjectiveDraft("");
    setCodeVerDraft("");
    setNotice(`Created planned experiment "${created.name}".`);
  };

  const handleRecordRun = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedExpId) return;
    const metrics =
      runMetricName.trim() && runMetricVal.trim() !== "" && !Number.isNaN(Number(runMetricVal))
        ? [
            {
              metric_name: runMetricName.trim(),
              metric_value: Number(runMetricVal),
              step: runMetricStep.trim() !== "" ? Number(runMetricStep) : null,
            },
          ]
        : [];
    const created = await createRunMutation.mutateAsync({
      experimentId: selectedExpId,
      payload: {
        execution_provider: runProvider.trim() || "external_recorded",
        status: runStatus,
        notes: runNotes.trim() || null,
        metrics,
      },
    });
    setRunNotes("");
    setRunMetricVal("");
    setNotice(`Recorded Run #${created.run_number}.`);
  };

  const handleAddMetric = async (runId: string) => {
    const draft = metricDrafts[runId] ?? { name: "accuracy", value: "", step: "" };
    if (!draft.name.trim() || draft.value.trim() === "" || Number.isNaN(Number(draft.value))) return;
    await recordMetricsMutation.mutateAsync({
      runId,
      metrics: [
        {
          metric_name: draft.name.trim(),
          metric_value: Number(draft.value),
          step: draft.step.trim() !== "" ? Number(draft.step) : null,
        },
      ],
    });
    setMetricDrafts((prev) => ({
      ...prev,
      [runId]: { ...draft, value: "" },
    }));
    setNotice("Metric point recorded.");
  };

  const handleUploadArtifact = async (runId: string) => {
    const f = artifactFiles[runId];
    if (!f) return;
    await uploadArtifactMutation.mutateAsync({
      runId,
      file: f,
      kind: artifactKinds[runId] ?? "other",
    });
    setArtifactFiles((prev) => ({ ...prev, [runId]: null }));
    setNotice(`Uploaded artifact "${f.name}".`);
  };

  const detail = detailQuery.data;
  const allMetricNames = Array.from(
    new Set((detail?.runs ?? []).flatMap((r) => r.metrics.map((m) => m.metric_name)))
  ).sort();

  if (experimentsQuery.isLoading) {
    return <LoadingState label="Loading project experiments..." />;
  }

  if (experimentsQuery.isError) {
    return (
      <ErrorState
        title="Could not load experiments"
        message={experimentsQuery.error.message}
        onRetry={() => void experimentsQuery.refetch()}
      />
    );
  }

  return (
    <div className="rp-stack" style={{ gap: 20 }}>
      <div className="rp-page-header">
        <div>
          <h1 className="rp-page-title">Experiments</h1>
          <p className="rp-page-subtitle">
            Plan hypotheses, connect datasets and code versions, and record externally executed runs, metrics, and artifacts.
          </p>
        </div>
        <Link to={`/projects/${pid}/results`}>
          <Button variant="secondary" size="sm">
            <BarChart3 size={14} /> Open Results & Stats
          </Button>
        </Link>
      </div>

      {notice && <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
      {configError && <NoticeBanner tone="error" message={configError} onDismiss={() => setConfigError(null)} />}
      {createExpMutation.error && <NoticeBanner tone="error" message={createExpMutation.error.message} />}
      {createRunMutation.error && <NoticeBanner tone="error" message={createRunMutation.error.message} />}

      <div className="rp-studio-split">
        <div className="rp-stack" style={{ gap: 16 }}>
          <Panel title="Create experiment plan">
            <form onSubmit={(e) => void handleCreateExperiment(e)} className="rp-stack" style={{ gap: 10 }}>
              <input
                className="rp-input"
                placeholder="Experiment name *"
                value={nameDraft}
                onChange={(e) => setNameDraft(e.target.value)}
                required
              />
              <textarea
                className="rp-textarea"
                rows={2}
                placeholder="Hypothesis..."
                value={hypothesisDraft}
                onChange={(e) => setHypothesisDraft(e.target.value)}
              />
              <input
                className="rp-input"
                placeholder="Objective..."
                value={objectiveDraft}
                onChange={(e) => setObjectiveDraft(e.target.value)}
              />
              <select
                className="rp-select"
                value={datasetDraft}
                onChange={(e) => setDatasetDraft(e.target.value)}
              >
                <option value="">No dataset linked</option>
                {datasets.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} ({d.row_count} rows)
                  </option>
                ))}
              </select>
              <input
                className="rp-input"
                placeholder="Code version / git commit (optional)"
                value={codeVerDraft}
                onChange={(e) => setCodeVerDraft(e.target.value)}
              />
              <textarea
                className="rp-textarea"
                rows={2}
                placeholder='Config JSON, e.g. {"lr": 0.001}'
                value={configDraft}
                onChange={(e) => setConfigDraft(e.target.value)}
              />
              <Button
                type="submit"
                variant="primary"
                size="sm"
                loading={createExpMutation.isPending}
                disabled={!nameDraft.trim()}
              >
                <Plus size={14} /> Create planned experiment
              </Button>
            </form>
          </Panel>

          <Panel title={`Experiments (${experiments.length})`}>
            {experiments.length === 0 ? (
              <EmptyState
                icon={<FlaskConical size={18} />}
                title="No experiments yet"
                description="Create an experiment plan above, link a dataset, and record runs as you execute them."
              />
            ) : (
              <div className="rp-stack" style={{ gap: 8 }}>
                {experiments.map((exp) => {
                  const active = (detail?.id ?? selectedExpId) === exp.id;
                  return (
                    <button
                      key={exp.id}
                      type="button"
                      onClick={() => setSelectedExpId(exp.id)}
                      style={{
                        textAlign: "left",
                        padding: "10px 12px",
                        borderRadius: "var(--radius-sm)",
                        border: active ? "1px solid var(--accent)" : "1px solid var(--border-subtle)",
                        background: active ? "var(--accent-tint)" : "var(--bg-subtle)",
                        cursor: "pointer",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "center" }}>
                        <strong style={{ fontSize: 13 }}>{exp.name}</strong>
                        <Badge tone={statusTone(exp.status)}>
                          {exp.has_executed_runs ? exp.status : `${exp.status} (0 runs)`}
                        </Badge>
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>
                        {exp.dataset_name ? `Dataset: ${exp.dataset_name}` : "No dataset"} · {exp.run_count} run(s)
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </Panel>
        </div>

        <div className="rp-stack" style={{ gap: 16 }}>
          {!selectedExpId || !detail ? (
            <Panel>
              <EmptyState
                icon={<FlaskConical size={20} />}
                title="Select or create an experiment"
                description="Inspect hypothesis, configuration, recorded runs, metrics, and artifacts here."
              />
            </Panel>
          ) : (
            <>
              <Panel
                title={detail.name}
                actions={
                  <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <Badge tone={statusTone(detail.status)}>
                      {detail.has_executed_runs ? detail.status : "Planned · Not yet executed"}
                    </Badge>
                    <Button variant="danger" size="sm" onClick={() => setConfirmDelete(detail)}>
                      <Trash2 size={14} /> Delete
                    </Button>
                  </div>
                }
              >
                <div className="rp-stack" style={{ gap: 10 }}>
                  {!detail.has_executed_runs && (
                    <NoticeBanner
                      tone="info"
                      message="This experiment is currently a plan with 0 recorded execution runs."
                    />
                  )}
                  {detail.hypothesis && (
                    <div>
                      <span className="rp-label">Hypothesis: </span>
                      <span>{detail.hypothesis}</span>
                    </div>
                  )}
                  {detail.objective && (
                    <div>
                      <span className="rp-label">Objective: </span>
                      <span>{detail.objective}</span>
                    </div>
                  )}
                  <div style={{ display: "flex", gap: 14, flexWrap: "wrap", fontSize: 13 }}>
                    <span>
                      <strong>Dataset:</strong>{" "}
                      {detail.dataset_name ? (
                        <Link to={`/projects/${pid}/datasets`} style={{ color: "var(--accent)", fontWeight: 600 }}>
                          {detail.dataset_name}
                        </Link>
                      ) : (
                        "None linked"
                      )}
                    </span>
                    <span>
                      <strong>Code version:</strong> <code>{detail.code_version || "untracked"}</code>
                    </span>
                  </div>
                  <pre
                    style={{
                      margin: 0,
                      padding: 10,
                      background: "var(--bg-subtle)",
                      borderRadius: "var(--radius-sm)",
                      fontSize: 12,
                      overflowX: "auto",
                    }}
                  >
                    {JSON.stringify(detail.configuration, null, 2)}
                  </pre>
                </div>
              </Panel>

              <Panel title="Record execution run (external / manual log)">
                <form onSubmit={(e) => void handleRecordRun(e)} className="rp-stack" style={{ gap: 10 }}>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    <input
                      className="rp-input"
                      style={{ maxWidth: 180 }}
                      value={runProvider}
                      onChange={(e) => setRunProvider(e.target.value)}
                      placeholder="Runtime, e.g. external_local"
                    />
                    <select
                      className="rp-select"
                      style={{ maxWidth: 150 }}
                      value={runStatus}
                      onChange={(e) => setRunStatus(e.target.value as RunStatus)}
                    >
                      <option value="completed">completed</option>
                      <option value="running">running</option>
                      <option value="failed">failed</option>
                      <option value="cancelled">cancelled</option>
                    </select>
                    <input
                      className="rp-input"
                      style={{ maxWidth: 150 }}
                      placeholder="Metric name"
                      value={runMetricName}
                      onChange={(e) => setRunMetricName(e.target.value)}
                    />
                    <input
                      className="rp-input"
                      style={{ maxWidth: 110 }}
                      type="number"
                      step="any"
                      placeholder="Value"
                      value={runMetricVal}
                      onChange={(e) => setRunMetricVal(e.target.value)}
                    />
                    <input
                      className="rp-input"
                      style={{ maxWidth: 80 }}
                      type="number"
                      placeholder="Step"
                      value={runMetricStep}
                      onChange={(e) => setRunMetricStep(e.target.value)}
                    />
                  </div>
                  <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <input
                      className="rp-input"
                      placeholder="Run notes (optional)..."
                      value={runNotes}
                      onChange={(e) => setRunNotes(e.target.value)}
                    />
                    <Button type="submit" variant="primary" size="sm" loading={createRunMutation.isPending}>
                      <PlayCircle size={14} /> Record run
                    </Button>
                  </div>
                </form>
              </Panel>

              {detail.runs.length > 1 && allMetricNames.length > 0 && (
                <Panel title="Run comparison">
                  <div style={{ overflowX: "auto" }}>
                    <table className="rp-table">
                      <thead>
                        <tr>
                          <th>Run</th>
                          <th>Status</th>
                          <th>Runtime</th>
                          {allMetricNames.map((m) => (
                            <th key={m}>{m} (latest)</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {detail.runs.map((run) => {
                          const latestByMetric: Record<string, number> = {};
                          for (const pt of run.metrics) {
                            latestByMetric[pt.metric_name] = pt.metric_value;
                          }
                          return (
                            <tr key={run.id}>
                              <td><strong>Run #{run.run_number}</strong></td>
                              <td><Badge tone={statusTone(run.status)}>{run.status}</Badge></td>
                              <td>{run.execution_provider}</td>
                              {allMetricNames.map((m) => (
                                <td key={m}>
                                  {latestByMetric[m] !== undefined ? latestByMetric[m] : "—"}
                                </td>
                              ))}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </Panel>
              )}

              <Panel title={`Recorded runs (${detail.runs.length})`}>
                {detail.runs.length === 0 ? (
                  <EmptyState
                    icon={<PlayCircle size={18} />}
                    title="No runs recorded"
                    description="Record an externally executed run above to log metrics and upload artifacts."
                  />
                ) : (
                  <div className="rp-stack" style={{ gap: 12 }}>
                    {detail.runs.map((run) => {
                      const md = metricDrafts[run.id] ?? { name: "accuracy", value: "", step: "" };
                      return (
                        <div
                          key={run.id}
                          style={{
                            padding: 12,
                            border: "1px solid var(--border-subtle)",
                            borderRadius: "var(--radius-sm)",
                            background: "var(--bg-subtle)",
                          }}
                        >
                          <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                              <strong>Run #{run.run_number}</strong>
                              <Badge tone={statusTone(run.status)}>{run.status}</Badge>
                              <Badge tone="neutral">
                                {run.is_externally_recorded ? `Recorded (${run.execution_provider})` : run.execution_provider}
                              </Badge>
                            </div>
                            <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                              {new Date(run.created_at).toLocaleString()}
                            </span>
                          </div>
                          {run.notes && <p style={{ margin: "6px 0 8px", fontSize: 13 }}>{run.notes}</p>}

                          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
                            {run.metrics.map((m) => (
                              <Badge key={m.id} tone="active">
                                {m.metric_name}{m.step !== null ? `@${m.step}` : ""}: {m.metric_value}
                              </Badge>
                            ))}
                          </div>

                          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 10, alignItems: "center" }}>
                            <input
                              className="rp-input"
                              style={{ maxWidth: 130, height: 30 }}
                              placeholder="metric"
                              value={md.name}
                              onChange={(e) =>
                                setMetricDrafts((prev) => ({ ...prev, [run.id]: { ...md, name: e.target.value } }))
                              }
                            />
                            <input
                              className="rp-input"
                              style={{ maxWidth: 95, height: 30 }}
                              type="number"
                              step="any"
                              placeholder="value"
                              value={md.value}
                              onChange={(e) =>
                                setMetricDrafts((prev) => ({ ...prev, [run.id]: { ...md, value: e.target.value } }))
                              }
                            />
                            <input
                              className="rp-input"
                              style={{ maxWidth: 75, height: 30 }}
                              type="number"
                              placeholder="step"
                              value={md.step}
                              onChange={(e) =>
                                setMetricDrafts((prev) => ({ ...prev, [run.id]: { ...md, step: e.target.value } }))
                              }
                            />
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => void handleAddMetric(run.id)}
                            >
                              + Metric
                            </Button>
                          </div>

                          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 10, alignItems: "center" }}>
                            <input
                              type="file"
                              style={{ fontSize: 12 }}
                              onChange={(e) =>
                                setArtifactFiles((prev) => ({ ...prev, [run.id]: e.target.files?.[0] ?? null }))
                              }
                            />
                            <select
                              className="rp-select"
                              style={{ maxWidth: 120, height: 30 }}
                              value={artifactKinds[run.id] ?? "other"}
                              onChange={(e) =>
                                setArtifactKinds((prev) => ({ ...prev, [run.id]: e.target.value as ArtifactKind }))
                              }
                            >
                              <option value="other">other</option>
                              <option value="weights">weights</option>
                              <option value="plot">plot</option>
                              <option value="predictions">predictions</option>
                              <option value="log">log</option>
                            </select>
                            <Button
                              variant="secondary"
                              size="sm"
                              disabled={!artifactFiles[run.id]}
                              onClick={() => void handleUploadArtifact(run.id)}
                            >
                              <Upload size={12} /> Attach artifact
                            </Button>
                          </div>

                          {run.artifacts.length > 0 && (
                            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
                              {run.artifacts.map((art) => (
                                <div
                                  key={art.id}
                                  style={{
                                    display: "inline-flex",
                                    alignItems: "center",
                                    gap: 6,
                                    padding: "4px 8px",
                                    border: "1px solid var(--border-subtle)",
                                    borderRadius: "var(--radius-sm)",
                                    background: "var(--bg-surface)",
                                    fontSize: 12,
                                  }}
                                >
                                  <Badge tone="neutral">{art.kind}</Badge>
                                  <a
                                    href={apiUrl(`/api/artifacts/${art.id}/download`)}
                                    target="_blank"
                                    rel="noreferrer"
                                    style={{ color: "var(--accent)", display: "inline-flex", alignItems: "center", gap: 4 }}
                                  >
                                    <Download size={12} /> {art.filename}
                                  </a>
                                  <button
                                    type="button"
                                    aria-label="Delete artifact"
                                    onClick={() => void deleteArtifactMutation.mutateAsync(art.id)}
                                    style={{ border: "none", background: "transparent", cursor: "pointer", color: "var(--text-muted)" }}
                                  >
                                    <Trash2 size={12} />
                                  </button>
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </Panel>
            </>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(confirmDelete)}
        title="Delete experiment?"
        description={`Delete "${confirmDelete?.name}" along with all recorded runs, metrics, and artifacts?`}
        confirmLabel="Delete experiment"
        confirmVariant="danger"
        loading={deleteExpMutation.isPending}
        onCancel={() => setConfirmDelete(null)}
        onConfirm={async () => {
          if (!confirmDelete) return;
          await deleteExpMutation.mutateAsync(confirmDelete.id);
          setConfirmDelete(null);
          setSelectedExpId("");
          setNotice("Experiment deleted.");
        }}
      />
    </div>
  );
}
