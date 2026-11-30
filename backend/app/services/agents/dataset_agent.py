from app.services.agents.contracts import DatasetAdvisorOutput, DatasetProfileSummary
from app.services.agents.tools import ProjectAgentToolkit


class DatasetAgent:
    """Inspects project datasets using Release 3 profiling services for schema readiness and caveats."""

    agent_name = "dataset"

    def run(
        self,
        toolkit: ProjectAgentToolkit,
        *,
        dataset_ids: list[str] | None = None,
    ) -> DatasetAdvisorOutput:
        datasets = toolkit.list_project_datasets(dataset_ids or None)
        if not datasets:
            return DatasetAdvisorOutput(
                datasets=[],
                readiness_status="no_datasets",
                recommendations=[
                    "Upload at least one CSV, TSV, or JSON dataset to connect empirical evaluations."
                ],
                summary="No datasets are registered in this project yet.",
            )

        profiles: list[DatasetProfileSummary] = []
        recommendations: list[str] = []
        needs_attention = False

        for ds in datasets:
            missing_cells = sum(col.missing_count for col in ds.schema_columns)
            numeric_cols = [col.name for col in ds.schema_columns if col.inferred_type == "numeric"]
            issues: list[str] = []
            if ds.row_count == 0:
                issues.append("Dataset contains 0 rows.")
                needs_attention = True
            if missing_cells > 0:
                issues.append(f"Contains {missing_cells} missing cell(s) across columns.")
                needs_attention = True
            if not ds.license:
                issues.append("License metadata is missing.")
            if not numeric_cols:
                issues.append("No numeric columns detected for metric correlation.")

            profiles.append(
                DatasetProfileSummary(
                    dataset_id=ds.id,
                    name=ds.name,
                    file_format=ds.file_format,
                    row_count=ds.row_count,
                    column_count=ds.column_count,
                    missing_cells=missing_cells,
                    numeric_columns=numeric_cols,
                    issues=issues,
                )
            )
            if missing_cells > 0:
                recommendations.append(
                    f"Handle or impute {missing_cells} missing cell(s) in '{ds.name}' before training."
                )
            if not ds.license:
                recommendations.append(f"Document dataset license for '{ds.name}' prior to publication.")

        status = "needs_attention" if needs_attention else "ready"
        return DatasetAdvisorOutput(
            datasets=profiles,
            readiness_status=status,
            recommendations=recommendations[:6],
            summary=(
                f"Inspected {len(profiles)} dataset(s): "
                f"{sum(p.row_count for p in profiles)} total rows, readiness={status}."
            ),
        )
