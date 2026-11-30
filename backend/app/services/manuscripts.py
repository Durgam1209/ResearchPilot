from collections import OrderedDict
import html
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.base import utc_now
from app.models.document import Document
from app.models.manuscript_collaboration import (
    Manuscript,
    ManuscriptFigure,
    ManuscriptRevision,
    ManuscriptSection,
)
from app.models.research_studio import Dataset, Experiment, ExperimentArtifact
from app.schemas.release4 import (
    CitationVerificationResponse,
    ExportFormat,
    ManuscriptCreate,
    ManuscriptDetailResponse,
    ManuscriptFigureCreate,
    ManuscriptFigureResponse,
    ManuscriptResponse,
    ManuscriptRevisionCreate,
    ManuscriptRevisionResponse,
    ManuscriptSectionCreate,
    ManuscriptSectionResponse,
    ManuscriptSectionUpdate,
    ManuscriptUpdate,
    ResolvedReferenceItem,
    SectionType,
    UnsupportedCitationItem,
)
from app.services.projects import get_project_or_404
from app.services.storage import sanitize_filename

_CITE_PATTERN = re.compile(r"\[@cite:([A-Za-z0-9_-]+)(?:\|p\.(\d+))?\]")

_STARTER_SECTIONS: tuple[tuple[SectionType, str, str], ...] = (
    ("abstract", "Abstract", "Summarize the problem, approach, key findings, and significance."),
    ("introduction", "1. Introduction", "State the research motivation and guiding questions."),
    ("related_work", "2. Related Work", "Synthesize prior literature with verified library citations."),
    ("methods", "3. Methodology", "Describe datasets, models, protocols, and experimental setup."),
    ("results", "4. Results", "Present metrics, statistical analyses, and tables/figures."),
    ("discussion", "5. Discussion & Limitations", "Interpret findings, assumptions, and threats to validity."),
    ("conclusion", "6. Conclusion", "Summarize contributions and future directions."),
)


def get_manuscript_or_404(db: Session, manuscript_id: str) -> Manuscript:
    rec = db.get(Manuscript, manuscript_id)
    if rec is None:
        raise AppError("manuscript_not_found", f"Manuscript '{manuscript_id}' was not found.", 404)
    return rec


def _make_bibtex_key(doc: Document) -> str:
    authors = list(doc.authors_json or [])
    first = str(authors[0]).split()[-1] if authors else (doc.title or doc.original_filename).split()[0]
    cleaned = re.sub(r"[^A-Za-z0-9]", "", first).lower() or "ref"
    year = str(doc.publication_year) if doc.publication_year else "nd"
    return f"{cleaned}{year}_{doc.id[:6]}"


def verify_manuscript_citations(db: Session, manuscript: Manuscript) -> CitationVerificationResponse:
    sections = list(
        db.scalars(
            select(ManuscriptSection)
            .where(ManuscriptSection.manuscript_id == manuscript.id)
            .order_by(ManuscriptSection.position.asc(), ManuscriptSection.id.asc())
        )
    )
    docs = list(db.scalars(select(Document).where(Document.project_id == manuscript.project_id)))
    docs_by_id = {d.id: d for d in docs}

    seen_order: OrderedDict[str, list[int]] = OrderedDict()
    unsupported: list[UnsupportedCitationItem] = []

    for sec in sections:
        for match in _CITE_PATTERN.finditer(sec.content or ""):
            doc_id = match.group(1)
            page_str = match.group(2)
            doc = docs_by_id.get(doc_id)
            if doc is None:
                unsupported.append(
                    UnsupportedCitationItem(
                        raw_token=match.group(0),
                        document_id=doc_id,
                        section_id=sec.id,
                        section_title=sec.title,
                        reason="Referenced document does not exist in this project's literature library.",
                    )
                )
                continue
            pages = seen_order.setdefault(doc_id, [])
            if page_str is not None:
                page_num = int(page_str)
                if page_num not in pages:
                    pages.append(page_num)

    resolved: list[ResolvedReferenceItem] = []
    for idx, (doc_id, pages) in enumerate(seen_order.items(), start=1):
        doc = docs_by_id[doc_id]
        resolved.append(
            ResolvedReferenceItem(
                ref_number=idx,
                bibtex_key=_make_bibtex_key(doc),
                document_id=doc.id,
                title=doc.title or doc.original_filename,
                authors=[str(a) for a in (doc.authors_json or [])],
                publication_year=doc.publication_year,
                cited_pages=sorted(pages),
            )
        )

    return CitationVerificationResponse(
        manuscript_id=manuscript.id,
        resolved_references=resolved,
        unsupported_citations=unsupported,
        all_citations_valid=len(unsupported) == 0,
    )


