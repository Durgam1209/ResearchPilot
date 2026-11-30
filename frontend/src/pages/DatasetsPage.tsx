import { useEffect, useState, type FormEvent } from "react";
import { Database, FileSpreadsheet, FlaskConical, Trash2, Upload } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import {
  useDatasetRowsQuery,
  useDatasetsQuery,
  useDeleteDatasetMutation,
  useUpdateDatasetMutation,
  useUploadDatasetMutation,
} from "../api/release3";
import type { DatasetItem } from "../api/types";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { Panel } from "../components/ui/Panel";
import { EmptyState, ErrorState, LoadingState, NoticeBanner } from "../components/ui/StateBlock";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DatasetsPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const pid = projectId ?? "";

  const datasetsQuery = useDatasetsQuery(projectId);
  const uploadMutation = useUploadDatasetMutation(pid);
  const updateMutation = useUpdateDatasetMutation(pid);
  const deleteMutation = useDeleteDatasetMutation(pid);

  const [selectedId, setSelectedId] = useState<string>("");
  const [rowOffset, setRowOffset] = useState(0);
  const rowLimit = 25;

  const [file, setFile] = useState<File | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [nameDraft, setNameDraft] = useState("");
  const [descDraft, setDescDraft] = useState("");
  const [sourceUrlDraft, setSourceUrlDraft] = useState("");
  const [licenseDraft, setLicenseDraft] = useState("");

  const [editSourceUrl, setEditSourceUrl] = useState("");
  const [editLicense, setEditLicense] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<DatasetItem | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const datasets = datasetsQuery.data?.items ?? [];
  const activeDataset = datasets.find((d) => d.id === selectedId) ?? datasets[0] ?? null;

  useEffect(() => {
    if (activeDataset) {
      if (!selectedId) setSelectedId(activeDataset.id);
      setEditSourceUrl(activeDataset.source_url ?? "");
      setEditLicense(activeDataset.license ?? "");
      setEditDescription(activeDataset.description ?? "");
    }
  }, [activeDataset, selectedId]);

  const rowsQuery = useDatasetRowsQuery(activeDataset?.id, rowOffset, rowLimit);

  const handleUpload = async (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setUploadProgress(0);
    try {
      const created = await uploadMutation.mutateAsync({
        file,
        name: nameDraft,
        description: descDraft,
        source_url: sourceUrlDraft,
        license: licenseDraft,
        onProgress: setUploadProgress,
      });
      setSelectedId(created.id);
      setRowOffset(0);
      setFile(null);
      setNameDraft("");
      setDescDraft("");
      setSourceUrlDraft("");
      setLicenseDraft("");
      setNotice(`Uploaded and profiled "${created.name}" (${created.row_count} rows, ${created.column_count} columns).`);
    } finally {
      setUploadProgress(null);
    }
  };

  const handleSaveMetadata = async () => {
    if (!activeDataset) return;
    await updateMutation.mutateAsync({
      datasetId: activeDataset.id,
      payload: {
        description: editDescription,
        source_url: editSourceUrl,
        license: editLicense,
      },
    });
    setNotice("Dataset metadata saved.");
  };

  const handleDelete = async () => {
    if (!confirmDelete) return;
    await deleteMutation.mutateAsync(confirmDelete.id);
    setConfirmDelete(null);
    setSelectedId("");
    setRowOffset(0);
    setNotice("Dataset deleted.");
  };

  if (datasetsQuery.isLoading) {
    return <LoadingState label="Loading project datasets..." />;
  }

  if (datasetsQuery.isError) {
    return (
      <ErrorState
        title="Could not load datasets"
        message={datasetsQuery.error.message}
        onRetry={() => void datasetsQuery.refetch()}
      />
    );
  }

  return (
    <div className="rp-stack" style={{ gap: 20 }}>
      <div className="rp-page-header">
        <div>
          <h1 className="rp-page-title">Datasets</h1>
          <p className="rp-page-subtitle">
            Upload tabular CSV/TSV/JSON datasets, inspect inferred schemas, missing values, descriptive statistics, and paginated sample rows.
          </p>
        </div>
        <Link to={`/projects/${pid}/experiments`}>
          <Button variant="secondary" size="sm">
            <FlaskConical size={14} /> Open Experiments
          </Button>
        </Link>
      </div>

      {notice && <NoticeBanner tone="success" message={notice} onDismiss={() => setNotice(null)} />}
      {uploadMutation.error && <NoticeBanner tone="error" message={uploadMutation.error.message} />}
      {updateMutation.error && <NoticeBanner tone="error" message={updateMutation.error.message} />}

      <div className="rp-studio-split">
        <div className="rp-stack" style={{ gap: 16 }}>
          <Panel title="Upload dataset">
            <form onSubmit={(e) => void handleUpload(e)} className="rp-stack" style={{ gap: 10 }}>
              <input
                type="file"
                accept=".csv,.tsv,.json,text/csv,text/tab-separated-values,application/json"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
              <input
                className="rp-input"
                placeholder="Display name (optional)"
                value={nameDraft}
                onChange={(e) => setNameDraft(e.target.value)}
              />
              <input
                className="rp-input"
                placeholder="Source URL (optional)"
                value={sourceUrlDraft}
                onChange={(e) => setSourceUrlDraft(e.target.value)}
              />
              <input
                className="rp-input"
                placeholder="License, e.g. CC-BY-4.0 (optional)"
                value={licenseDraft}
                onChange={(e) => setLicenseDraft(e.target.value)}
              />
              <textarea
                className="rp-textarea"
                rows={2}
                placeholder="Description or preprocessing notes..."
                value={descDraft}
                onChange={(e) => setDescDraft(e.target.value)}
              />
              {uploadProgress !== null && (
                <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                  Uploading... {uploadProgress}%
                </div>
              )}
              <Button
                type="submit"
                variant="primary"
                size="sm"
                loading={uploadMutation.isPending}
                disabled={!file}
              >
                <Upload size={14} /> Upload & profile
              </Button>
            </form>
          </Panel>

          <Panel title={`Project datasets (${datasets.length})`}>
            {datasets.length === 0 ? (
              <EmptyState
                icon={<Database size={18} />}
                title="No datasets uploaded"
                description="Upload a CSV, TSV, or JSON records file to inspect schema and attach it to experiments."
              />
            ) : (
              <div className="rp-stack" style={{ gap: 8 }}>
                {datasets.map((ds) => {
                  const active = activeDataset?.id === ds.id;
                  return (
                    <button
                      key={ds.id}
                      type="button"
                      onClick={() => {
                        setSelectedId(ds.id);
                        setRowOffset(0);
                      }}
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
                        <strong style={{ fontSize: 13 }}>{ds.name}</strong>
                        <Badge tone="neutral">{ds.file_format.toUpperCase()}</Badge>
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>
                        {ds.row_count.toLocaleString()} rows · {ds.column_count} cols · {formatBytes(ds.file_size)}
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </Panel>
        </div>

        <div className="rp-stack" style={{ gap: 16 }}>
          {!activeDataset ? (
            <Panel>
              <EmptyState
                icon={<FileSpreadsheet size={20} />}
                title="Select or upload a dataset"
                description="Column profiles, missing values, descriptive statistics, and paginated sample rows will appear here."
              />
            </Panel>
          ) : (
            <>
              <Panel
                title={activeDataset.name}
                actions={
                  <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                    <Badge tone="active">
                      {activeDataset.row_count.toLocaleString()} rows · {activeDataset.column_count} columns
                    </Badge>
                    <Button variant="danger" size="sm" onClick={() => setConfirmDelete(activeDataset)}>
                      <Trash2 size={14} /> Delete
                    </Button>
                  </div>
                }
              >
                <div className="rp-stack" style={{ gap: 12 }}>
                  <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                    Original file: <code>{activeDataset.original_filename}</code> ({formatBytes(activeDataset.file_size)})
                  </div>
                  <div className="rp-grid-2" style={{ gap: 10 }}>
                    <div>
                      <label className="rp-label">Source URL</label>
                      <input
                        className="rp-input"
                        value={editSourceUrl}
                        onChange={(e) => setEditSourceUrl(e.target.value)}
                        placeholder="https://..."
                      />
                    </div>
                    <div>
                      <label className="rp-label">License</label>
                      <input
                        className="rp-input"
                        value={editLicense}
                        onChange={(e) => setEditLicense(e.target.value)}
                        placeholder="CC-BY-4.0 / MIT / Internal"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="rp-label">Description</label>
                    <textarea
                      className="rp-textarea"
                      rows={2}
                      value={editDescription}
                      onChange={(e) => setEditDescription(e.target.value)}
                    />
                  </div>
                  <div>
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={updateMutation.isPending}
                      onClick={() => void handleSaveMetadata()}
                    >
                      Save metadata
                    </Button>
                  </div>
                </div>
              </Panel>

              <Panel title="Schema, missing values & descriptive statistics">
                <div style={{ overflowX: "auto" }}>
                  <table className="rp-table">
                    <thead>
                      <tr>
                        <th>Column</th>
                        <th>Type</th>
                        <th>Non-null</th>
                        <th>Missing</th>
                        <th>Unique</th>
                        <th>Mean ± SD</th>
                        <th>Min / Median / Max</th>
                        <th>Samples</th>
                      </tr>
                    </thead>
                    <tbody>
                      {activeDataset.schema_columns.map((col) => (
                        <tr key={col.name}>
                          <td><strong>{col.name}</strong></td>
                          <td><Badge tone={col.inferred_type === "numeric" ? "active" : "neutral"}>{col.inferred_type}</Badge></td>
                          <td>{col.non_null_count}</td>
                          <td>{col.missing_count > 0 ? <Badge tone="warning">{col.missing_count}</Badge> : "0"}</td>
                          <td>{col.unique_count}</td>
                          <td>
                            {col.mean !== null
                              ? `${col.mean.toFixed(3)} ± ${(col.std ?? 0).toFixed(3)}`
                              : "—"}
                          </td>
                          <td>
                            {col.min !== null
                              ? `${col.min.toFixed(2)} / ${(col.median ?? 0).toFixed(2)} / ${(col.max ?? 0).toFixed(2)}`
                              : "—"}
                          </td>
                          <td style={{ fontSize: 12, color: "var(--text-muted)" }}>
                            {col.sample_values.slice(0, 3).join(", ") || "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Panel>

              <Panel
                title="Sample rows (paginated)"
                actions={
                  <div style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12.5 }}>
                    <span>
                      Rows {activeDataset.row_count === 0 ? 0 : rowOffset + 1}–
                      {Math.min(rowOffset + rowLimit, activeDataset.row_count)} of{" "}
                      {activeDataset.row_count}
                    </span>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={rowOffset === 0}
                      onClick={() => setRowOffset(Math.max(0, rowOffset - rowLimit))}
                    >
                      Prev
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={rowOffset + rowLimit >= activeDataset.row_count}
                      onClick={() => setRowOffset(rowOffset + rowLimit)}
                    >
                      Next
                    </Button>
                  </div>
                }
              >
                {rowsQuery.isLoading ? (
                  <LoadingState label="Loading sample rows..." />
                ) : rowsQuery.isError ? (
                  <ErrorState message={rowsQuery.error.message} />
                ) : (rowsQuery.data?.rows.length ?? 0) === 0 ? (
                  <EmptyState
                    icon={<FileSpreadsheet size={18} />}
                    title="No rows in dataset"
                    description="This dataset has zero data rows."
                  />
                ) : (
                  <div style={{ overflowX: "auto" }}>
                    <table className="rp-table">
                      <thead>
                        <tr>
                          {rowsQuery.data?.columns.map((col) => (
                            <th key={col}>{col}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {rowsQuery.data?.rows.map((row, idx) => (
                          <tr key={idx}>
                            {rowsQuery.data?.columns.map((col) => (
                              <td key={col}>
                                {row[col] === null || row[col] === undefined ? (
                                  <span style={{ color: "var(--text-muted)", fontStyle: "italic" }}>null</span>
                                ) : (
                                  row[col]
                                )}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Panel>

              <Panel title={`Associated experiments (${activeDataset.associated_experiments.length})`}>
                {activeDataset.associated_experiments.length === 0 ? (
                  <p style={{ margin: 0, fontSize: 13, color: "var(--text-muted)" }}>
                    No experiments linked yet. Create one in{" "}
                    <Link to={`/projects/${pid}/experiments`} style={{ color: "var(--accent)", fontWeight: 600 }}>
                      Experiments
                    </Link>
                    .
                  </p>
                ) : (
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    {activeDataset.associated_experiments.map((exp) => (
                      <Link
                        key={exp.id}
                        to={`/projects/${pid}/experiments`}
                        style={{
                          padding: "8px 12px",
                          borderRadius: "var(--radius-sm)",
                          border: "1px solid var(--border-subtle)",
                          background: "var(--bg-subtle)",
                          fontSize: 13,
                        }}
                      >
                        <strong>{exp.name}</strong> · <Badge tone="neutral">{exp.status}</Badge> · {exp.run_count} run(s)
                      </Link>
                    ))}
                  </div>
                )}
              </Panel>
            </>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(confirmDelete)}
        title="Delete dataset?"
        description={`Delete "${confirmDelete?.name}" from disk and unlink it from experiments?`}
        confirmLabel="Delete dataset"
        confirmVariant="danger"
        loading={deleteMutation.isPending}
        onCancel={() => setConfirmDelete(null)}
        onConfirm={() => void handleDelete()}
      />
    </div>
  );
}
