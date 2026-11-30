from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

MemberRole = Literal["owner", "researcher", "viewer"]
ManuscriptStatus = Literal["draft", "in_review", "ready_for_submission"]
SectionType = Literal[
    "abstract",
    "introduction",
    "related_work",
    "methods",
    "results",
    "discussion",
    "conclusion",
    "appendix",
    "custom",
]
FigureKind = Literal["figure", "table"]
ExportFormat = Literal["markdown", "latex", "bibtex", "html"]


class UserCreate(BaseModel):
    display_name: str = Field(min_length=1, max_length=160)
    email: str | None = Field(default=None, max_length=255)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    display_name: str
    email: str | None = None
    created_at: datetime
    updated_at: datetime


class UserListResponse(BaseModel):
    items: list[UserResponse]
    total: int


class ProjectMemberAdd(BaseModel):
    user_id: str
    role: MemberRole = "researcher"


class ProjectMemberUpdate(BaseModel):
    role: MemberRole


class ProjectMemberResponse(BaseModel):
    id: str
    project_id: str
    user_id: str
    display_name: str
    email: str | None = None
    role: MemberRole
    created_at: datetime


class ProjectMemberListResponse(BaseModel):
    items: list[ProjectMemberResponse]
    total: int


class ManuscriptSectionCreate(BaseModel):
    section_type: SectionType = "custom"
    title: str = Field(min_length=1, max_length=200)
    content: str = ""
    position: int | None = Field(default=None, ge=0)


class ManuscriptSectionUpdate(BaseModel):
    section_type: SectionType | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = None
    position: int | None = Field(default=None, ge=0)


class ManuscriptSectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    manuscript_id: str
    section_type: SectionType
    title: str
    content: str
    position: int
    updated_at: datetime


class ManuscriptFigureCreate(BaseModel):
    kind: FigureKind = "figure"
    label: str = Field(min_length=1, max_length=64)
    caption: str = Field(default="", max_length=3000)
    experiment_id: str | None = None
    dataset_id: str | None = None
    artifact_id: str | None = None
    content_markdown: str | None = None


class ManuscriptFigureResponse(BaseModel):
    id: str
    manuscript_id: str
    kind: FigureKind
    label: str
    caption: str
    experiment_id: str | None = None
    experiment_name: str | None = None
    dataset_id: str | None = None
    dataset_name: str | None = None
    artifact_id: str | None = None
    artifact_filename: str | None = None
    content_markdown: str | None = None
    position: int
    created_at: datetime


class ManuscriptRevisionCreate(BaseModel):
    label: str | None = Field(default=None, max_length=255)
    author_name: str = Field(default="Local Researcher", min_length=1, max_length=160)


class ManuscriptRevisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    manuscript_id: str
    version_number: int
    label: str | None = None
    author_name: str
    snapshot_json: dict[str, Any]
    created_at: datetime


class ResolvedReferenceItem(BaseModel):
    ref_number: int
    bibtex_key: str
    document_id: str
    title: str
    authors: list[str]
    publication_year: int | None = None
    cited_pages: list[int] = Field(default_factory=list)


class UnsupportedCitationItem(BaseModel):
    raw_token: str
    document_id: str
    section_id: str
    section_title: str
    reason: str


class CitationVerificationResponse(BaseModel):
    manuscript_id: str
    resolved_references: list[ResolvedReferenceItem]
    unsupported_citations: list[UnsupportedCitationItem]
    all_citations_valid: bool


class ManuscriptCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    target_venue: str | None = Field(default=None, max_length=200)
    include_starter_sections: bool = True


class ManuscriptUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    target_venue: str | None = Field(default=None, max_length=200)
    status: ManuscriptStatus | None = None


class ManuscriptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    title: str
    target_venue: str | None = None
    status: ManuscriptStatus
    section_count: int
    figure_count: int
    revision_count: int
    created_at: datetime
    updated_at: datetime


class ManuscriptDetailResponse(ManuscriptResponse):
    sections: list[ManuscriptSectionResponse]
    figures: list[ManuscriptFigureResponse]
    revisions: list[ManuscriptRevisionResponse]
    citation_audit: CitationVerificationResponse


class ManuscriptListResponse(BaseModel):
    items: list[ManuscriptResponse]
    total: int


class BackupSnapshotResponse(BaseModel):
    filename: str
    size_bytes: int
    created_at: datetime
    includes: list[str]


class BackupListResponse(BaseModel):
    items: list[BackupSnapshotResponse]
    total: int


class BackupRestoreRequest(BaseModel):
    confirm: bool = False


class BackupRestoreResponse(BaseModel):
    restored_from: str
    pre_restore_backup: str | None = None
    restored_folders: list[str]
    verified_projects: int
    verified_documents: int
