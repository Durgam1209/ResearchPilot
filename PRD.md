# ResearchPilot — Product Requirements Document

**Version:** 2.1  
**Product:** ResearchPilot  
**Deployment:** Local-first, single-user initially; role-aware multi-user collaboration supported  
**Product direction:** Agentic multi-agent AI research workspace  
**Status:** Releases 1–4 and core Multi-Agent Orchestrator implemented (`0001`–`0009`); see [ROADMAP.md](file:///home/durga_12/ResearchPilot/ROADMAP.md) for post-baseline priorities.

---

## 1. Product Vision

ResearchPilot is an agentic AI research workspace that helps researchers move through the complete research lifecycle:

1. Discover and organize relevant literature.
2. Understand and critically analyze research papers.
3. Identify relationships, limitations, contradictions, and research gaps.
4. Form research questions and hypotheses.
5. Work with datasets and design experiments.
6. Analyze experimental results.
7. Prepare, review, and refine research manuscripts.

ResearchPilot should behave like a coordinated research assistant team rather than a basic chatbot attached to a PDF library.

A central **Research Orchestrator** coordinates specialized agents, deterministic tools, and validation services. The researcher remains in control of decisions, approvals, and final outputs.

### Core product promise

Every important research insight should be traceable to its original evidence or clearly marked as an inference, hypothesis, or unverified suggestion.

ResearchPilot must never manufacture citations, experimental results, processing states, or research findings.

---

## 2. Target Users

### Primary users
- Individual researchers and postgraduate students.
- Undergraduate students undertaking research projects.
- Academic research teams.
- Researchers working with multiple papers, datasets, and experiments.

### Initial operating model
- Local single-user installation.
- Project-isolated data.
- Local AI inference where practical.
- Optional hosted model providers.
- Collaboration supported by the architecture and implemented as a later operational capability.

---

## 3. Product Principles

1. **Evidence before generated answers:** Research claims must link to source documents, pages, and passages wherever evidence exists.
2. **Researcher remains in control:** Agents recommend and prepare work; consequential actions require user approval.
3. **Specialized agents, shared context:** Agents have defined responsibilities and communicate through structured outputs.
4. **Deterministic tools for deterministic work:** File processing, calculations, statistics, database operations, and validation must not depend on an LLM.
5. **Original documents remain authoritative:** Generated summaries and extracted metadata never replace source PDFs.
6. **Honest uncertainty:** Distinguish verified facts, model-generated interpretations, hypotheses, and unsupported claims.
7. **Project isolation:** Documents, datasets, experiments, conversations, and agent context must remain scoped to the selected project.
8. **Local-first:** Core document and research workflows must remain useful without a hosted AI provider.
9. **Reproducibility:** Preserve provenance for analyses, experiments, agent outputs, and manuscript findings.
10. **Incremental intelligence:** Agentic capabilities should build on existing tested services rather than destabilize working functionality.

---

## 4. Product Scope and Release Status

### Release 1 — Literature Foundation

**Status: Implemented**

Capabilities:
- Project creation, selection, editing, archiving, restoration, and deletion.
- Project-scoped PDF library.
- PDF upload, original file storage, SHA-256 duplicate detection.
- Persistent background processing jobs.
- PDF text extraction using PyMuPDF.
- Page-level text and chunk storage.
- Processing status, errors, and retry handling.
- Three-pane paper reader using PDF.js.
- Reading progress, highlights, and notes.
- Extracted text inspection and in-paper navigation.
- Project-scoped SQLite FTS5 search.
- Single-paper and multi-paper question answering.
- Paper summaries.
- Page-level evidence citations.
- Local Ollama and hosted model provider support.
- Persistent project and job data.

Acceptance criteria:
- A researcher can create a project and upload a PDF.
- The original PDF remains accessible during processing.
- Processing status reflects actual job state.
- Extracted text can be inspected.
- Search results navigate to the relevant source page.
- Questions can be asked about one or multiple papers.
- Answers expose supporting evidence.
- Data persists after application restart.
- One project's documents are not visible to another project.

### Release 2 — Research Intelligence

**Status: Implemented**

Capabilities:
- Structured paper extraction:
  - Objective
  - Methodology
  - Dataset
  - Model
  - Metrics
  - Results
  - Limitations
  - Future work
- Side-by-side paper comparison.
- Comparison matrix export to project notes.
- Cross-paper contradiction discovery.
- Research-gap candidates.
- Research-question generation.
- Hypothesis generation.
- Accept, reject, and promote workflows for generated insights.
- Sequential paper pre-analysis for local model constraints.

Important distinction:

These capabilities currently provide AI-assisted research intelligence. Their existence does not mean specialized autonomous agents are already coordinating them. The agentic architecture described in this PRD is the target for the next evolution.

### Release 3 — Research Studio

**Status: Implemented**

Capabilities:

**Dataset workspace**
- CSV, TSV, and JSON upload.
- Schema and data-type inference.
- Missing-value analysis.
- Descriptive statistics.
- Metadata editing.
- Paginated row inspection.

**Experiment workspace**
- Experiment planning.
- Dataset and code-version linking.
- Planned-versus-executed status controls.
- External experiment-run recording.
- Batch metric recording.
- Artifact upload and download.
- Run comparison.

**Results and analysis**
- Experiment comparison charts.
- Step-trend visualizations.
- Student-t 95% confidence intervals.
- Welch's t-test.
- Pearson correlation.
- Cross-experiment provenance.
- Findings export to project notes.

ResearchPilot records and analyzes experiment runs; it must not claim to have executed external training or experiments unless an execution integration actually performed them.

### Release 4 — Manuscript, Collaboration, and Backups

**Status: Implemented**

Capabilities:

**Manuscript Studio**
- Ordered manuscript sections.
- Figure and table linking to experiments and datasets.
- Snapshot revisions.
- Backup before revision restoration.
- Verified findings insertion.
- Markdown, LaTeX, BibTeX, and HTML export.

**Citation verification**
- Audit `[@cite:<document_id>]` references.
- Verify that referenced documents exist in the current project.
- Flag unsupported or invalid references.

**Collaboration**
- User accounts and project memberships.
- Owner, researcher, and viewer roles.
- Server-side permission enforcement using the current user identity mechanism.

**Backups**
- Portable ZIP snapshots.
- Database, documents, datasets, and artifacts included.
- Secrets excluded.

A complete backup lifecycle must include a verified restore workflow, not merely archive creation.

---

## 5. Agentic Research System — Implemented Core & Extensions

ResearchPilot coordinates research tasks through a deterministic **Research Orchestrator** (`app/services/agents/orchestrator.py`) backed by persistent `AgentRun`, `AgentTask`, and `AgentEvent` records (`0009_multi_agent_orchestration`).

### 5.1 Research Orchestrator (Implemented)

The orchestrator is responsible for:
- Classifying the requested workflow (`single_paper_qa`, `multi_paper_synthesis`, `paper_comparison`, `research_gap_discovery`, `literature_review_draft`).
- Creating a structured, inspectable execution plan (`plan_json`) without exposing private chain-of-thought.
- Creating dependent `AgentTask` records and dispatching independent `PaperAnalystAgent` subtasks concurrently where supported.
- Enforcing strict project isolation via `ProjectAgentToolkit`.
- Handling subtask retries, cancellation, and failure propagation (failed subtasks mark the workflow `failed`, never `completed`).
- Invoking `ReviewerAgent` validation before finalizing outputs with provenance.

### 5.2 Specialized Agents

#### Implemented Agents (`app/services/agents/`)
1. **Literature Discovery Agent (`LiteratureDiscoveryAgent`)**: Searches project-scoped FTS5/lexical indexes and ready documents (`ProjectAgentToolkit`) to surface relevant papers and grounded passages with provenance.
2. **Paper Analyst Agent (`PaperAnalystAgent`)**: Analyzes a single paper (`qa` or `structured_extraction`), returning findings, limitations, and validated chunk/page citations strictly scoped to that document.
3. **Comparison Agent (`ComparisonAgent`)**: Consumes structured outputs from multiple `PaperAnalystAgent` runs to align dimensions and surface similarities, differences, and cross-paper contradictions.
4. **Research Gap Agent (`ResearchGapAgent`)**: Synthesizes `DiscoveryOutput` and per-paper analyst limitations into provisional contradictions, research gaps, questions, hypotheses, and explicit uncertainty notes.
5. **Reviewer Agent (`ReviewerAgent`)**: Validates claim-to-evidence support, project-scoped citation matches, multi-paper contradiction scope, inline `[@cite:...]` draft tokens, and overstatement language, producing `passed`, `needs_review`, or `failed`.
6. **Writing Agent (`WritingAgent`)**: Drafts editable literature-review manuscript sections grounded in approved insights, verified experiment findings, and library passages with `[@cite:<document_id>|p.<page>]` tokens.

#### Post-Baseline Specialized Agent Extensions
Dataset schema profiling, experiment run/metric tracking, and Welch's $t$ / Pearson correlation statistics are currently implemented as **deterministic domain services** (`datasets.py`, `experiments.py`, `statistics.py`). Wrapping them with conversational **Dataset**, **Implementation**, **Experiment**, and **Analysis** advisor agents via the same orchestrator contract is tracked in [ROADMAP.md](file:///home/durga_12/ResearchPilot/ROADMAP.md).

### 5.3 Typed Agent Task & Result Contracts (`app/services/agents/contracts.py`)

Agent operations exchange strict Pydantic contracts (`AgentEvidenceItem`, `DiscoveryOutput`, `PaperAnalystOutput`, `ComparisonOutput`, `ResearchGapOutput`, `ReviewerOutput`, `WritingOutput`) and persist task inputs, outputs, evidence lists, attempt counts, and `AgentEvent` audit logs.

### 5.4 Researcher Approval

The researcher remains the authority over persistent knowledge:
- Accepting/rejecting research-gap candidates and promoting research questions to the project record.
- Saving agent-generated answers or experimental findings into project notes.
- Editing, revising, restoring, and exporting agent-drafted manuscript sections.
- Creating and downloading workspace backups.

---

## 6. Implemented Agentic & Studio Workflows

### Workflow A — Single-Paper Q&A (`single_paper_qa`)
1. Researcher asks a question scoped to one ready paper (`POST /api/conversations/{id}/messages` or `/agents/runs`).
2. Orchestrator delegates retrieval (`ProjectAgentToolkit`) and Q&A extraction to `PaperAnalystAgent`.
3. `ReviewerAgent` audits citation references and claim support.
4. ResearchPilot returns the grounded answer with page-level citations and persists the `AgentRun`.

### Workflow B — Multi-Paper Synthesis (`multi_paper_synthesis`)
1. Researcher asks a question across all or selected project papers.
2. `LiteratureDiscoveryAgent` retrieves relevant project papers and passages.
3. Orchestrator fans out independent `PaperAnalystAgent` subtasks concurrently (one per paper).
4. Orchestrator synthesizes cross-paper themes and differences from analyst reports.
5. `ReviewerAgent` validates citations and potential overstatements before persistence.

### Workflow C — Paper Comparison (`paper_comparison`)
1. Researcher compares two or more ready papers (`POST /api/projects/{id}/compare` or `/agents/runs`).
2. `PaperAnalystAgent` extracts or reuses cached 8-field structured analyses per paper.
3. `ComparisonAgent` builds the comparison matrix and surfaces similarities, differences, and contradictions.
4. `ReviewerAgent` verifies cell citations and multi-paper contradiction scope.

### Workflow D — Research-Gap Discovery (`research_gap_discovery`)
1. `LiteratureDiscoveryAgent` gathers ready literature passages.
2. `PaperAnalystAgent` supplies per-paper structured findings and limitations.
3. `ResearchGapAgent` proposes candidate contradictions, gaps, research questions, hypotheses, and uncertainty notes.
4. `ReviewerAgent` audits grounding and overstatements; candidates remain provisional until researcher review.

### Workflow E — Literature-Review Drafting (`literature_review_draft`)
1. Researcher triggers `Draft review via Agents` in Manuscript Studio (`POST /api/projects/{id}/manuscripts/draft-review`).
2. `LiteratureDiscoveryAgent` gathers library passages alongside approved insights and experiment findings.
3. `WritingAgent` drafts editable Markdown sections containing verified `[@cite:<document_id>|p.<page>]` tokens.
4. `ReviewerAgent` verifies inline citations and claim support; researcher edits, versions, and exports (Markdown, LaTeX, BibTeX, HTML).

### Deterministic Studio & Collaboration Workflows (Releases 3–4)
- **Datasets & Experiments**: Upload CSV/TSV/JSON datasets -> streaming profiling & paginated row inspection -> plan experiments linked to datasets/code -> record external runs, metrics, and artifacts -> run descriptive/Welch's $t$/Pearson tests -> record provenance-linked findings.
- **Collaboration & Backups**: Manage project collaborators (`owner`, `researcher`, `viewer`) with server-side `X-User-Id` role checks and create portable ZIP backups under `ResearchPilotData/backups/`.

---

## 7. Non-Functional Requirements

### Reliability
- Persistent job state.
- Recoverable background processing.
- Explicit failure states.
- Safe retries.
- Database migrations and integrity checks.

### Security and privacy
- Local data storage by default.
- Project-level authorization.
- Server-side role enforcement.
- No secrets in backups.
- Explicit configuration for hosted model providers.

### Performance
- Keep PDF extraction and indexing out of request handlers.
- Use compact model prompts for local inference.
- Serialize access to constrained local models where required.
- Avoid unnecessary agent calls.
- Support incremental processing and retrieval.

### Maintainability
- Modular monolith.
- Clear boundaries between API, domain services, agent runtime, tools, and persistence.
- Typed request and response contracts.
- Unit, integration, and end-to-end tests.
- Documented agent capabilities and permissions.

---

## 8. Success Metrics

- PDF extraction success rate.
- Search relevance and page-navigation accuracy.
- Evidence citation correctness.
- Percentage of generated claims supported by evidence.
- Agent task completion and failure rates.
- Researcher acceptance rate of generated insights.
- Experiment provenance completeness.
- Manuscript citation audit accuracy.
- Recovery success after restart.
- Project isolation test success.
- End-to-end research workflow completion.

---

## 9. Explicit Product Boundaries

ResearchPilot is not:
- A chatbot that invents literature findings.
- An autonomous system that makes final research decisions.
- A substitute for reading and critically evaluating original papers.
- An experimental execution platform unless execution integrations are explicitly implemented.
- A system that treats generated hypotheses as verified discoveries.

The researcher remains the final authority on research decisions and published claims.

---

## 10. Current Implementation Truth

ResearchPilot currently includes:
- Complete **Releases 1–4** across Alembic migrations `0001`–`0008`.
- **Multi-agent orchestration runtime** (`0009_multi_agent_orchestration`): `ResearchOrchestrator`, `LiteratureDiscoveryAgent`, `PaperAnalystAgent`, `ComparisonAgent`, `ResearchGapAgent`, `ReviewerAgent`, `WritingAgent`, `ProjectAgentToolkit`, persisted `agent_runs`/`agent_tasks`/`agent_events`, and the `Agent Activity` workspace UI.
- Ollama (`llama3.2:1b` local CPU) and OpenAI-compatible hosted provider adapters.

Remaining post-baseline priorities (verified backup restoration, hybrid semantic + `FTS5` search, OCR fallback, `Dataset`/`Experiment`/`Analysis` agent wrappers, frontend code-splitting, and GPU/faster local inference) are tracked in [ROADMAP.md](file:///home/durga_12/ResearchPilot/ROADMAP.md).
