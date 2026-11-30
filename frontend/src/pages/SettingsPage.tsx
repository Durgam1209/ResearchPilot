import { useState, type FormEvent } from "react";
import { Archive, Download, RefreshCw, RotateCcw } from "lucide-react";
import { apiUrl } from "../api/client";
import { useProvidersStatusQuery } from "../api/intelligence";
import {
  useAuthStatusQuery,
  useInferenceTelemetryQuery,
  useLoginMutation,
  useLogoutMutation,
  useRegisterMutation,
  useSystemStatusQuery,
  useUpdateUserPreferencesMutation,
  useUserPreferencesQuery,
} from "../api/projects";
import { useBackupsQuery, useCreateBackupMutation, useRestoreBackupMutation } from "../api/release4";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { Panel } from "../components/ui/Panel";
import { ErrorState, LoadingState, NoticeBanner } from "../components/ui/StateBlock";

export function SettingsPage() {
  const statusQuery = useSystemStatusQuery();
  const providersQuery = useProvidersStatusQuery();
  const telemetryQuery = useInferenceTelemetryQuery();
  const authQuery = useAuthStatusQuery();
  const prefsQuery = useUserPreferencesQuery();
  const updatePrefsMutation = useUpdateUserPreferencesMutation();
  const loginMutation = useLoginMutation();
  const registerMutation = useRegisterMutation();
  const logoutMutation = useLogoutMutation();
  const backupsQuery = useBackupsQuery();
  const createBackupMutation = useCreateBackupMutation();
  const restoreBackupMutation = useRestoreBackupMutation();
  const [confirmRestoreFilename, setConfirmRestoreFilename] = useState<string | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [authName, setAuthName] = useState("");
  const [authEmail, setAuthEmail] = useState("");
  const [authPassword, setAuthPassword] = useState("");

  const handleAuthSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (authMode === "register") {
      await registerMutation.mutateAsync({
        display_name: authName.trim(),
        email: authEmail.trim(),
        password: authPassword,
      });
    } else {
      await loginMutation.mutateAsync({
        email: authEmail.trim(),
        password: authPassword,
      });
    }
    setAuthPassword("");
  };

  return (
    <div className="rp-stack" style={{ gap: 20 }}>
      <div className="rp-page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="rp-page-title">Settings & Diagnostics</h1>
          <p className="rp-page-subtitle">
            Local storage configuration, database connectivity, and upcoming AI provider controls.
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => {
            void statusQuery.refetch();
            void providersQuery.refetch();
            void telemetryQuery.refetch();
          }}
          loading={statusQuery.isFetching || providersQuery.isFetching || telemetryQuery.isFetching}
        >
          <RefreshCw size={14} />
          Refresh status
        </Button>
      </div>

      <Panel title="Runtime diagnostics">
        {statusQuery.isLoading ? (
          <LoadingState label="Querying backend diagnostics..." />
        ) : statusQuery.isError ? (
          <ErrorState
            message={statusQuery.error.message}
            onRetry={() => void statusQuery.refetch()}
          />
        ) : statusQuery.data ? (
          <div className="rp-kv-list">
            <div className="rp-kv-key">Application</div>
            <div>
              {statusQuery.data.app_name} <span className="rp-mono">v{statusQuery.data.version}</span>
            </div>

            <div className="rp-kv-key">Environment</div>
            <div className="rp-mono">{statusQuery.data.environment}</div>

            <div className="rp-kv-key">Managed data directory</div>
            <div className="rp-mono">{statusQuery.data.data_dir}</div>

            <div className="rp-kv-key">Database status</div>
            <div>
              <Badge tone={statusQuery.data.database_status === "connected" ? "ok" : "error"}>
                {statusQuery.data.database_status}
              </Badge>
            </div>

            <div className="rp-kv-key">Worker queue</div>
            <div className="rp-mono">
              queued={statusQuery.data.worker_queue.queued}, running=
              {statusQuery.data.worker_queue.running}, completed=
              {statusQuery.data.worker_queue.completed}, failed=
              {statusQuery.data.worker_queue.failed}
            </div>

            <div className="rp-kv-key">PDF pipeline</div>
            <div style={{ color: "var(--text-secondary)" }}>{statusQuery.data.pdf_pipeline_status}</div>

            <div className="rp-kv-key">AI provider</div>
            <div style={{ color: "var(--text-secondary)" }}>{statusQuery.data.ai_provider_status}</div>
          </div>
        ) : null}
      </Panel>

      <div className="rp-grid-2">
        <Panel title="AI provider configuration">
          {providersQuery.isLoading ? (
            <LoadingState label="Checking AI providers..." />
          ) : providersQuery.isError ? (
            <ErrorState message={providersQuery.error.message} />
          ) : (
            <div className="rp-stack" style={{ gap: 12 }}>
              <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
                Active default provider:{" "}
                <strong className="rp-mono">{providersQuery.data?.active_provider}</strong>. Secrets
                are read from backend environment variables only and never stored in browser
                storage.
              </div>
              {providersQuery.data?.providers.map((prov) => (
                <div
                  key={prov.provider}
                  style={{
                    border: "1px solid var(--border-subtle)",
                    borderRadius: "var(--radius-sm)",
                    padding: 10,
                    background: "var(--bg-subtle)",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <strong className="rp-mono">{prov.provider}</strong>
                    <Badge tone={prov.status === "available" ? "ok" : prov.status === "unavailable" ? "warning" : "neutral"}>
                      {prov.status}
                    </Badge>
                  </div>
                  <div style={{ fontSize: 12.5, color: "var(--text-secondary)", marginTop: 4 }}>
                    {prov.detail}
                  </div>
                  {prov.available_models.length > 0 && (
                    <div className="rp-mono" style={{ fontSize: 11.5, marginTop: 4 }}>
                      Models: {prov.available_models.join(", ")}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </Panel>

        <Panel
          title="Backup & snapshots"
          actions={
            <Button
              variant="secondary"
              size="sm"
              loading={createBackupMutation.isPending}
              onClick={() => void createBackupMutation.mutateAsync()}
            >
              <Archive size={14} /> Create backup
            </Button>
          }
        >
          <div className="rp-stack" style={{ gap: 10 }}>
            <p style={{ margin: 0, fontSize: 13, color: "var(--text-secondary)" }}>
              Create portable ZIP backups of your SQLite database, PDFs, datasets, and artifacts under{" "}
              <span className="rp-mono">ResearchPilotData/backups/</span> (secrets and API keys are excluded).
            </p>
            {createBackupMutation.isSuccess && (
              <NoticeBanner
                tone="success"
                message={`Created backup ${createBackupMutation.data.filename}.`}
              />
            )}
            {restoreBackupMutation.isSuccess && (
              <NoticeBanner
                tone="success"
                message={`Restored from ${restoreBackupMutation.data.restored_from} (${restoreBackupMutation.data.verified_projects} projects, ${restoreBackupMutation.data.verified_documents} documents).`}
              />
            )}
            {createBackupMutation.error && (
              <NoticeBanner tone="error" message={createBackupMutation.error.message} />
            )}
            {restoreBackupMutation.error && (
              <NoticeBanner tone="error" message={restoreBackupMutation.error.message} />
            )}
            {backupsQuery.isLoading ? (
              <LoadingState label="Checking snapshots..." />
            ) : (backupsQuery.data?.items.length ?? 0) === 0 ? (
              <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                No backup archives created yet.
              </div>
            ) : (
              <div className="rp-stack" style={{ gap: 6 }}>
                {backupsQuery.data?.items.slice(0, 5).map((bkp) => (
                  <div
                    key={bkp.filename}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      flexWrap: "wrap",
                      gap: 8,
                      padding: "8px 10px",
                      borderRadius: "var(--radius-sm)",
                      background: "var(--bg-subtle)",
                      fontSize: 12.5,
                    }}
                  >
                    <div style={{ minWidth: 0, flex: "1 1 200px", overflowWrap: "anywhere" }}>
                      <strong className="rp-mono">{bkp.filename}</strong>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {(bkp.size_bytes / 1024).toFixed(1)} KB · Includes: {bkp.includes.join(", ") || "manifest"}
                      </div>
                    </div>
                    <div style={{ display: "flex", gap: 6, flexShrink: 0, flexWrap: "wrap" }}>
                      <a href={apiUrl(`/api/system/backups/${encodeURIComponent(bkp.filename)}/download`)} download>
                        <Button variant="ghost" size="sm">
                          <Download size={13} /> Download
                        </Button>
                      </a>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => setConfirmRestoreFilename(bkp.filename)}
                      >
                        <RotateCcw size={13} /> Restore
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Panel>
      </div>

      <Panel
        title="Inference telemetry & local tuning"
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void telemetryQuery.refetch()}
            loading={telemetryQuery.isFetching}
          >
            <RefreshCw size={14} /> Refresh telemetry
          </Button>
        }
      >
        {telemetryQuery.isLoading ? (
          <LoadingState label="Checking Ollama runners & token telemetry..." />
        ) : telemetryQuery.isError ? (
          <ErrorState
            message={telemetryQuery.error.message}
            onRetry={() => void telemetryQuery.refetch()}
          />
        ) : telemetryQuery.data ? (
          <div className="rp-stack" style={{ gap: 14 }}>
            <div className="rp-kv-list">
              <div className="rp-kv-key">Ollama endpoint</div>
              <div className="rp-mono">{telemetryQuery.data.ollama_url}</div>

              <div className="rp-kv-key">Context / predict budget</div>
              <div className="rp-mono">
                num_ctx={telemetryQuery.data.ollama_num_ctx}, num_predict=
                {telemetryQuery.data.ollama_num_predict}, keep_alive=
                {telemetryQuery.data.ollama_keep_alive}
              </div>

              <div className="rp-kv-key">Inference calls & throughput</div>
              <div className="rp-mono">
                calls={telemetryQuery.data.total_calls} (errors={telemetryQuery.data.error_count}) · avg_latency=
                {telemetryQuery.data.avg_latency_ms}ms
                {telemetryQuery.data.avg_tokens_per_second !== null
                  ? ` · ${telemetryQuery.data.avg_tokens_per_second} tok/s`
                  : ""}
              </div>

              <div className="rp-kv-key">Token usage &amp; memory</div>
              <div className="rp-mono">
                prompt={telemetryQuery.data.total_prompt_tokens}, completion=
                {telemetryQuery.data.total_completion_tokens}
                {typeof telemetryQuery.data.avg_retrieval_ms === "number"
                  ? ` · retrieval=${telemetryQuery.data.avg_retrieval_ms}ms`
                  : ""}
                {typeof telemetryQuery.data.avg_embedding_ms === "number"
                  ? ` · embed=${telemetryQuery.data.avg_embedding_ms}ms`
                  : ""}
                {typeof telemetryQuery.data.memory_available_mb === "number"
                  ? ` · RAM avail=${telemetryQuery.data.memory_available_mb}MB`
                  : ""}
                {typeof telemetryQuery.data.swap_used_mb === "number"
                  ? ` · swap=${telemetryQuery.data.swap_used_mb}MB`
                  : ""}
              </div>

              <div className="rp-kv-key">Active Ollama runners</div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {telemetryQuery.data.active_runners.length === 0 ? (
                  <span style={{ fontSize: 12.5, color: "var(--text-muted)" }}>
                    Idle (no models loaded in memory/VRAM)
                  </span>
                ) : (
                  telemetryQuery.data.active_runners.map((r) => (
                    <Badge key={r.name} tone={r.vram_mb > 0 ? "ok" : "neutral"}>
                      {r.name} · {r.processor_mode} ({r.vram_mb} MB VRAM / {r.size_mb} MB)
                    </Badge>
                  ))
                )}
              </div>
            </div>
          </div>
        ) : null}
      </Panel>

      <Panel title="Session & per-user preferences">
        <div className="rp-grid-2">
          <div className="rp-stack" style={{ gap: 10 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <strong style={{ fontSize: 13.5 }}>Workspace session</strong>
              <Badge tone={authQuery.data?.authenticated ? "ok" : "neutral"}>
                {authQuery.data?.authenticated
                  ? `Signed in: ${authQuery.data.user?.display_name}`
                  : authQuery.data?.auth_required
                    ? "Sign-in required"
                    : "Local single-user mode"}
              </Badge>
            </div>
            {(loginMutation.error || registerMutation.error) && (
              <NoticeBanner
                tone="error"
                message={loginMutation.error?.message || registerMutation.error?.message || "Auth error"}
              />
            )}
            {authQuery.data?.authenticated ? (
              <div className="rp-stack" style={{ gap: 8 }}>
                <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                  Signed in as <span className="rp-mono">{authQuery.data.user?.email}</span>
                </div>
                <div>
                  <Button
                    variant="secondary"
                    size="sm"
                    loading={logoutMutation.isPending}
                    onClick={() => void logoutMutation.mutateAsync()}
                  >
                    Sign out
                  </Button>
                </div>
              </div>
            ) : (
              <form onSubmit={(e) => void handleAuthSubmit(e)} className="rp-stack" style={{ gap: 8 }}>
                <div style={{ display: "flex", gap: 6 }}>
                  <Button
                    type="button"
                    size="sm"
                    variant={authMode === "login" ? "primary" : "secondary"}
                    onClick={() => setAuthMode("login")}
                  >
                    Sign in
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant={authMode === "register" ? "primary" : "secondary"}
                    onClick={() => setAuthMode("register")}
                  >
                    Create account
                  </Button>
                </div>
                {authMode === "register" && (
                  <input
                    className="rp-input"
                    placeholder="Display name"
                    value={authName}
                    onChange={(e) => setAuthName(e.target.value)}
                    required
                  />
                )}
                <input
                  className="rp-input"
                  type="email"
                  placeholder="Email"
                  value={authEmail}
                  onChange={(e) => setAuthEmail(e.target.value)}
                  required
                />
                <input
                  className="rp-input"
                  type="password"
                  placeholder="Password (min 6 chars)"
                  value={authPassword}
                  onChange={(e) => setAuthPassword(e.target.value)}
                  required
                />
                <div>
                  <Button
                    type="submit"
                    variant="primary"
                    size="sm"
                    loading={loginMutation.isPending || registerMutation.isPending}
                  >
                    {authMode === "register" ? "Register & sign in" : "Sign in"}
                  </Button>
                </div>
              </form>
            )}
          </div>

          <div className="rp-stack" style={{ gap: 10 }}>
            <strong style={{ fontSize: 13.5 }}>Default workspace preferences</strong>
            {prefsQuery.data ? (
              <div className="rp-stack" style={{ gap: 8, fontSize: 12.5 }}>
                <label style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <span>Default AI provider</span>
                  <select
                    className="rp-select"
                    style={{ width: 170 }}
                    value={prefsQuery.data.default_provider}
                    onChange={(e) =>
                      void updatePrefsMutation.mutateAsync({
                        default_provider: e.target.value as "ollama" | "hosted",
                      })
                    }
                  >
                    <option value="ollama">ollama (local)</option>
                    <option value="hosted">hosted</option>
                  </select>
                </label>
                <label style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <span>Default retrieval mode</span>
                  <select
                    className="rp-select"
                    style={{ width: 170 }}
                    value={prefsQuery.data.default_search_mode}
                    onChange={(e) =>
                      void updatePrefsMutation.mutateAsync({
                        default_search_mode: e.target.value as "lexical" | "hybrid",
                      })
                    }
                  >
                    <option value="hybrid">hybrid (FTS5 + Semantic)</option>
                    <option value="lexical">lexical (FTS5 only)</option>
                  </select>
                </label>
                <label style={{ display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={prefsQuery.data.execute_agents_async}
                    onChange={(e) =>
                      void updatePrefsMutation.mutateAsync({
                        execute_agents_async: e.target.checked,
                      })
                    }
                  />
                  <span>Run agent workflows asynchronously in background worker</span>
                </label>
                <label style={{ display: "inline-flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={prefsQuery.data.require_agent_approval}
                    onChange={(e) =>
                      void updatePrefsMutation.mutateAsync({
                        require_agent_approval: e.target.checked,
                      })
                    }
                  />
                  <span>Require researcher approval before finalizing agent runs</span>
                </label>
                {updatePrefsMutation.isSuccess && (
                  <NoticeBanner tone="success" message="Saved user workspace preferences." />
                )}
              </div>
            ) : (
              <LoadingState label="Loading preferences..." />
            )}
          </div>
        </div>
      </Panel>

      <ConfirmDialog
        open={Boolean(confirmRestoreFilename)}
        title="Restore workspace from backup?"
        description={`Restore database and files from "${confirmRestoreFilename}"? A safety backup of your current workspace will be created automatically first.`}
        confirmLabel="Restore workspace"
        confirmVariant="danger"
        loading={restoreBackupMutation.isPending}
        onCancel={() => setConfirmRestoreFilename(null)}
        onConfirm={async () => {
          if (!confirmRestoreFilename) return;
          await restoreBackupMutation.mutateAsync(confirmRestoreFilename);
          setConfirmRestoreFilename(null);
        }}
      />
    </div>
  );
}
