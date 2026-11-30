import { useEffect, useMemo, useState, type FormEvent } from "react";
import { BarChart3, BookmarkCheck, FlaskConical, Sigma, Trash2 } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import {
  useCreateFindingMutation,
  useDeleteFindingMutation,
  useExperimentsQuery,
  useFindingsQuery,
  useResultsSummaryQuery,
  useStatisticalAnalysisMutation,
} from "../api/release3";
import type { StatisticalAnalysisResponse, StatisticalTestType } from "../api/types";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Panel } from "../components/ui/Panel";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../components/ui/StateBlock";

export function ResultsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const pid = projectId ?? "";

  const experimentsQuery = useExperimentsQuery(projectId);
  const summaryQuery = useResultsSummaryQuery(projectId);
  const findingsQuery = useFindingsQuery(projectId);
  const analyzeMutation = useStatisticalAnalysisMutation(pid);
  const createFindingMutation = useCreateFindingMutation(pid);
  const deleteFindingMutation = useDeleteFindingMutation(pid);

  const [selectedExpIds, setSelectedExpIds] = useState<string[]>([]);
  const [selectedMetric, setSelectedMetric] = useState<string>("");
  const [secondaryMetric, setSecondaryMetric] = useState<string>("");
  const [testType, setTestType] = useState<StatisticalTestType>("descriptive");
  const [groupARuns, setGroupARuns] = useState<string[]>([]);
  const [groupBRuns, setGroupBRuns] = useState<string[]>([]);
  const [statResult, setStatResult] = useState<StatisticalAnalysisResponse | null>(null);

  const [findingExpId, setFindingExpId] = useState("");
  const [findingTitle, setFindingTitle] = useState("");
  const [findingSummary, setFindingSummary] = useState("");
  const [findingAssumptions, setFindingAssumptions] = useState("");
  const [findingLimitations, setFindingLimitations] = useState("");
  const [saveAsNote, setSaveAsNote] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);

  const experiments = experimentsQuery.data?.items ?? [];
  const summary = summaryQuery.data;
  const metricNames = summary?.metric_names ?? [];

  useEffect(() => {
    if (!selectedMetric && metricNames.length > 0) {
      setSelectedMetric(metricNames[0]);
    }
    if (!secondaryMetric && metricNames.length > 1) {
      setSecondaryMetric(metricNames[1]);
    }
  }, [metricNames, secondaryMetric, selectedMetric]);

  useEffect(() => {
    if (!findingExpId && experiments.length > 0) {
      setFindingExpId(experiments[0].id);
    }
  }, [experiments, findingExpId]);

  const filteredPoints = useMemo(() => {
    const pts = summary?.points ?? [];
    return pts.filter(
      (p) =>
        (!selectedMetric || p.metric_name === selectedMetric) &&
        (selectedExpIds.length === 0 || selectedExpIds.includes(p.experiment_id))
    );
  }, [selectedExpIds, selectedMetric, summary?.points]);

  // Distinct runs across visible points (preserving order)
  const distinctRuns = useMemo(() => {
    const map = new Map<
      string,
      {
        run_id: string;
        run_number: number;
        experiment_id: string;
        experiment_name: string;
        dataset_name: string | null;
        latest_value: number;
        step_points: { step: number; value: number }[];
      }
    >();
    for (const pt of filteredPoints) {
      const cur = map.get(pt.run_id) ?? {
        run_id: pt.run_id,
        run_number: pt.run_number,
        experiment_id: pt.experiment_id,
        experiment_name: pt.experiment_name,
        dataset_name: pt.dataset_name,
        latest_value: pt.metric_value,
        step_points: [],
      };
      cur.latest_value = pt.metric_value;
      if (pt.step !== null) {
        cur.step_points.push({ step: pt.step, value: pt.metric_value });
      }
      map.set(pt.run_id, cur);
    }
    return Array.from(map.values());
  }, [filteredPoints]);

  useEffect(() => {
    if (groupARuns.length === 0 && distinctRuns.length > 0) {
      setGroupARuns([distinctRuns[0].run_id]);
      if (distinctRuns.length > 1) {
        setGroupBRuns([distinctRuns[1].run_id]);
      }
    }
  }, [distinctRuns, groupARuns.length]);

  const toggleExp = (id: string) => {
    setSelectedExpIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const toggleRun = (setter: React.Dispatch<React.SetStateAction<string[]>>, runId: string) => {
    setter((prev) => (prev.includes(runId) ? prev.filter((x) => x !== runId) : [...prev, runId]));
  };

  const handleRunStats = async () => {
    if (!selectedMetric || groupARuns.length === 0) return;
    const res = await analyzeMutation.mutateAsync({
      test_type: testType,
      metric_name: selectedMetric,
      secondary_metric_name: testType === "pearson_correlation" ? secondaryMetric : undefined,
      group_a_run_ids: groupARuns,
      group_b_run_ids: testType === "welch_t" ? groupBRuns : [],
    });
    setStatResult(res);
  };

  const handleCreateFinding = async (e: FormEvent) => {
    e.preventDefault();
    if (!findingExpId || !findingTitle.trim() || !findingSummary.trim()) return;
    await createFindingMutation.mutateAsync({
      experiment_id: findingExpId,
      run_ids: Array.from(new Set([...groupARuns, ...groupBRuns])),
      title: findingTitle.trim(),
      summary: findingSummary.trim(),
      assumptions: findingAssumptions.trim() || null,
      limitations: findingLimitations.trim() || null,
      statistical_test: statResult ? (statResult as unknown as Record<string, unknown>) : null,
      save_as_note: saveAsNote,
    });
    setFindingTitle("");
    setFindingSummary("");
    setFindingAssumptions("");
    setFindingLimitations("");
    setNotice(saveAsNote ? "Finding recorded and saved to project notes." : "Finding recorded.");
  };

  if (experimentsQuery.isLoading || summaryQuery.isLoading) {
    return <LoadingState label="Loading results and statistical workspace..." />;
  }

  if (experimentsQuery.isError || summaryQuery.isError) {
    return (
      <ErrorState
        title="Could not load results"
        message={experimentsQuery.error?.message || summaryQuery.error?.message || "Unknown error"}
      />
    );
  }

  const maxBarVal = Math.max(...distinctRuns.map((r) => Math.abs(r.latest_value)), 1e-6);
  const runsWithSteps = distinctRuns.filter((r) => r.step_points.length > 1);
  const allStepVals = runsWithSteps.flatMap((r) => r.step_points.map((s) => s.value));
  const minY = allStepVals.length > 0 ? Math.min(...allStepVals) : 0;
  const maxY = allStepVals.length > 0 ? Math.max(...allStepVals) : 1;
  const spanY = Math.max(maxY - minY, 1e-6);
  const maxStep = Math.max(...runsWithSteps.flatMap((r) => r.step_points.map((s) => s.step)), 1);
  const palette = ["#1f5c4b", "#b86b2b", "#2e5a88", "#8c3b55", "#5c6b2f"];

  return (
    <div className="rp-stack" style={{ gap: 20 }}>
      <div className="rp-page-header">
        <div>
          <h1 className="rp-page-title">Results & Statistical Analysis</h1>
          <p className="rp-page-subtitle">
            Visualize metrics across runs, run statistical tests with explicit assumptions, and link recorded findings back to source experiments and datasets.
          </p>
        </div>
        <Link to={`/projects/${pid}/experiments`}>
          <Button variant="secondary" size="sm">
            <FlaskConical size={14} /> Manage Experiments
          </Button>
        </Link>
      </div>

      {notice && <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
      {analyzeMutation.error && <NoticeBanner tone="error" message={analyzeMutation.error.message} />}
      {createFindingMutation.error && <NoticeBanner tone="error" message={createFindingMutation.error.message} />}

      <Panel title="Experiment & metric filter">
        {experiments.length === 0 || metricNames.length === 0 ? (
          <EmptyState
            icon={<BarChart3 size={18} />}
            title="No recorded experiment metrics yet"
            description="Record at least one execution run with numeric metrics in Experiments to visualize and analyze results."
          />
        ) : (
          <div className="rp-stack" style={{ gap: 12 }}>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
              <label className="rp-label" style={{ margin: 0 }}>Primary metric:</label>
              <select
                className="rp-select"
                style={{ maxWidth: 220 }}
                value={selectedMetric}
                onChange={(e) => setSelectedMetric(e.target.value)}
              >
                {metricNames.map((m) => (
                  <option key={m} value={m}>{m}</option>
                ))}
              </select>
            </div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {experiments.map((exp) => (
                <label
                  key={exp.id}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    padding: "6px 10px",
                    borderRadius: "var(--radius-sm)",
                    border: "1px solid var(--border-subtle)",
                    background:
                      selectedExpIds.length === 0 || selectedExpIds.includes(exp.id)
                        ? "var(--accent-tint)"
                        : "var(--bg-subtle)",
                    fontSize: 12.5,
                    cursor: "pointer",
                  }}
                >
                  <input
                    type="checkbox"
                    checked={selectedExpIds.includes(exp.id)}
                    onChange={() => toggleExp(exp.id)}
                  />
                  <span>{exp.name}</span>
                  {exp.dataset_name && <Badge tone="neutral">{exp.dataset_name}</Badge>}
                </label>
              ))}
            </div>
          </div>
        )}
      </Panel>

      {experiments.length > 0 && (
        <Panel title="Experiment comparison & dataset provenance">
          <div style={{ overflowX: "auto" }}>
            <table className="rp-table">
              <thead>
                <tr>
                  <th>Experiment</th>
                  <th>Source Dataset</th>
                  <th>Status</th>
                  <th>Runs</th>
                  {metricNames.map((m) => (
                    <th key={m}>{m} (latest)</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {experiments
                  .filter((e) => selectedExpIds.length === 0 || selectedExpIds.includes(e.id))
                  .map((exp) => (
                    <tr key={exp.id}>
                      <td>
                        <Link to={`/projects/${pid}/experiments`} style={{ color: "var(--accent)", fontWeight: 600 }}>
                          {exp.name}
                        </Link>
                      </td>
                      <td>
                        {exp.dataset_name ? (
                          <Link to={`/projects/${pid}/datasets`} style={{ color: "var(--accent)" }}>
                            {exp.dataset_name}
                          </Link>
                        ) : (
                          "None linked"
                        )}
                      </td>
                      <td>
                        <Badge tone={exp.status === "completed" ? "ok" : exp.status === "failed" ? "error" : "neutral"}>
                          {exp.has_executed_runs ? exp.status : "planned (0 runs)"}
                        </Badge>
                      </td>
                      <td>{exp.run_count}</td>
                      {metricNames.map((m) => (
                        <td key={m}>
                          {exp.latest_metrics[m] !== undefined ? exp.latest_metrics[m] : "—"}
                        </td>
                      ))}
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {distinctRuns.length > 0 && (
        <div className="rp-grid-2" style={{ gap: 16 }}>
          <Panel title={`Run comparison chart · ${selectedMetric}`}>
            <svg viewBox="0 0 540 240" style={{ width: "100%", height: "auto" }} role="img" aria-label="Run comparison bar chart">
              {distinctRuns.slice(0, 8).map((run, idx) => {
                const count = Math.min(distinctRuns.length, 8);
                const barWidth = Math.max(24, Math.floor(380 / count) - 16);
                const x = 50 + idx * (barWidth + 16);
                const height = Math.max(4, Math.round((Math.abs(run.latest_value) / maxBarVal) * 150));
                const y = 180 - height;
                const fill = palette[idx % palette.length];
                return (
                  <g key={run.run_id}>
                    <rect x={x} y={y} width={barWidth} height={height} rx={4} fill={fill} />
                    <text x={x + barWidth / 2} y={y - 6} textAnchor="middle" fontSize="11" fill="#2c2a26">
                      {run.latest_value.toFixed(3)}
                    </text>
                    <text x={x + barWidth / 2} y={198} textAnchor="middle" fontSize="10" fill="#5e5a52">
                      R#{run.run_number}
                    </text>
                    <text x={x + barWidth / 2} y={212} textAnchor="middle" fontSize="9" fill="#7a7468">
                      {run.experiment_name.slice(0, 12)}
                    </text>
                  </g>
                );
              })}
              <line x1="36" y1="180" x2="520" y2="180" stroke="#d9d3c7" strokeWidth="1" />
            </svg>
          </Panel>

          <Panel title={`Step trend chart · ${selectedMetric}`}>
            {runsWithSteps.length === 0 ? (
              <EmptyState
                icon={<BarChart3 size={18} />}
                title="No multi-step series"
                description="Log metrics across multiple step numbers in Experiments to display progression curves."
              />
            ) : (
              <svg viewBox="0 0 540 240" style={{ width: "100%", height: "auto" }} role="img" aria-label="Step progression chart">
                <line x1="45" y1="20" x2="45" y2="185" stroke="#d9d3c7" strokeWidth="1" />
                <line x1="45" y1="185" x2="520" y2="185" stroke="#d9d3c7" strokeWidth="1" />
                <text x="8" y="28" fontSize="10" fill="#6f6a60">{maxY.toFixed(2)}</text>
                <text x="8" y="185" fontSize="10" fill="#6f6a60">{minY.toFixed(2)}</text>
                {runsWithSteps.slice(0, 5).map((run, idx) => {
                  const sorted = [...run.step_points].sort((a, b) => a.step - b.step);
                  const ptsStr = sorted
                    .map((p) => {
                      const px = 55 + (p.step / Math.max(maxStep, 1)) * 450;
                      const py = 180 - ((p.value - minY) / spanY) * 150;
                      return `${px.toFixed(1)},${py.toFixed(1)}`;
                    })
                    .join(" ");
                  const stroke = palette[idx % palette.length];
                  return (
                    <g key={run.run_id}>
                      <polyline fill="none" stroke={stroke} strokeWidth="2.5" points={ptsStr} />
                      {sorted.map((p, pidx) => {
                        const px = 55 + (p.step / Math.max(maxStep, 1)) * 450;
                        const py = 180 - ((p.value - minY) / spanY) * 150;
                        return <circle key={pidx} cx={px} cy={py} r="3.5" fill={stroke} />;
                      })}
                      <text x={55 + idx * 95} y={215} fontSize="10" fill={stroke}>
                        ● {run.experiment_name.slice(0, 10)} R#{run.run_number}
                      </text>
                    </g>
                  );
                })}
              </svg>
            )}
          </Panel>
        </div>
      )}

      {distinctRuns.length > 0 && (
        <Panel
          title="Statistical analysis"
          actions={
            <Button
              variant="primary"
              size="sm"
              loading={analyzeMutation.isPending}
              disabled={!selectedMetric || groupARuns.length === 0}
              onClick={() => void handleRunStats()}
            >
              <Sigma size={14} /> Run test
            </Button>
          }
        >
          <div className="rp-stack" style={{ gap: 12 }}>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
              <select
                className="rp-select"
                style={{ maxWidth: 260 }}
                value={testType}
                onChange={(e) => setTestType(e.target.value as StatisticalTestType)}
              >
                <option value="descriptive">Descriptive Summary & 95% CI</option>
                <option value="welch_t">Welch's Two-Sample t-test (Group A vs B)</option>
                <option value="pearson_correlation">Pearson Correlation (Metric X vs Y)</option>
              </select>
              {testType === "pearson_correlation" && (
                <select
                  className="rp-select"
                  style={{ maxWidth: 220 }}
                  value={secondaryMetric}
                  onChange={(e) => setSecondaryMetric(e.target.value)}
                >
                  {metricNames.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              )}
            </div>

            <div className="rp-grid-2" style={{ gap: 12 }}>
              <div>
                <div className="rp-label">Group A runs ({groupARuns.length} selected)</div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {distinctRuns.map((run) => (
                    <label key={run.run_id} style={{ fontSize: 12, display: "inline-flex", gap: 4, alignItems: "center" }}>
                      <input
                        type="checkbox"
                        checked={groupARuns.includes(run.run_id)}
                        onChange={() => toggleRun(setGroupARuns, run.run_id)}
                      />
                      <span>{run.experiment_name} R#{run.run_number}</span>
                    </label>
                  ))}
                </div>
              </div>

              {testType === "welch_t" && (
                <div>
                  <div className="rp-label">Group B runs ({groupBRuns.length} selected)</div>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {distinctRuns.map((run) => (
                      <label key={run.run_id} style={{ fontSize: 12, display: "inline-flex", gap: 4, alignItems: "center" }}>
                        <input
                          type="checkbox"
                          checked={groupBRuns.includes(run.run_id)}
                          onChange={() => toggleRun(setGroupBRuns, run.run_id)}
                        />
                        <span>{run.experiment_name} R#{run.run_number}</span>
                      </label>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {statResult && (
              <div
                style={{
                  padding: 12,
                  borderRadius: "var(--radius-sm)",
                  border: "1px solid var(--border-subtle)",
                  background: "var(--bg-subtle)",
                }}
              >
                <div style={{ fontWeight: 600, marginBottom: 6 }}>{statResult.summary}</div>
                {statResult.warnings.map((w, i) => (
                  <NoticeBanner key={i} tone="info" message={`Warning: ${w}`} />
                ))}
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
                  {Object.entries(statResult.statistics).map(([k, v]) => (
                    <Badge key={k} tone="active">
                      {k}: {v === null ? "undefined" : v}
                    </Badge>
                  ))}
                </div>
                <ul style={{ margin: "8px 0 0 18px", fontSize: 12.5, color: "var(--text-muted)" }}>
                  {statResult.assumptions.map((a, i) => (
                    <li key={i}>{a}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </Panel>
      )}

      <div className="rp-grid-2" style={{ gap: 16, alignItems: "start" }}>
        <Panel title="Record finding & limitations">
          {experiments.length === 0 ? (
            <EmptyState
              icon={<FlaskConical size={18} />}
              title="No source experiments"
              description="Create an experiment before recording findings."
            />
          ) : (
            <form onSubmit={(e) => void handleCreateFinding(e)} className="rp-stack" style={{ gap: 10 }}>
              <select
                className="rp-select"
                value={findingExpId}
                onChange={(e) => setFindingExpId(e.target.value)}
              >
                {experiments.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.name} ({e.dataset_name || "no dataset"})
                  </option>
                ))}
              </select>
              <input
                className="rp-input"
                placeholder="Finding title *"
                value={findingTitle}
                onChange={(e) => setFindingTitle(e.target.value)}
                required
              />
              <textarea
                className="rp-textarea"
                rows={3}
                placeholder="Observed conclusion & evidence *"
                value={findingSummary}
                onChange={(e) => setFindingSummary(e.target.value)}
                required
              />
              <input
                className="rp-input"
                placeholder="Statistical / experimental assumptions"
                value={findingAssumptions}
                onChange={(e) => setFindingAssumptions(e.target.value)}
              />
              <input
                className="rp-input"
                placeholder="Known limitations"
                value={findingLimitations}
                onChange={(e) => setFindingLimitations(e.target.value)}
              />
              <label style={{ display: "inline-flex", gap: 6, alignItems: "center", fontSize: 13 }}>
                <input
                  type="checkbox"
                  checked={saveAsNote}
                  onChange={(e) => setSaveAsNote(e.target.checked)}
                />
                <span>Also save to Project Notes</span>
              </label>
              <Button type="submit" variant="primary" size="sm" loading={createFindingMutation.isPending}>
                <BookmarkCheck size={14} /> Save finding
              </Button>
            </form>
          )}
        </Panel>

        <Panel title={`Saved findings (${findingsQuery.data?.total ?? 0})`}>
          {(findingsQuery.data?.items.length ?? 0) === 0 ? (
            <EmptyState
              icon={<BookmarkCheck size={18} />}
              title="No findings saved yet"
              description="Recorded findings preserve provenance to their source experiment and dataset."
            />
          ) : (
            <div className="rp-stack" style={{ gap: 10 }}>
              {findingsQuery.data?.items.map((f) => (
                <div
                  key={f.id}
                  style={{
                    padding: 12,
                    borderRadius: "var(--radius-sm)",
                    border: "1px solid var(--border-subtle)",
                    background: "var(--bg-subtle)",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 8, alignItems: "start" }}>
                    <strong>{f.title}</strong>
                    <button
                      type="button"
                      aria-label="Delete finding"
                      onClick={() => void deleteFindingMutation.mutateAsync(f.id)}
                      style={{ border: "none", background: "transparent", cursor: "pointer", color: "var(--text-muted)" }}
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 4 }}>
                    <Link to={`/projects/${pid}/experiments`}>
                      <Badge tone="active">Experiment: {f.experiment_name}</Badge>
                    </Link>
                    <Link to={`/projects/${pid}/datasets`}>
                      <Badge tone="neutral">Dataset: {f.dataset_name || "None"}</Badge>
                    </Link>
                  </div>
                  <p style={{ margin: "8px 0 4px", fontSize: 13 }}>{f.summary}</p>
                  {f.assumptions && (
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                      <strong>Assumptions:</strong> {f.assumptions}
                    </div>
                  )}
                  {f.limitations && (
                    <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                      <strong>Limitations:</strong> {f.limitations}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}
