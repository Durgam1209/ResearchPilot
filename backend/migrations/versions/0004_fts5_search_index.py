"""Add SQLite FTS5 virtual index over document chunks

Revision ID: 0004_fts5_search_index
Revises: 0003_notes_and_highlights
Create Date: 2026-11-28 13:56:00.000000
"""
from collections.abc import Sequence
import json

from alembic import op
import sqlalchemy as sa

revision: str = "0004_fts5_search_index"
down_revision: str | Sequence[str] | None = "0003_notes_and_highlights"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS document_chunks_fts USING fts5(
            chunk_id UNINDEXED,
            document_id UNINDEXED,
            project_id UNINDEXED,
            content,
            document_title,
            authors,
            tokenize='unicode61'
        )
        """
    )

    # Backfill existing ready documents into the FTS5 index
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            """
            SELECT dc.id, dc.document_id, d.project_id, dc.content,
                   COALESCE(d.title, d.original_filename) AS document_title,
                   d.authors_json
            FROM document_chunks dc
            JOIN documents d ON d.id = dc.document_id
            WHERE d.extraction_status = 'ready'
            """
        )
    ).all()

    for chunk_id, document_id, project_id, content, document_title, authors_raw in rows:
        authors_list: list[str] = []
        if isinstance(authors_raw, str):
            try:
                parsed = json.loads(authors_raw)
                if isinstance(parsed, list):
                    authors_list = [str(a) for a in parsed]
            except json.JSONDecodeError:
                authors_list = []
        elif isinstance(authors_raw, list):
            authors_list = [str(a) for a in authors_raw]

        bind.execute(
            sa.text(
                """
                INSERT INTO document_chunks_fts
                    (chunk_id, document_id, project_id, content, document_title, authors)
                VALUES (:chunk_id, :document_id, :project_id, :content, :document_title, :authors)
                """
            ),
            {
                "chunk_id": chunk_id,
                "document_id": document_id,
                "project_id": project_id,
                "content": content,
                "document_title": document_title or "",
                "authors": ", ".join(authors_list),
            },
        )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS document_chunks_fts")
