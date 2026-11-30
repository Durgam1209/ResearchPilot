from app.services.agents.contracts import ExperimentAdvisorOutput, ExperimentAssessment
from app.services.agents.tools import ProjectAgentToolkit


class ExperimentAgent:
    """Reviews Release 3 planned and executed experiments for reproducibility and execution status."""

    agent_name = "experiment"

    def run(
        self,
        toolkit: ProjectAgentToolkit,
        *,
        experiment_ids: list[str] | None = None,
    ) -> ExperimentAdvisorOutput:
        experiments = toolkit.list_project_experiments(experiment_ids or None)
        if not experiments:
            return ExperimentAdvisorOutput(
                experiments=[],
                planned_only_count=0,
                executed_count=0,
                recommendations=[
                    "Create an experiment plan and link a target dataset to track runs and metrics."
                ],
                summary="No experiments recorded in this project yet.",
            )

        assessments: list[ExperimentAssessment] = []
        recommendations: list[str] = []
        planned_only = 0
        executed = 0

        for exp in experiments:
            issues: list[str] = []
            is_planned_only = not exp.has_executed_runs or exp.run_count == 0
            if is_planned_only:
                planned_only += 1
                issues.append("Planned only · Not yet executed (0 runs).")
                recommendations.append(
                    f"Execute external runs and log metrics for planned experiment '{exp.name}'."
                )
            else:
                executed += 1

            if not exp.dataset_id:
                issues.append("No dataset linked to this experiment.")
                recommendations.append(f"Link a dataset to '{exp.name}' for complete provenance.")
            if not exp.hypothesis:
                issues.append("No explicit hypothesis recorded.")
            if exp.has_executed_runs and not exp.code_version:
                issues.append("Executed runs lack a recorded code_version / commit.")

            assessments.append(
                ExperimentAssessment(
                    experiment_id=exp.id,
                    name=exp.name,
                    status=exp.status,
                    run_count=exp.run_count,
                    planned_not_executed=is_planned_only,
                    dataset_id=exp.dataset_id,
                    issues=issues,
                )
            )

        return ExperimentAdvisorOutput(
            experiments=assessments,
            planned_only_count=planned_only,
            executed_count=executed,
            recommendations=list(dict.fromkeys(recommendations))[:6],
            summary=(
                f"Audited {len(assessments)} experiment(s): "
                f"{executed} with executed runs, {planned_only} planned-only (0 runs)."
            ),
        )