def _serialize_figure(db: Session, fig: ManuscriptFigure) -> ManuscriptFigureResponse:
    exp = db.get(Experiment, fig.experiment_id) if fig.experiment_id else None
    ds = db.get(Dataset, fig.dataset_id) if fig.dataset_id else None
    art = db.get(ExperimentArtifact, fig.artifact_id) if fig.artifact_id else None
    return ManuscriptFigureResponse(
        id=fig.id,
        manuscript_id=fig.manuscript_id,
        kind=fig.kind,  # type: ignore[arg-type]
        label=fig.label,
        caption=fig.caption,
        experiment_id=fig.experiment_id,
        experiment_name=exp.name if exp else None,
        dataset_id=fig.dataset_id,
        dataset_name=ds.name if ds else None,
        artifact_id=fig.artifact_id,
        artifact_filename=art.filename if art else None,
        content_markdown=fig.content_markdown,
        position=fig.position,
        created_at=fig.created_at,
    )


def _serialize_manuscript_summary(db: Session, ms: Manuscript) -> ManuscriptResponse:
    sec_count = (
        db.scalar(
            select(func.count(ManuscriptSection.id)).where(
                ManuscriptSection.manuscript_id == ms.id
            )
        )
        or 0
    )
    fig_count = (
        db.scalar(
            select(func.count(ManuscriptFigure.id)).where(ManuscriptFigure.manuscript_id == ms.id)
        )
        or 0
    )
    rev_count = (
        db.scalar(
            select(func.count(ManuscriptRevision.id)).where(
                ManuscriptRevision.manuscript_id == ms.id
            )
        )
        or 0
    )
    return ManuscriptResponse(
        id=ms.id,
        project_id=ms.project_id,
        title=ms.title,
        target_venue=ms.target_venue,
        status=ms.status,  # type: ignore[arg-type]
        section_count=int(sec_count),
        figure_count=int(fig_count),
        revision_count=int(rev_count),
        created_at=ms.created_at,
        updated_at=ms.updated_at,
    )


def list_manuscripts(db: Session, project_id: str) -> list[ManuscriptResponse]:
    get_project_or_404(db, project_id)
    rows = list(
        db.scalars(
            select(Manuscript)
            .where(Manuscript.project_id == project_id)
            .order_by(Manuscript.updated_at.desc())
        )
    )
    return [_serialize_manuscript_summary(db, m) for m in rows]


def get_manuscript_detail(db: Session, manuscript_id: str) -> ManuscriptDetailResponse:
    ms = get_manuscript_or_404(db, manuscript_id)
    summary = _serialize_manuscript_summary(db, ms)
    sections = list(
        db.scalars(
            select(ManuscriptSection)
            .where(ManuscriptSection.manuscript_id == ms.id)
            .order_by(ManuscriptSection.position.asc(), ManuscriptSection.id.asc())
        )
    )
    figures = list(
        db.scalars(
            select(ManuscriptFigure)
            .where(ManuscriptFigure.manuscript_id == ms.id)
            .order_by(ManuscriptFigure.position.asc(), ManuscriptFigure.created_at.asc())
        )
    )
    revisions = list(
        db.scalars(
            select(ManuscriptRevision)
            .where(ManuscriptRevision.manuscript_id == ms.id)
            .order_by(ManuscriptRevision.version_number.desc())
        )
    )
    audit = verify_manuscript_citations(db, ms)
    return ManuscriptDetailResponse(
        **summary.model_dump(),
        sections=[ManuscriptSectionResponse.model_validate(s) for s in sections],
        figures=[_serialize_figure(db, f) for f in figures],
        revisions=[ManuscriptRevisionResponse.model_validate(r) for r in revisions],
        citation_audit=audit,
    )


