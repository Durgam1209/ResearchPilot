import { useRef, useState, type DragEvent } from "react";
import { AlertCircle, CheckCircle2, FileText, Trash2, Upload, X } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../../api/client";
import { getDocumentFileUrl, uploadProjectPdf } from "../../api/documents";
import type { DocumentItem } from "../../api/types";
import { Button } from "../ui/Button";
import { NoticeBanner } from "../ui/StateBlock";

const MAX_CLIENT_BYTES = 50 * 1024 * 1024;

interface QueuedFile {
  localId: string;
  file: File;
  status: "pending" | "uploading" | "done" | "duplicate" | "error";
  progress: number;
  error?: string;
  duplicateExisting?: DocumentItem;
  uploadedDoc?: DocumentItem;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function UploadPapersDialog({
  open,
  projectId,
  onClose,
}: {
  open: boolean;
  projectId: string;
  onClose: () => void;
}) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const queryClient = useQueryClient();

  const [queue, setQueue] = useState<QueuedFile[]>([]);
  const [dragging, setDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [validationNotice, setValidationNotice] = useState<string | null>(null);

  if (!open) {
    return null;
  }

  const addFiles = (files: FileList | File[]) => {
    const rejected: string[] = [];
    const accepted: QueuedFile[] = [];

    Array.from(files).forEach((file) => {
      if (!file.name.toLowerCase().endsWith(".pdf")) {
        rejected.push(`${file.name} (not a .pdf file)`);
        return;
      }
      if (file.size === 0) {
        rejected.push(`${file.name} (file is empty)`);
        return;
      }
      if (file.size > MAX_CLIENT_BYTES) {
        rejected.push(`${file.name} (exceeds 50 MB limit)`);
        return;
      }
      accepted.push({
        localId: `${file.name}-${file.size}-${crypto.randomUUID()}`,
        file,
        status: "pending",
        progress: 0,
      });
    });

    setValidationNotice(
      rejected.length > 0 ? `Skipped unsupported file(s): ${rejected.join(", ")}` : null
    );
    if (accepted.length > 0) {
      setQueue((prev) => [...prev, ...accepted]);
    }
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (event.dataTransfer.files.length > 0) {
      addFiles(event.dataTransfer.files);
    }
  };

  const updateItem = (localId: string, patch: Partial<QueuedFile>) => {
    setQueue((prev) => prev.map((item) => (item.localId === localId ? { ...item, ...patch } : item)));
  };

  const uploadSingle = async (item: QueuedFile, allowDuplicate = false) => {
    updateItem(item.localId, {
      status: "uploading",
      progress: 0,
      error: undefined,
      duplicateExisting: undefined,
    });
    try {
      const doc = await uploadProjectPdf(projectId, item.file, {
        allowDuplicate,
        onProgress: (percent) => updateItem(item.localId, { progress: percent }),
      });
      updateItem(item.localId, {
        status: "done",
        progress: 100,
        uploadedDoc: doc,
      });
      void queryClient.invalidateQueries({ queryKey: ["documents", projectId] });
    } catch (err) {
      if (err instanceof ApiError && err.code === "duplicate_document") {
        const details = err.details as { existing_document?: DocumentItem } | undefined;
        updateItem(item.localId, {
          status: "duplicate",
          error: err.message,
          duplicateExisting: details?.existing_document,
        });
      } else {
        updateItem(item.localId, {
          status: "error",
          error: err instanceof Error ? err.message : "Upload failed",
        });
      }
    }
  };

  const handleStartUpload = async () => {
    const pendingItems = queue.filter((item) => item.status === "pending" || item.status === "error");
    if (pendingItems.length === 0) {
      return;
    }
    setIsUploading(true);
    for (const item of pendingItems) {
      await uploadSingle(item, false);
    }
    setIsUploading(false);
  };

  const handleClose = () => {
    if (isUploading) return;
    setQueue([]);
    setValidationNotice(null);
    onClose();
  };

  const hasPending = queue.some((item) => item.status === "pending" || item.status === "error");

  return (
    <div
      className="rp-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="upload-papers-title"
    >
      <div className="rp-modal" style={{ maxWidth: 640 }}>
        <div className="rp-modal-header">
          <div>
            <h2 id="upload-papers-title" className="rp-panel-title">
              Upload research papers
            </h2>
            <p style={{ fontSize: 12.5, color: "var(--text-muted)", marginTop: 2 }}>
              Original PDFs are stored immutably before background text extraction begins.
            </p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            onClick={handleClose}
            disabled={isUploading}
            aria-label="Close upload dialog"
          >
            <X size={16} />
          </Button>
        </div>

        <div className="rp-modal-body rp-stack">
          {validationNotice && (
            <NoticeBanner
              tone="error"
              message={validationNotice}
              onDismiss={() => setValidationNotice(null)}
            />
          )}

          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
            style={{
              border: `2px dashed ${dragging ? "var(--accent)" : "var(--border-strong)"}`,
              background: dragging ? "var(--accent-tint)" : "var(--bg-subtle)",
              borderRadius: "var(--radius-md)",
              padding: "24px 18px",
              textAlign: "center",
            }}
          >
            <Upload size={22} style={{ color: "var(--accent)", marginBottom: 8 }} />
            <div style={{ fontWeight: 600 }}>Drop PDF files here, or browse from disk</div>
            <div style={{ fontSize: 12.5, color: "var(--text-muted)", margin: "4px 0 12px" }}>
              Supported format: .pdf · Maximum file size: 50 MB per file
            </div>
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,application/pdf"
              multiple
              style={{ display: "none" }}
              onChange={(e) => {
                if (e.target.files) addFiles(e.target.files);
                e.target.value = "";
              }}
            />
            <Button
              variant="secondary"
              size="sm"
              onClick={() => inputRef.current?.click()}
              disabled={isUploading}
            >
              Select PDF files
            </Button>
          </div>

          {queue.length > 0 && (
            <div className="rp-stack" style={{ gap: 8 }}>
              {queue.map((item) => (
                <div
                  key={item.localId}
                  style={{
                    border: "1px solid var(--border-subtle)",
                    borderRadius: "var(--radius-sm)",
                    padding: "10px 12px",
                    background: "var(--bg-surface)",
                  }}
                >
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 10,
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
                      <FileText size={16} style={{ color: "var(--text-secondary)", flexShrink: 0 }} />
                      <div style={{ minWidth: 0 }}>
                        <div
                          style={{
                            fontWeight: 500,
                            overflow: "hidden",
                            textOverflow: "ellipsis",
                            whiteSpace: "nowrap",
                          }}
                        >
                          {item.file.name}
                        </div>
                        <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                          {formatBytes(item.file.size)}
                        </div>
                      </div>
                    </div>

                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
                      {item.status === "pending" && (
                        <>
                          <span style={{ fontSize: 12, color: "var(--text-muted)" }}>Ready</span>
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={isUploading}
                            onClick={() =>
                              setQueue((prev) => prev.filter((q) => q.localId !== item.localId))
                            }
                            aria-label={`Remove ${item.file.name}`}
                          >
                            <Trash2 size={14} />
                          </Button>
                        </>
                      )}
                      {item.status === "uploading" && (
                        <span className="rp-mono" style={{ color: "var(--accent)" }}>
                          {item.progress}%
                        </span>
                      )}
                      {item.status === "done" && (
                        <span
                          style={{
                            display: "inline-flex",
                            alignItems: "center",
                            gap: 4,
                            color: "var(--success-text)",
                            fontSize: 12.5,
                            fontWeight: 600,
                          }}
                        >
                          <CheckCircle2 size={14} /> Queued
                        </span>
                      )}
                      {(item.status === "error" || item.status === "duplicate") && (
                        <span
                          style={{
                            display: "inline-flex",
                            alignItems: "center",
                            gap: 4,
                            color: "var(--danger-text)",
                            fontSize: 12.5,
                            fontWeight: 600,
                          }}
                        >
                          <AlertCircle size={14} />{" "}
                          {item.status === "duplicate" ? "Duplicate" : "Failed"}
                        </span>
                      )}
                    </div>
                  </div>

                  {item.status === "uploading" && (
                    <div
                      style={{
                        height: 4,
                        background: "var(--bg-subtle)",
                        borderRadius: 999,
                        marginTop: 8,
                        overflow: "hidden",
                      }}
                    >
                      <div
                        style={{
                          width: `${item.progress}%`,
                          height: "100%",
                          background: "var(--accent)",
                          transition: "width 0.15s ease",
                        }}
                      />
                    </div>
                  )}

                  {item.error && (
                    <div style={{ marginTop: 8, fontSize: 12.5, color: "var(--danger-text)" }}>
                      {item.error}
                    </div>
                  )}

                  {item.status === "duplicate" && item.duplicateExisting && (
                    <div style={{ display: "flex", gap: 8, marginTop: 8, flexWrap: "wrap" }}>
                      <a
                        href={getDocumentFileUrl(item.duplicateExisting.id)}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <Button variant="secondary" size="sm">
                          Open existing PDF
                        </Button>
                      </a>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={isUploading}
                        onClick={() => void uploadSingle(item, true)}
                      >
                        Upload duplicate copy anyway
                      </Button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rp-modal-footer">
          <Button variant="secondary" onClick={handleClose} disabled={isUploading}>
            {queue.some((q) => q.status === "done") && !hasPending ? "Done" : "Cancel"}
          </Button>
          <Button
            variant="primary"
            onClick={() => void handleStartUpload()}
            loading={isUploading}
            disabled={!hasPending}
          >
            <Upload size={14} />
            Upload {queue.filter((i) => i.status === "pending" || i.status === "error").length || ""}{" "}
            PDF(s)
          </Button>
        </div>
      </div>
    </div>
  );
}
