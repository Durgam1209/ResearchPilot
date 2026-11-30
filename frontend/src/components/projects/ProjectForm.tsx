import { useState, type FormEvent } from "react";
import { Plus, Trash2 } from "lucide-react";
import type { ProjectCreateInput } from "../../api/types";
import { Button } from "../ui/Button";
import { NoticeBanner } from "../ui/StateBlock";

interface ProjectFormProps {
  initialValues?: {
    name: string;
    description: string;
    research_objective: string;
    research_questions: string[];
  };
  submitLabel: string;
  submitting?: boolean;
  serverError?: string | null;
  onCancel?: () => void;
  onSubmit: (values: ProjectCreateInput) => Promise<void> | void;
}

export function ProjectForm({
  initialValues,
  submitLabel,
  submitting = false,
  serverError = null,
  onCancel,
  onSubmit,
}: ProjectFormProps) {
  const [name, setName] = useState(initialValues?.name ?? "");
  const [description, setDescription] = useState(initialValues?.description ?? "");
  const [objective, setObjective] = useState(initialValues?.research_objective ?? "");
  const [questions, setQuestions] = useState<string[]>(
    initialValues?.research_questions?.length ? initialValues.research_questions : []
  );
  const [questionDraft, setQuestionDraft] = useState("");
  const [nameError, setNameError] = useState<string | null>(null);

  const addQuestion = () => {
    const trimmed = questionDraft.trim();
    if (!trimmed) {
      return;
    }
    setQuestions((prev) => [...prev, trimmed]);
    setQuestionDraft("");
  };

  const removeQuestion = (index: number) => {
    setQuestions((prev) => prev.filter((_, idx) => idx !== index));
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) {
      return;
    }
    const trimmedName = name.trim();
    if (!trimmedName) {
      setNameError("Project name is required.");
      return;
    }
    setNameError(null);
    const pendingQuestions = questionDraft.trim()
      ? [...questions, questionDraft.trim()]
      : questions;

    await onSubmit({
      name: trimmedName,
      description: description.trim() || null,
      research_objective: objective.trim() || null,
      research_questions: pendingQuestions,
    });
  };

  return (
    <form onSubmit={handleSubmit} className="rp-stack" noValidate>
      {serverError && <NoticeBanner tone="error" message={serverError} />}

      <div className="rp-field">
        <label htmlFor="project-name" className="rp-label">
          Project name
          <span className="rp-label-required">*</span>
        </label>
        <input
          id="project-name"
          name="name"
          type="text"
          className="rp-input"
          placeholder="e.g., Sparse Autoencoders for Circuit Discovery"
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            if (nameError && e.target.value.trim()) {
              setNameError(null);
            }
          }}
          maxLength={200}
          required
          autoFocus
        />
        {nameError ? (
          <span className="rp-field-error">{nameError}</span>
        ) : (
          <span className="rp-field-hint">
            All papers, extracted evidence, notes, and future experiments are scoped to this project.
          </span>
        )}
      </div>

      <div className="rp-field">
        <label htmlFor="project-description" className="rp-label">
          Description
        </label>
        <textarea
          id="project-description"
          name="description"
          className="rp-textarea"
          placeholder="Brief overview of the topic, scope, or corpus you are investigating..."
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          rows={3}
          maxLength={4000}
        />
      </div>

      <div className="rp-field">
        <label htmlFor="project-objective" className="rp-label">
          Research objective
        </label>
        <textarea
          id="project-objective"
          name="research_objective"
          className="rp-textarea"
          placeholder="What core goal or thesis is this project trying to establish or evaluate?"
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          rows={3}
          maxLength={4000}
        />
      </div>

      <div className="rp-field">
        <label htmlFor="project-question-draft" className="rp-label">
          Research questions (optional)
        </label>
        <div style={{ display: "flex", gap: 8 }}>
          <input
            id="project-question-draft"
            type="text"
            className="rp-input"
            placeholder="Add a research question and press Add"
            value={questionDraft}
            onChange={(e) => setQuestionDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                addQuestion();
              }
            }}
          />
          <Button type="button" variant="secondary" onClick={addQuestion} disabled={!questionDraft.trim()}>
            <Plus size={14} />
            Add
          </Button>
        </div>

        {questions.length > 0 && (
          <ul
            style={{
              listStyle: "none",
              padding: 0,
              margin: "6px 0 0",
              display: "flex",
              flexDirection: "column",
              gap: 6,
            }}
          >
            {questions.map((question, idx) => (
              <li
                key={`${idx}-${question.slice(0, 16)}`}
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 10,
                  padding: "7px 10px",
                  borderRadius: "var(--radius-sm)",
                  background: "var(--bg-subtle)",
                  border: "1px solid var(--border-subtle)",
                  fontSize: 13,
                }}
              >
                <span>{question}</span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => removeQuestion(idx)}
                  aria-label={`Remove research question ${idx + 1}`}
                >
                  <Trash2 size={14} />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, paddingTop: 6 }}>
        {onCancel && (
          <Button type="button" variant="secondary" onClick={onCancel} disabled={submitting}>
            Cancel
          </Button>
        )}
        <Button type="submit" variant="primary" loading={submitting}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}