def create_manuscript(
    db: Session, project_id: str, payload: ManuscriptCreate
) -> ManuscriptDetailResponse:
    get_project_or_404(db, project_id)
    now = utc_now()
    ms = Manuscript(
        project_id=project_id,
        title=payload.title.strip(),
        target_venue=(payload.target_venue or "").strip() or None,
        status="draft",
        created_at=now,
        updated_at=now,
    )
    db.add(ms)
    db.flush()

    if payload.include_starter_sections:
        for pos, (stype, stitle, scontent) in enumerate(_STARTER_SECTIONS):
            db.add(
                ManuscriptSection(
                    manuscript_id=ms.id,
                    section_type=stype,
                    title=stitle,
                    content=scontent,
                    position=pos,
                    updated_at=now,
                )
            )
    db.commit()
    db.refresh(ms)
    return get_manuscript_detail(db, ms.id)


def update_manuscript(
    db: Session, manuscript_id: str, payload: ManuscriptUpdate
) -> ManuscriptDetailResponse:
    ms = get_manuscript_or_404(db, manuscript_id)
    updates = payload.model_dump(exclude_unset=True)
    for key, val in updates.items():
        if key == "title":
            cleaned = (val or "").strip()
            if not cleaned:
                raise AppError("invalid_title", "Manuscript title cannot be empty.", 400)
            ms.title = cleaned
        elif key == "target_venue":
            ms.target_venue = (val or "").strip() or None
        else:
            setattr(ms, key, val)
    if updates:
        ms.updated_at = utc_now()
        db.commit()
    return get_manuscript_detail(db, ms.id)


def delete_manuscript(db: Session, manuscript_id: str) -> None:
    ms = get_manuscript_or_404(db, manuscript_id)
    db.delete(ms)
    db.commit()


def add_section(
    db: Session, manuscript_id: str, payload: ManuscriptSectionCreate
) -> ManuscriptDetailResponse:
    ms = get_manuscript_or_404(db, manuscript_id)
    max_pos = db.scalar(
        select(func.max(ManuscriptSection.position)).where(
            ManuscriptSection.manuscript_id == ms.id
        )
    )
    pos = payload.position if payload.position is not None else (int(max_pos) + 1 if max_pos is not None else 0)
    now = utc_now()
    db.add(
        ManuscriptSection(
            manuscript_id=ms.id,
            section_type=payload.section_type,
            title=payload.title.strip(),
            content=payload.content,
            position=pos,
            updated_at=now,
        )
    )
    ms.updated_at = now
    db.commit()
    return get_manuscript_detail(db, ms.id)


def update_section(
    db: Session, section_id: str, payload: ManuscriptSectionUpdate
) -> ManuscriptDetailResponse:
    sec = db.get(ManuscriptSection, section_id)
    if sec is None:
        raise AppError("section_not_found", f"Section '{section_id}' was not found.", 404)
    ms = get_manuscript_or_404(db, sec.manuscript_id)
    updates = payload.model_dump(exclude_unset=True)
    for key, val in updates.items():
        if key == "title":
            cleaned = (val or "").strip()
            if not cleaned:
                raise AppError("invalid_title", "Section title cannot be empty.", 400)
            sec.title = cleaned
        else:
            setattr(sec, key, val)
    if updates:
        now = utc_now()
        sec.updated_at = now
        ms.updated_at = now
        db.commit()
    return get_manuscript_detail(db, ms.id)


def delete_section(db: Session, section_id: str) -> ManuscriptDetailResponse:
    sec = db.get(ManuscriptSection, section_id)
    if sec is None:
        raise AppError("section_not_found", f"Section '{section_id}' was not found.", 404)
    ms = get_manuscript_or_404(db, sec.manuscript_id)
    db.delete(sec)
    ms.updated_at = utc_now()
    db.commit()
    return get_manuscript_detail(db, ms.id)


