"""Allow studio_advisory workflow and dataset/experiment/analysis advisor agent names.

Revision ID: 0012_studio_advisor_agents
Revises: 0011_agent_run_approval_status
Create Date: 2026-11-29 13:50:00.000000
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0012_studio_advisor_agents"
down_revision: str | Sequence[str] | None = "0011_agent_run_approval_status"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("agent_runs", schema=None) as batch_op:
        batch_op.drop_constraint("ck_agent_runs_workflow_type", type_="check")
        batch_op.create_check_constraint(
            "ck_agent_runs_workflow_type",
            sa.text(
                "workflow_type IN ('single_paper_qa', 'multi_paper_synthesis', 'paper_comparison', 'research_gap_discovery', 'literature_review_draft', 'studio_advisory')"
            ),
        )

    with op.batch_alter_table("agent_tasks", schema=None) as batch_op:
        batch_op.drop_constraint("ck_agent_tasks_agent_name", type_="check")
        batch_op.create_check_constraint(
            "ck_agent_tasks_agent_name",
            sa.text(
                "agent_name IN ('literature_discovery', 'paper_analyst', 'comparison', 'research_gap', 'reviewer', 'writing', 'dataset', 'experiment', 'analysis')"
            ),
        )


def downgrade() -> None:
    with op.batch_alter_table("agent_tasks", schema=None) as batch_op:
        batch_op.drop_constraint("ck_agent_tasks_agent_name", type_="check")
        batch_op.create_check_constraint(
            "ck_agent_tasks_agent_name",
            sa.text(
                "agent_name IN ('literature_discovery', 'paper_analyst', 'comparison', 'research_gap', 'reviewer', 'writing')"
            ),
        )

    with op.batch_alter_table("agent_runs", schema=None) as batch_op:
        batch_op.drop_constraint("ck_agent_runs_workflow_type", type_="check")
        batch_op.create_check_constraint(
            "ck_agent_runs_workflow_type",
            sa.text(
                "workflow_type IN ('single_paper_qa', 'multi_paper_synthesis', 'paper_comparison', 'research_gap_discovery', 'literature_review_draft')"
            ),
        )
