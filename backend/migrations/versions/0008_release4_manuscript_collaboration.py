"""Add Release 4 manuscript editor, figures, revisions, and team collaboration tables

Revision ID: 0008_release4_manuscript_collaboration
Revises: 0007_release3_research_studio
Create Date: 2026-11-29 10:54:00.000000
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0008_release4_manuscript_collaboration"
down_revision: str | Sequence[str] | None = "0007_release3_research_studio"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )

    op.create_table(
        "project_members",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("role", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('owner', 'researcher', 'viewer')", name="ck_project_members_role"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "user_id", name="uq_project_members_project_user"),
    )
    op.create_index("ix_project_members_project_id", "project_members", ["project_id"], unique=False)

    op.create_table(
        "manuscripts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("target_venue", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'in_review', 'ready_for_submission')",
            name="ck_manuscripts_status",
        ),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_manuscripts_project_updated", "manuscripts", ["project_id", "updated_at"], unique=False)

    op.create_table(
        "manuscript_sections",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("manuscript_id", sa.String(length=36), nullable=False),
        sa.Column("section_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "section_type IN ('abstract', 'introduction', 'related_work', 'methods', 'results', 'discussion', 'conclusion', 'appendix', 'custom')",
            name="ck_manuscript_sections_type",
        ),
        sa.ForeignKeyConstraint(["manuscript_id"], ["manuscripts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_manuscript_sections_manuscript_pos", "manuscript_sections", ["manuscript_id", "position"], unique=False)

    op.create_table(
        "manuscript_revisions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("manuscript_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=255), nullable=True),
        sa.Column("author_name", sa.String(length=160), nullable=False),
        sa.Column("snapshot_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["manuscript_id"], ["manuscripts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("manuscript_id", "version_number", name="uq_manuscript_revisions_version"),
    )
    op.create_index("ix_manuscript_revisions_manuscript_created", "manuscript_revisions", ["manuscript_id", "created_at"], unique=False)

    op.create_table(
        "manuscript_figures",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("manuscript_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("label", sa.String(length=64), nullable=False),
        sa.Column("caption", sa.Text(), nullable=False),
        sa.Column("experiment_id", sa.String(length=36), nullable=True),
        sa.Column("dataset_id", sa.String(length=36), nullable=True),
        sa.Column("artifact_id", sa.String(length=36), nullable=True),
        sa.Column("content_markdown", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('figure', 'table')", name="ck_manuscript_figures_kind"),
        sa.ForeignKeyConstraint(["artifact_id"], ["experiment_artifacts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["experiment_id"], ["experiments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["manuscript_id"], ["manuscripts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_manuscript_figures_manuscript_pos", "manuscript_figures", ["manuscript_id", "position"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_manuscript_figures_manuscript_pos", table_name="manuscript_figures")
    op.drop_table("manuscript_figures")
    op.drop_index("ix_manuscript_revisions_manuscript_created", table_name="manuscript_revisions")
    op.drop_table("manuscript_revisions")
    op.drop_index("ix_manuscript_sections_manuscript_pos", table_name="manuscript_sections")
    op.drop_table("manuscript_sections")
    op.drop_index("ix_manuscripts_project_updated", table_name="manuscripts")
    op.drop_table("manuscripts")
    op.drop_index("ix_project_members_project_id", table_name="project_members")
    op.drop_table("project_members")
    op.drop_table("users")