def add_figure(
    db: Session, manuscript_id: str, payload: ManuscriptFigureCreate
) -> ManuscriptDetailResponse:
    ms = get_manuscript_or_404(db, manuscript_id)
    if payload.experiment_id:
        exp = db.get(Experiment, payload.experiment_id)
        if exp is None or exp.project_id != ms.project_id:
            raise AppError("invalid_experiment", "Experiment must belong to the manuscript's project.", 400)
    if payload.dataset_id:
        ds = db.get(Dataset, payload.dataset_id)
        if ds is None or ds.project_id != ms.project_id:
            raise AppError("invalid_dataset", "Dataset must belong to the manuscript's project.", 400)
    if payload.artifact_id:
        art = db.get(ExperimentArtifact, payload.artifact_id)
        if art is None:
            raise AppError("invalid_artifact", "Referenced artifact was not found.", 400)

    max_pos = db.scalar(
        select(func.max(ManuscriptFigure.position)).where(ManuscriptFigure.manuscript_id == ms.id)
    )
    pos = int(max_pos) + 1 if max_pos is not None else 0
    now = utc_now()
    db.add(
        ManuscriptFigure(
            manuscript_id=ms.id,
            kind=payload.kind,
            label=payload.label.strip(),
            caption=payload.caption.strip(),
            experiment_id=payload.experiment_id,
            dataset_id=payload.dataset_id,
            artifact_id=payload.artifact_id,
            content_markdown=payload.content_markdown,
            position=pos,
            created_at=now,
        )
    )
    ms.updated_at = now
    db.commit()
    return get_manuscript_detail(db, ms.id)


def delete_figure(db: Session, figure_id: str) -> ManuscriptDetailResponse:
    fig = db.get(ManuscriptFigure, figure_id)
    if fig is None:
        raise AppError("figure_not_found", f"Figure/table '{figure_id}' was not found.", 404)
    ms = get_manuscript_or_404(db, fig.manuscript_id)
    db.delete(fig)
    ms.updated_at = utc_now()
    db.commit()
    return get_manuscript_detail(db, ms.id)


def _capture_snapshot(db: Session, ms: Manuscript) -> dict[str, Any]:
    sections = list(
        db.scalars(
            select(ManuscriptSection)
            .where(ManuscriptSection.manuscript_id == ms.id)
            .order_by(ManuscriptSection.position.asc(), ManuscriptSection.id.asc())
        )
    )
    figures = list(
        db.scalars(
            select(ManuscriptFigure)
            .where(ManuscriptFigure.manuscript_id == ms.id)
            .order_by(ManuscriptFigure.position.asc(), ManuscriptFigure.created_at.asc())
        )
    )
    return {
        "title": ms.title,
        "target_venue": ms.target_venue,
        "status": ms.status,
        "sections": [
            {
                "section_type": s.section_type,
                "title": s.title,
                "content": s.content,
                "position": s.position,
            }
            for s in sections
        ],
        "figures": [
            {
                "kind": f.kind,
                "label": f.label,
                "caption": f.caption,
                "experiment_id": f.experiment_id,
                "dataset_id": f.dataset_id,
                "artifact_id": f.artifact_id,
                "content_markdown": f.content_markdown,
                "position": f.position,
            }
            for f in figures
        ],
    }


def create_revision(
    db: Session, manuscript_id: str, payload: ManuscriptRevisionCreate
) -> ManuscriptDetailResponse:
    ms = get_manuscript_or_404(db, manuscript_id)
    max_ver = db.scalar(
        select(func.max(ManuscriptRevision.version_number)).where(
            ManuscriptRevision.manuscript_id == ms.id
        )
    )
    next_ver = int(max_ver or 0) + 1
    snapshot = _capture_snapshot(db, ms)
    db.add(
        ManuscriptRevision(
            manuscript_id=ms.id,
            version_number=next_ver,
            label=(payload.label or "").strip() or f"Snapshot v{next_ver}",
            author_name=payload.author_name.strip(),
            snapshot_json=snapshot,
            created_at=utc_now(),
        )
    )
    db.commit()
    return get_manuscript_detail(db, ms.id)


