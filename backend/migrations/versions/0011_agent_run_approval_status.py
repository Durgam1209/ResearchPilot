"""Allow waiting_for_approval status on agent_runs for human-in-the-loop checkpoints.

Revision ID: 0011_agent_run_approval_status
Revises: 0010_chunk_embeddings
Create Date: 2026-11-29 11:48:30.000000
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0011_agent_run_approval_status"
down_revision: str | Sequence[str] | None = "0010_chunk_embeddings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("agent_runs", schema=None) as batch_op:
        batch_op.drop_constraint("ck_agent_runs_status", type_="check")
        batch_op.create_check_constraint(
            "ck_agent_runs_status",
            sa.text(
                "status IN ('queued', 'running', 'waiting_for_approval', 'completed', 'failed', 'cancelled')"
            ),
        )


def downgrade() -> None:
    with op.batch_alter_table("agent_runs", schema=None) as batch_op:
        batch_op.drop_constraint("ck_agent_runs_status", type_="check")
        batch_op.create_check_constraint(
            "ck_agent_runs_status",
            sa.text("status IN ('queued', 'running', 'completed', 'failed', 'cancelled')"),
        )
