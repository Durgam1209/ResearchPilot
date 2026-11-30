import { X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useCreateProjectMutation } from "../../api/projects";
import type { ProjectCreateInput } from "../../api/types";
import { Button } from "../ui/Button";
import { ProjectForm } from "./ProjectForm";

interface CreateProjectDialogProps {
  open: boolean;
  onClose: () => void;
}

export function CreateProjectDialog({ open, onClose }: CreateProjectDialogProps) {
  const navigate = useNavigate();
  const createMutation = useCreateProjectMutation();

  if (!open) {
    return null;
  }

  const handleSubmit = async (values: ProjectCreateInput) => {
    const created = await createMutation.mutateAsync(values);
    onClose();
    navigate(`/projects/${created.id}`);
  };

  const errorMessage = createMutation.error ? createMutation.error.message : null;

  return (
    <div
      className="rp-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="create-project-dialog-title"
    >
      <div className="rp-modal">
        <div className="rp-modal-header">
          <div>
            <h2 id="create-project-dialog-title" className="rp-panel-title">
              Create research project
            </h2>
            <p style={{ fontSize: 12.5, color: "var(--text-muted)", marginTop: 2 }}>
              Define a dedicated workspace for your papers, evidence, and notes.
            </p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            onClick={onClose}
            disabled={createMutation.isPending}
            aria-label="Close create project dialog"
          >
            <X size={16} />
          </Button>
        </div>
        <div className="rp-modal-body">
          <ProjectForm
            submitLabel="Create project"
            submitting={createMutation.isPending}
            serverError={errorMessage}
            onCancel={onClose}
            onSubmit={handleSubmit}
          />
        </div>
      </div>
    </div>
  );
}
