"""Add notes and highlights tables

Revision ID: 0003_notes_and_highlights
Revises: 0002_documents_and_extraction
Create Date: 2026-11-28 13:41:00.000000
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0003_notes_and_highlights"
down_revision: str | Sequence[str] | None = "0002_documents_and_extraction"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("project_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=True),
        sa.Column("page_index", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notes_document_id", "notes", ["document_id"], unique=False)
    op.create_index("ix_notes_project_id", "notes", ["project_id"], unique=False)

    op.create_table(
        "highlights",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("page_index", sa.Integer(), nullable=False),
        sa.Column("selected_text", sa.Text(), nullable=False),
        sa.Column("start_offset", sa.Integer(), nullable=True),
        sa.Column("end_offset", sa.Integer(), nullable=True),
        sa.Column("color", sa.String(length=24), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "color IN ('amber', 'blue', 'green', 'pink')",
            name="ck_highlights_color",
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_highlights_document_page",
        "highlights",
        ["document_id", "page_index"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_highlights_document_page", table_name="highlights")
    op.drop_table("highlights")
    op.drop_index("ix_notes_project_id", table_name="notes")
    op.drop_index("ix_notes_document_id", table_name="notes")
    op.drop_table("notes")
