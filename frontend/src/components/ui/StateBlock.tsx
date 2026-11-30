import type { ReactNode } from "react";
import { AlertCircle, CheckCircle2, Info, Loader2 } from "lucide-react";
import { Button } from "./Button";

export function LoadingState({ label = "Loading..." }: { label?: string }) {
  return (
    <div className="rp-state-box" role="status" aria-live="polite">
      <div className="rp-state-icon">
        <Loader2 size={18} className="rp-spin" />
      </div>
      <div className="rp-state-desc">{label}</div>
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="rp-state-box">
      <div className="rp-state-icon">{icon}</div>
      <div className="rp-state-title">{title}</div>
      <div className="rp-state-desc">{description}</div>
      {action && <div style={{ marginTop: 6 }}>{action}</div>}
    </div>
  );
}

export function ErrorState({
  title = "Unable to load data",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="rp-state-box" role="alert">
      <div
        className="rp-state-icon"
        style={{ background: "var(--danger-bg)", color: "var(--danger-text)" }}
      >
        <AlertCircle size={18} />
      </div>
      <div className="rp-state-title">{title}</div>
      <div className="rp-state-desc">{message}</div>
      {onRetry && (
        <Button variant="secondary" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function NoticeBanner({
  tone,
  message,
  onDismiss,
}: {
  tone: "error" | "success" | "info";
  message: string;
  onDismiss?: () => void;
}) {
  const Icon = tone === "error" ? AlertCircle : tone === "success" ? CheckCircle2 : Info;
  return (
    <div className={`rp-banner rp-banner-${tone}`} role={tone === "error" ? "alert" : "status"}>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <Icon size={16} style={{ flexShrink: 0 }} />
        <span>{message}</span>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          style={{
            background: "transparent",
            border: "none",
            cursor: "pointer",
            fontWeight: 600,
          }}
          aria-label="Dismiss message"
        >
          ×
        </button>
      )}
    </div>
  );
}
