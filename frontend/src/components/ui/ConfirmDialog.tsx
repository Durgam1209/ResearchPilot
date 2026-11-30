import type { ReactNode } from "react";
import { X } from "lucide-react";
import { Button } from "./Button";

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  confirmVariant?: "primary" | "danger";
  loading?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  children?: ReactNode;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  confirmVariant = "primary",
  loading = false,
  onConfirm,
  onCancel,
  children,
}: ConfirmDialogProps) {
  if (!open) {
    return null;
  }

  return (
    <div className="rp-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
      <div className="rp-modal" style={{ maxWidth: 460 }}>
        <div className="rp-modal-header">
          <h3 id="confirm-title" className="rp-panel-title">
            {title}
          </h3>
          <Button variant="ghost" size="sm" onClick={onCancel} aria-label="Close dialog">
            <X size={16} />
          </Button>
        </div>
        <div className="rp-modal-body rp-stack">
          <p style={{ color: "var(--text-secondary)" }}>{description}</p>
          {children}
        </div>
        <div className="rp-modal-footer">
          <Button variant="secondary" onClick={onCancel} disabled={loading}>
            Cancel
          </Button>
          <Button variant={confirmVariant} onClick={onConfirm} loading={loading}>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}
