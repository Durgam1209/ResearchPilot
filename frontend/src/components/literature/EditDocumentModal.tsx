import { useState, type FormEvent } from "react";
import { X } from "lucide-react";
import { useUpdateDocumentMutation } from "../../api/documents";
import type { DocumentItem, ReadingStatus } from "../../api/types";
import { Button } from "../ui/Button";
import { NoticeBanner } from "../ui/StateBlock";

export function EditDocumentModal({
  documentItem,
  projectId,
  onClose,
}: {
  documentItem: DocumentItem | null;
  projectId: string;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(documentItem?.title ?? "");
  const [authorsText, setAuthorsText] = useState(documentItem?.authors.join("; ") ?? "");
  const [yearText, setYearText] = useState(
    documentItem?.publication_year ? String(documentItem.publication_year) : ""
  );
  const [readingStatus, setReadingStatus] = useState<ReadingStatus>(
    documentItem?.reading_status ?? "unread"
  );
  const [tagsText, setTagsText] = useState(documentItem?.tags.join(", ") ?? "");

  const updateMutation = useUpdateDocumentMutation(projectId);

  if (!documentItem) {
    return null;
  }

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    const parsedYear = yearText.trim() ? Number(yearText.trim()) : null;
    await updateMutation.mutateAsync({
      documentId: documentItem.id,
      payload: {
        title: title.trim() || null,
        authors: authorsText
          .split(";")
          .map((s) => s.trim())
          .filter(Boolean),
        publication_year: parsedYear && !Number.isNaN(parsedYear) ? parsedYear : null,
        reading_status: readingStatus,
        tags: tagsText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      },
    });
    onClose();
  };

  return (
    <div
      className="rp-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="edit-doc-title"
    >
      <div className="rp-modal" style={{ maxWidth: 520 }}>
        <div className="rp-modal-header">
          <h2 id="edit-doc-title" className="rp-panel-title">
            Edit paper metadata
          </h2>
          <Button variant="ghost" size="sm" onClick={onClose} aria-label="Close metadata editor">
            <X size={16} />
          </Button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="rp-modal-body rp-stack">
            {updateMutation.error && (
              <NoticeBanner tone="error" message={updateMutation.error.message} />
            )}

            <div className="rp-field">
              <label htmlFor="doc-title-input" className="rp-label">
                Title
              </label>
              <input
                id="doc-title-input"
                className="rp-input"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder={documentItem.original_filename}
              />
            </div>

            <div className="rp-field">
              <label htmlFor="doc-authors-input" className="rp-label">
                Authors (semicolon-separated)
              </label>
              <input
                id="doc-authors-input"
                className="rp-input"
                value={authorsText}
                onChange={(e) => setAuthorsText(e.target.value)}
                placeholder="Jane Doe; John Smith"
              />
            </div>

            <div className="rp-grid-2">
              <div className="rp-field">
                <label htmlFor="doc-year-input" className="rp-label">
                  Publication year
                </label>
                <input
                  id="doc-year-input"
                  type="number"
                  min={1400}
                  max={2100}
                  className="rp-input"
                  value={yearText}
                  onChange={(e) => setYearText(e.target.value)}
                />
              </div>

              <div className="rp-field">
                <label htmlFor="doc-reading-select" className="rp-label">
                  Reading status
                </label>
                <select
                  id="doc-reading-select"
                  className="rp-select"
                  value={readingStatus}
                  onChange={(e) => setReadingStatus(e.target.value as ReadingStatus)}
                >
                  <option value="unread">Unread</option>
                  <option value="reading">Reading</option>
                  <option value="read">Read</option>
                </select>
              </div>
            </div>

            <div className="rp-field">
              <label htmlFor="doc-tags-input" className="rp-label">
                Tags (comma-separated)
              </label>
              <input
                id="doc-tags-input"
                className="rp-input"
                value={tagsText}
                onChange={(e) => setTagsText(e.target.value)}
                placeholder="mechanistic-interpretability, baseline"
              />
            </div>
          </div>

          <div className="rp-modal-footer">
            <Button variant="secondary" onClick={onClose} disabled={updateMutation.isPending}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" loading={updateMutation.isPending}>
              Save metadata
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
