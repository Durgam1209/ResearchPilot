# ResearchPilot — Screen Specifications

**Version:** 2.0  
**Design direction:** Professional, calm, research-focused, information-dense but readable.

## 1. Global design system

### Application shell

- Persistent left sidebar (`AppShell`).
- Main content area.
- Optional contextual right panels (PDF Reader, Research Intelligence, Manuscript Studio).
- Consistent top navigation and breadcrumbs.
- Active project switcher dropdown & New Project modal.
- Backend connectivity status pill linking to Settings.

### Visual direction

- Neutral warm-ivory surfaces with dark-teal accent (`--accent`).
- Clear typography hierarchy (`Source Serif` / `Inter` / monospace metadata).
- Structured evidence & citation badges, never decorative widgets.

### Navigation behavior

The global sidebar contains:
- Home (`/`)
- Projects (`/projects`)
- Settings (`/settings`)

Within an active project (`/projects/:projectId`), the sidebar displays:
- Overview (`/projects/:projectId`)
- Literature (`/projects/:projectId/literature`)
- Intelligence (`/projects/:projectId/intelligence`)
- Datasets (`/projects/:projectId/datasets`)
- Experiments (`/projects/:projectId/experiments`)
- Results (`/projects/:projectId/results`)
- Manuscript (`/projects/:projectId/manuscript`)

The active project name and breadcrumbs are always visible in the shell.

## 2. Screen: Home

### Purpose
Provide a clear starting point and resume previous research.

### Layout
- Welcome/header area.
- Create project action.
- Recent projects.
- Recently opened papers.
- Recent activity.
- Processing jobs requiring attention.

### Interactions
- Open project.
- Create project.
- Resume last opened paper.
- View failed processing jobs.

### Empty state
Explain how to create the first project. Do not populate the interface with fabricated activity.

## 3. Screen: Create project

### Fields
- Project name (required).
- Description.
- Research objective.
- Research questions (optional).
- Optional tags.

### Actions
- Create project.
- Cancel.

### Validation
- Project name cannot be blank.
- Display useful validation messages.
- Avoid duplicate creation on repeated submission.

On success, navigate to the project overview.

## 4. Screen: Project overview

### Purpose
Give users a concise understanding of the project.

### Layout
- Project title and description.
- Research objective.
- Research questions.
- Literature count.
- Recent papers.
- Recent conversations.
- Recent experiments (when available).
- Project activity.
- Quick actions.

### Quick actions
- Upload papers.
- Search literature.
- Ask a research question.
- Add dataset.

Show meaningful empty states when no resources exist.

## 5. Screen: Literature library

### Purpose
Manage research papers and find relevant content.

### Layout
Header:
- Project breadcrumb.
- "Literature Library" heading.
- Upload papers button.

Toolbar:
- Search input.
- Status filter.
- Year filter (when metadata is available).
- Sort selector.
- List/grid toggle.

Main content:
- Paper rows or cards.
- Processing status.
- Metadata.
- Reading status.
- Context menu.

### Paper row information
- Title.
- Authors, if extracted.
- Year, if extracted.
- Page count.
- File size.
- Processing status.
- Last opened.
- Reading status.

### Row interactions
- Open reader.
- View processing details.
- Retry extraction or trigger `Run OCR` when scanned/low-text pages are detected (`POST /api/documents/{id}/ocr`).
- Edit metadata.
- Add tags.
- Remove paper with confirmation.

### Search results
When the user searches content, provide an explicit way to switch between:
- Papers matching metadata.
- Passages matching document content (`Hybrid (FTS5 + Semantic)` via `nomic-embed-text` RRF fusion or `Lexical (FTS5 only)`), with `Hybrid match` / `Semantic match` / `Lexical match` source badges and an `Index embeddings` rebuild action.

## 6. Screen: Upload papers

### Purpose
Make document ingestion predictable.

### Layout
- Drag-and-drop region.
- Browse files button.
- Supported format and file size information.
- Selected file list.
- Validation results.
- Upload action.

### Behavior
- Display each selected file.
- Allow removing a file before submission.
- Show upload progress per file.
- Prevent unsupported files from being submitted.
- Report partial success accurately.

After upload, show the resulting documents in the library.

## 7. Screen: Paper reader

### Purpose
Make the original paper and extracted evidence accessible together.

### Layout
Three functional areas:

**Left panel**
- Document navigation.
- Page thumbnails.
- Outline/bookmarks when available.

**Center panel**
- Original PDF renderer.
- Page controls.
- Zoom.
- Page navigation.
- Download original file.

**Right panel**
- Extracted text for current page.
- Search within paper.
- Highlights and notes.
- Ask AI about this paper.

### Important interactions
- Changing PDF page updates the extracted-text panel.
- Clicking a passage in extracted text navigates to the corresponding PDF page.
- Clicking a citation in an AI answer navigates to the correct page.
- Highlighting text persists.
- Notes remain attached to the correct document and location.

### Reader states
- Loading document.
- Ready.
- Text extraction unavailable.
- PDF rendering failure.
- Page out of range.
- Document not found.

A failed text extraction must not prevent access to an otherwise readable original PDF.

## 8. Screen: Research Intelligence

### Purpose
Coordinate literature Q&A, paper comparison, contradiction/gap discovery, and inspect multi-agent workflows.

