import json
from typing import Any

from app.schemas.release3 import StatisticalAnalysisRequest
from app.services.agents.contracts import AnalysisAdvisorOutput, MetricAnalysisSummary
from app.services.agents.tools import ProjectAgentToolkit
from app.services.ai.base import AIProvider, AIProviderError
from app.services.experiments import run_statistical_analysis


class AnalysisAgent:
    """Computes deterministic Release 3 statistical summaries and optional LLM interpretation."""

    agent_name = "analysis"

    def run(
        self,
        toolkit: ProjectAgentToolkit,
        *,
        request_text: str,
        primary_metric: str | None = None,
        experiment_ids: list[str] | None = None,
        provider: AIProvider | None = None,
        model: str | None = None,
    ) -> AnalysisAdvisorOutput:
        summary_data = toolkit.get_project_results_summary(experiment_ids=experiment_ids or None)
        points = summary_data.points

        if not points:
            return AnalysisAdvisorOutput(
                primary_metric=primary_metric,
                available_metrics=summary_data.metric_names,
                metric_summaries=[],
                statistical_tests=[],
                key_observations=["No executed run metrics are available yet for statistical analysis."],
                limitations=[
                    "Statistical summaries require at least one executed run with numeric metrics."
                ],
                referenced_experiment_ids=[],
                summary="No executed metric points available yet.",
            )

        metrics_to_analyze = (
            [primary_metric]
            if primary_metric and primary_metric in summary_data.metric_names
            else summary_data.metric_names[:4]
        )
        chosen_primary = metrics_to_analyze[0] if metrics_to_analyze else primary_metric

        metric_summaries: list[MetricAnalysisSummary] = []
        stat_tests: list[dict[str, Any]] = []
        observations: list[str] = []
        limitations: list[str] = []
        referenced_exps: set[str] = set()

        for mname in metrics_to_analyze:
            m_points = [p for p in points if p.metric_name == mname]
            if not m_points:
                continue
            run_ids = list(dict.fromkeys(p.run_id for p in m_points))
            referenced_exps.update(p.experiment_id for p in m_points)
            desc = run_statistical_analysis(
                toolkit.db,
                toolkit.project_id,
                StatisticalAnalysisRequest(
                    test_type="descriptive",
                    metric_name=mname,
                    group_a_run_ids=run_ids,
                ),
            )
            stat_tests.append(desc.model_dump())

            # Group by experiment to find highest mean value observed
            by_exp: dict[str, tuple[str, list[float]]] = {}
            for pt in m_points:
                by_exp.setdefault(pt.experiment_id, (pt.experiment_name, []))[1].append(pt.metric_value)
            best_exp_id: str | None = None
            best_exp_name: str | None = None
            best_val: float | None = None
            for eid, (ename, vals) in by_exp.items():
                exp_mean = sum(vals) / len(vals)
                if best_val is None or exp_mean > best_val:
                    best_val = exp_mean
                    best_exp_id = eid
                    best_exp_name = ename

            stats = desc.statistics
            metric_summaries.append(
                MetricAnalysisSummary(
                    metric_name=mname,
                    experiment_count=len(by_exp),
                    run_count=len(run_ids),
                    mean=stats.get("mean"),
                    std=stats.get("std"),
                    ci_95_low=stats.get("ci_95_low"),
                    ci_95_high=stats.get("ci_95_high"),
                    best_experiment_id=best_exp_id,
                    best_experiment_name=best_exp_name,
                    best_value=round(best_val, 6) if best_val is not None else None,
                )
            )
            observations.append(desc.summary)
            limitations.extend(desc.warnings)

            # Run Welch's t-test if >=2 experiments each have >=2 runs on the primary metric
            if mname == chosen_primary and len(by_exp) >= 2:
                exp_groups = sorted(by_exp.items(), key=lambda kv: -len(kv[1][1]))
                exp_a_id, exp_b_id = exp_groups[0][0], exp_groups[1][0]
                runs_a = list(dict.fromkeys(p.run_id for p in m_points if p.experiment_id == exp_a_id))
                runs_b = list(dict.fromkeys(p.run_id for p in m_points if p.experiment_id == exp_b_id))
                if len(runs_a) >= 2 and len(runs_b) >= 2:
                    welch = run_statistical_analysis(
                        toolkit.db,
                        toolkit.project_id,
                        StatisticalAnalysisRequest(
                            test_type="welch_t",
                            metric_name=mname,
                            group_a_run_ids=runs_a,
                            group_b_run_ids=runs_b,
                        ),
                    )
                    stat_tests.append(welch.model_dump())
                    observations.append(welch.summary)
                    limitations.extend(welch.warnings)

        summary_text = f"Analyzed {len(metric_summaries)} metric(s) across {len(referenced_exps)} executed experiment(s)."
        if provider is not None and metric_summaries:
            try:
                parsed = provider.generate_structured(
                    (
                        f"Researcher request: {request_text}\n"
                        f"Observed deterministic metrics JSON: {json.dumps([m.model_dump() for m in metric_summaries])}\n"
                        "Write a concise 2-sentence interpretation using ONLY the observed numbers above. "
                        'Respond strictly as JSON: {"summary": string}.'
                    ),
                    system_prompt="You are ResearchPilot's Statistical Analysis Advisor. Never invent metrics.",
                    model=model,
                )
                if isinstance(parsed, dict) and isinstance(parsed.get("summary"), str) and parsed["summary"].strip():
                    summary_text = parsed["summary"].strip()
            except (AIProviderError, ValueError):
                pass

        return AnalysisAdvisorOutput(
            primary_metric=chosen_primary,
            available_metrics=summary_data.metric_names,
            metric_summaries=metric_summaries,
            statistical_tests=stat_tests,
            key_observations=observations,
            limitations=list(dict.fromkeys(limitations)),
            referenced_experiment_ids=sorted(referenced_exps),
            summary=summary_text,
        )