def restore_revision(db: Session, manuscript_id: str, revision_id: str) -> ManuscriptDetailResponse:
    ms = get_manuscript_or_404(db, manuscript_id)
    rev = db.get(ManuscriptRevision, revision_id)
    if rev is None or rev.manuscript_id != ms.id:
        raise AppError("revision_not_found", "Manuscript revision was not found.", 404)

    # Preserve current working draft as a backup snapshot before restoring.
    max_ver = db.scalar(
        select(func.max(ManuscriptRevision.version_number)).where(
            ManuscriptRevision.manuscript_id == ms.id
        )
    )
    next_ver = int(max_ver or 0) + 1
    now = utc_now()
    db.add(
        ManuscriptRevision(
            manuscript_id=ms.id,
            version_number=next_ver,
            label=f"Auto-backup before restoring v{rev.version_number}",
            author_name="System Restore",
            snapshot_json=_capture_snapshot(db, ms),
            created_at=now,
        )
    )

    snap = rev.snapshot_json or {}
    ms.title = str(snap.get("title") or ms.title)
    ms.target_venue = snap.get("target_venue")
    ms.updated_at = now

    for existing_sec in db.scalars(
        select(ManuscriptSection).where(ManuscriptSection.manuscript_id == ms.id)
    ):
        db.delete(existing_sec)
    db.flush()

    for pos, sec_data in enumerate(snap.get("sections") or []):
        db.add(
            ManuscriptSection(
                manuscript_id=ms.id,
                section_type=sec_data.get("section_type", "custom"),
                title=sec_data.get("title", f"Section {pos + 1}"),
                content=sec_data.get("content", ""),
                position=sec_data.get("position", pos),
                updated_at=now,
            )
        )

    db.commit()
    return get_manuscript_detail(db, ms.id)


def _format_bibtex_entry(ref: ResolvedReferenceItem) -> str:
    authors_str = " and ".join(ref.authors) if ref.authors else "Unknown"
    year_str = str(ref.publication_year) if ref.publication_year else "n.d."
    return (
        f"@article{{{ref.bibtex_key},\n"
        f"  title = {{{ref.title}}},\n"
        f"  author = {{{authors_str}}},\n"
        f"  year = {{{year_str}}},\n"
        f"  note = {{ResearchPilot Library ID: {ref.document_id}}}\n"
        f"}}"
    )