### Tabs & Layout
1. **Q&A & Synthesis** (`qa`):
   - Left: Conversation history & paper scope (`All papers` vs `Selected papers`).
   - Center: Chat messages, structured direct evidence / interpretation / limitations, question composer, Save-as-Note action.
   - Right: Evidence & Citations inspector linking each citation directly to the corresponding page in `PaperReaderPage`.
2. **Paper Comparison** (`compare`):
   - Paper checklist, sequential uncached Paper Analyst pre-analysis progress indicator, 7-dimension comparison matrix (`Objective` through `Limitations`), evidence drawer, and Save-as-Note action.
3. **Contradictions & Gaps** (`gaps`):
   - Trigger orchestrated research-gap discovery, filter candidates by kind/status, inspect supporting multi-paper evidence, accept/reject with reviewer notes, or promote questions to project research questions.
4. **Agent Activity** (`agents` — `AgentRunsWorkspace`):
   - Workflow launcher supporting Workflows A–F (`single_paper_qa`, `multi_paper_synthesis`, `paper_comparison`, `research_gap_discovery`, `literature_review_draft`, `studio_advisory`), plus toggles for `Run in background worker (live polling)` (`execute_async`) and `Require researcher approval before finalizing` (`require_approval`).
   - Persistent `AgentRuns` list showing workflow type, status badge (`queued`, `running`, `waiting_for_approval`, `completed`, `failed`, `cancelled`), completed/total subtasks, and `Reviewer` validation status.
   - Run Inspector showing high-level Orchestrator execution plan, per-agent subtasks (`literature_discovery`, `paper_analyst`, `comparison`, `research_gap`, `reviewer`, `writing`, `dataset`, `experiment`, `analysis`) with evidence counts and attempt counts, Reviewer issue flags, and operational events timeline (no private chain-of-thought). Active runs expose `Cancel`, while paused `waiting_for_approval` runs expose `Approve & finalize` and `Reject`.

### Answer presentation
- Grounded answer & structured direct evidence.
- Verified page-level citations and quoted excerpts.
- Limitations and Reviewer validation status (`passed`, `needs_review`, `failed`).

## 9. Screen: Datasets (`DatasetsPage`)
Implemented in `/projects/:projectId/datasets`: upload `.csv`/`.tsv`/`.json`, inspect inferred schema/types/missing values/descriptive stats, edit source URL & license, browse paginated sample rows (`25`/page), and inspect associated experiments.

## 10. Screen: Experiments (`ExperimentsPage`)
Implemented in `/projects/:projectId/experiments`: create planned experiments (`0` runs clearly badged `Planned · Not yet executed`), record externally executed runs, log metric points, attach/download artifacts, and compare runs side-by-side.

## 11. Screen: Results (`ResultsPage`)
Implemented in `/projects/:projectId/results`: filter by experiment & primary metric, view cross-experiment provenance table, SVG comparison bar chart & step-trend curve, statistical test runner (`descriptive` 95% CI, Welch's $t$-test, Pearson correlation) with explicit assumptions, and saved findings linked to source experiments/datasets & project notes.

## 12. Screen: Manuscript (`ManuscriptPage`)
Implemented in `/projects/:projectId/manuscript`: section navigation & editor, `Draft review via Agents` (Workflow E), live Citation Audit flagging unsupported `[@cite:...]` tokens, Reference Manager one-click citation insertion, verified findings insertion, figures/tables manager, snapshot revisions & safe restore, Team & Roles switcher (`owner`, `researcher`, `viewer` via `X-User-Id`), and Markdown/LaTeX/BibTeX/HTML export.

## 13. Screen: Settings (`SettingsPage`)
Implemented in `/settings`: runtime diagnostics (`data_dir`, database status, worker queue counters, PyMuPDF + RapidOCR pipeline status), AI provider health (`ollama`, `hosted`) with server-side secret masking, live **Inference telemetry & local tuning** (`num_ctx`/`keep_alive`, active CPU vs VRAM runners from `/api/ps`, session token counts & `tok/s`), **Session & per-user preferences** (register/sign-in/sign-out Bearer session + persistent per-user defaults for provider, search mode, async worker, and approval gates), and portable ZIP **Backup & snapshots** creation, download, and confirmation-gated restore (`POST /api/system/backups/{filename}/restore` with SQLite `PRAGMA integrity_check`, automatic `pre_restore_*` safety snapshot, and asset restoration across `database/`, `documents/`, `datasets/`, `artifacts/`, and `exports/`).

## 15. Shared interaction requirements

Every major screen must include:

- Loading state.
- Empty state.
- Error state.
- Success state.
- Disabled state where appropriate.
- Confirmation for destructive actions.
- Keyboard-accessible controls.
- Clear feedback after actions.

## 16. Responsive behavior

The primary target is desktop.

- Desktop: full sidebar, PDF reader and contextual panels.
- Tablet: collapsible sidebar and adjustable reader panels.
- Mobile: simplified navigation and reading experience.

Do not compromise the desktop research workflow merely to make every advanced feature fit on a mobile screen.

## 17. Design acceptance criteria

Before frontend implementation is approved:
- All primary screens have agreed layouts.
- Navigation paths are defined.
- Empty and error states are designed.
- Reader interactions are specified.
- AI citation interactions are specified.
- Project context is always visible.
- The same design system is used throughout.

Screenshots or static mockups alone do not prove that the interface is functional.