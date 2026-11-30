import { ArrowLeft } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { useCreateProjectMutation } from "../api/projects";
import type { ProjectCreateInput } from "../api/types";
import { ProjectForm } from "../components/projects/ProjectForm";
import { Panel } from "../components/ui/Panel";

export function CreateProjectPage() {
  const navigate = useNavigate();
  const createMutation = useCreateProjectMutation();

  const handleSubmit = async (values: ProjectCreateInput) => {
    const created = await createMutation.mutateAsync(values);
    navigate(`/projects/${created.id}`);
  };

  return (
    <div className="rp-stack" style={{ maxWidth: 680 }}>
      <div>
        <Link
          to="/projects"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 6,
            fontSize: 13,
            color: "var(--text-secondary)",
            marginBottom: 10,
          }}
        >
          <ArrowLeft size={14} /> Back to projects
        </Link>
        <h1 className="rp-page-title">Create Research Project</h1>
        <p className="rp-page-subtitle">
          Establish your project title, research objective, and guiding questions.
        </p>
      </div>

      <Panel>
        <ProjectForm
          submitLabel="Create project"
          submitting={createMutation.isPending}
          serverError={createMutation.error?.message ?? null}
          onCancel={() => navigate("/projects")}
          onSubmit={handleSubmit}
        />
      </Panel>
    </div>
  );
}