def export_manuscript(
    db: Session, manuscript_id: str, fmt: ExportFormat
) -> tuple[str, str, str]:
    """Render manuscript in requested format returning (filename, media_type, content)."""
    detail = get_manuscript_detail(db, manuscript_id)
    ref_by_doc = {r.document_id: r for r in detail.citation_audit.resolved_references}
    slug = sanitize_filename(detail.title.lower().replace(" ", "_"), fallback="manuscript")

    def _replace_cite_md(match: re.Match[str]) -> str:
        doc_id, page = match.group(1), match.group(2)
        ref = ref_by_doc.get(doc_id)
        if ref is None:
            return f"[UNSUPPORTED CITATION: {doc_id}]"
        return f"[{ref.ref_number}, p. {page}]" if page else f"[{ref.ref_number}]"

    def _replace_cite_tex(match: re.Match[str]) -> str:
        doc_id, page = match.group(1), match.group(2)
        ref = ref_by_doc.get(doc_id)
        if ref is None:
            return f"\\textbf{{[UNSUPPORTED: {doc_id}]}}"
        return f"\\cite[p.~{page}]{{{ref.bibtex_key}}}" if page else f"\\cite{{{ref.bibtex_key}}}"

    if fmt == "bibtex":
        bib = "\n\n".join(
            _format_bibtex_entry(r) for r in detail.citation_audit.resolved_references
        )
        return (
            f"{slug}.bib",
            "application/x-bibtex; charset=utf-8",
            bib or "% No verified citations in manuscript yet.\n",
        )

    if fmt == "markdown":
        lines = [f"# {detail.title}"]
        if detail.target_venue:
            lines.append(f"*Target venue: {detail.target_venue}*")
        lines.append("")
        for sec in detail.sections:
            lines.append(f"## {sec.title}")
            lines.append("")
            lines.append(_CITE_PATTERN.sub(_replace_cite_md, sec.content))
            lines.append("")

        if detail.figures:
            lines.append("## Figures & Tables")
            lines.append("")
            for fig in detail.figures:
                prov = []
                if fig.experiment_name:
                    prov.append(f"Experiment: {fig.experiment_name}")
                if fig.dataset_name:
                    prov.append(f"Dataset: {fig.dataset_name}")
                prov_str = f" ({'; '.join(prov)})" if prov else ""
                lines.append(f"**{fig.label}:** {fig.caption}{prov_str}")
                if fig.content_markdown:
                    lines.append("")
                    lines.append(fig.content_markdown)
                lines.append("")

        lines.append("## References")
        lines.append("")
        if detail.citation_audit.resolved_references:
            for ref in detail.citation_audit.resolved_references:
                authors = ", ".join(ref.authors) if ref.authors else "Unknown author"
                yr = f" ({ref.publication_year})" if ref.publication_year else ""
                lines.append(f"[{ref.ref_number}] {authors}{yr}. *{ref.title}*. [ID: {ref.document_id}]")
        else:
            lines.append("No verified library references cited.")

        if detail.citation_audit.unsupported_citations:
            lines.extend(["", "## Unsupported Citations Flagged", ""])
            for bad in detail.citation_audit.unsupported_citations:
                lines.append(f"- `{bad.raw_token}` in *{bad.section_title}*: {bad.reason}")

        return f"{slug}.md", "text/markdown; charset=utf-8", "\n".join(lines)

    if fmt == "latex":
        lines = [
            "\\documentclass{article}",
            "\\usepackage[utf8]{inputenc}",
            f"\\title{{{detail.title}}}",
            "\\begin{document}",
            "\\maketitle",
            "",
        ]
        for sec in detail.sections:
            if sec.section_type == "abstract":
                lines.extend(["\\begin{abstract}", _CITE_PATTERN.sub(_replace_cite_tex, sec.content), "\\end{abstract}", ""])
            else:
                lines.extend([f"\\section{{{sec.title}}}", _CITE_PATTERN.sub(_replace_cite_tex, sec.content), ""])

        for fig in detail.figures:
            env = "table" if fig.kind == "table" else "figure"
            lines.append(f"\\begin{{{env}}}[htbp]")
            lines.append("\\centering")
            if fig.content_markdown:
                lines.append(f"% Content: {fig.content_markdown.splitlines()[0]}")
            lines.append(f"\\caption{{{fig.label}: {fig.caption}}}")
            lines.append(f"\\end{{{env}}}")
            lines.append("")

        lines.append("\\begin{thebibliography}{99}")
        for ref in detail.citation_audit.resolved_references:
            authors = ", ".join(ref.authors) if ref.authors else "Unknown"
            yr = str(ref.publication_year) if ref.publication_year else "n.d."
            lines.append(f"\\bibitem{{{ref.bibtex_key}}} {authors} ({yr}). {ref.title}.")
        lines.extend(["\\end{thebibliography}", "\\end{document}"])
        return f"{slug}.tex", "application/x-tex; charset=utf-8", "\n".join(lines)

    # html
    sec_html = "\n".join(
        f"<section><h2>{html.escape(sec.title)}</h2><p>{html.escape(_CITE_PATTERN.sub(_replace_cite_md, sec.content)).replace(chr(10), '<br/>')}</p></section>"
        for sec in detail.sections
    )
    refs_html = "".join(
        f"<li>{html.escape(', '.join(r.authors) or 'Unknown')} ({r.publication_year or 'n.d.'}). <em>{html.escape(r.title)}</em></li>"
        for r in detail.citation_audit.resolved_references
    )
    doc_html = (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(detail.title)}</title>"
        "<style>body{font-family:Georgia,serif;max-width:760px;margin:40px auto;line-height:1.6;color:#222;padding:0 20px;}"
        "h1,h2{color:#1a3d34;}section{margin-bottom:24px;}</style></head>"
        f"<body><h1>{html.escape(detail.title)}</h1>"
        f"{f'<p><em>Target venue: {html.escape(detail.target_venue)}</em></p>' if detail.target_venue else ''}"
        f"{sec_html}<h2>References</h2><ol>{refs_html or '<li>None</li>'}</ol></body></html>"
    )
    return f"{slug}.html", "text/html; charset=utf-8", doc_html
