from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, new_uuid, utc_now


class User(Base):
    """Local or LAN workspace user identity with optional credentials and preferences."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    preferences_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class UserSession(Base):
    """Persistent bearer session token (stored as SHA-256 hash)."""

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    __table_args__ = (Index("ix_user_sessions_user_id", "user_id"),)


class ProjectMember(Base):
    """Role-based project membership linking users to shared research projects."""

    __tablename__ = "project_members"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="researcher")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_project_members_project_user"),
        CheckConstraint(
            "role IN ('owner', 'researcher', 'viewer')",
            name="ck_project_members_role",
        ),
        Index("ix_project_members_project_id", "project_id"),
    )


class Manuscript(Base):
    """Research manuscript scoped to a project."""

    __tablename__ = "manuscripts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    target_venue: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'in_review', 'ready_for_submission')",
            name="ck_manuscripts_status",
        ),
        Index("ix_manuscripts_project_updated", "project_id", "updated_at"),
    )


class ManuscriptSection(Base):
    """Ordered manuscript section containing Markdown + inline verified citation tokens."""

    __tablename__ = "manuscript_sections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    manuscript_id: Mapped[str] = mapped_column(
        ForeignKey("manuscripts.id", ondelete="CASCADE"), nullable=False
    )
    section_type: Mapped[str] = mapped_column(String(32), nullable=False, default="custom")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "section_type IN ('abstract', 'introduction', 'related_work', 'methods', 'results', 'discussion', 'conclusion', 'appendix', 'custom')",
            name="ck_manuscript_sections_type",
        ),
        Index("ix_manuscript_sections_manuscript_pos", "manuscript_id", "position"),
    )


class ManuscriptRevision(Base):
    """Immutable snapshot revision history for a manuscript."""

    __tablename__ = "manuscript_revisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    manuscript_id: Mapped[str] = mapped_column(
        ForeignKey("manuscripts.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str | None] = mapped_column(String(255), nullable=True)
    author_name: Mapped[str] = mapped_column(String(160), nullable=False, default="Local Researcher")
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("manuscript_id", "version_number", name="uq_manuscript_revisions_version"),
        Index("ix_manuscript_revisions_manuscript_created", "manuscript_id", "created_at"),
    )


class ManuscriptFigure(Base):
    """Figure or table attached to a manuscript with optional experiment/dataset provenance."""

    __tablename__ = "manuscript_figures"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    manuscript_id: Mapped[str] = mapped_column(
        ForeignKey("manuscripts.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="figure")
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    caption: Mapped[str] = mapped_column(Text, nullable=False, default="")
    experiment_id: Mapped[str | None] = mapped_column(
        ForeignKey("experiments.id", ondelete="SET NULL"), nullable=True
    )
    dataset_id: Mapped[str | None] = mapped_column(
        ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True
    )
    artifact_id: Mapped[str | None] = mapped_column(
        ForeignKey("experiment_artifacts.id", ondelete="SET NULL"), nullable=True
    )
    content_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    __table_args__ = (
        CheckConstraint("kind IN ('figure', 'table')", name="ck_manuscript_figures_kind"),
        Index("ix_manuscript_figures_manuscript_pos", "manuscript_id", "position"),
    )
