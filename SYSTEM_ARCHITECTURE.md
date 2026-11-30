# ResearchPilot — System Architecture

**Version:** 2.1  
**Architecture style:** Local-first modular monolith with persistent multi-agent orchestration runtime  
**Status:** Releases 1–4, Multi-Agent Orchestrator (Workflows A–F, sync + async background execution + approval checkpoints, Studio Advisors), Verified Backup Restoration, Hybrid Semantic + Lexical Retrieval, Scanned-PDF OCR, Inference Telemetry, and Session/Launcher Hardening implemented (`0001`–`0013`).

---

## 1. Architecture Goals

ResearchPilot must support a complete research lifecycle while maintaining:

- Project-level data isolation.
- Evidence-grounded AI outputs.
- Reproducible research workflows.
- Persistent processing and task state.
- Local and hosted model providers.
- Specialized agent coordination.
- Deterministic execution for data and statistical operations.
- Incremental development without destabilizing existing features.

The architecture should remain a modular monolith. Do not introduce microservices, Kubernetes, Redis, or Celery without a demonstrated requirement.

---

## 2. High-Level Architecture

```mermaid
flowchart TB
    U[Researcher]
    UI[React + TypeScript + Vite]
    API[FastAPI Application]

    subgraph Core["Application Core"]
        AUTH[Identity and Project Access]
        DOC[Document and Literature Services]
        DATA[Dataset and Experiment Services]
        MAN[Manuscript and Results Services]
        JOB[Persistent Background Job Worker]
    end

    subgraph Agentic["Agentic Intelligence Layer"]
        ORCH[Research Orchestrator]
        LA[Literature Agent]
        PA[Paper Analyst Agent]
        RS[Research Strategist Agent]
        DA[Dataset Agent]
        IA[Implementation Agent]
        EA[Experiment Agent]
        AA[Analysis Agent]
        WA[Writing Agent]
        RA[Reviewer Agent]
    end

    subgraph Tools["Deterministic Tool Layer"]
        RET[Search and Retrieval]
        PDF[PDF Extraction and Page Lookup]
        DS[Dataset Inspection]
        ST[Statistics and Metrics]
        EXP[Experiment and Artifact Tools]
        CIT[Citation and Provenance Validation]
    end

    subgraph Models["Model Provider Layer"]
        ROUTER[Model Router]
        OLL[Ollama]
        HOST[Hosted Model APIs]
    end

    subgraph Storage["Persistent Storage"]
        DB[(SQLite)]
        FILES[Documents, Datasets and Artifacts]
        IDX[FTS5 Search Index]
    end

    U --> UI --> API
    API --> AUTH
    API --> DOC
    API --> DATA
    API --> MAN
    API --> JOB
    API --> ORCH

    ORCH --> LA
    ORCH --> PA
    ORCH --> RS
    ORCH --> DA
    ORCH --> IA
    ORCH --> EA
    ORCH --> AA
    ORCH --> WA
    ORCH --> RA

    LA --> RET
    LA --> PDF
    PA --> RET
    PA --> PDF
    RS --> RET
    DA --> DS
    EA --> EXP
    AA --> ST
    WA --> CIT
    RA --> CIT

    LA --> ROUTER
    PA --> ROUTER
    RS --> ROUTER
    DA --> ROUTER
    IA --> ROUTER
    EA --> ROUTER
    AA --> ROUTER
    WA --> ROUTER
    RA --> ROUTER

    ROUTER --> OLL
    ROUTER --> HOST

    DOC --> DB
    DATA --> DB
    MAN --> DB
    JOB --> DB
    RET --> IDX
    PDF --> FILES
    DS --> FILES
    EXP --> FILES
    CIT --> DB
```

The diagram above reflects the modular monolith architecture. Currently implemented under `app/services/agents/`: `ResearchOrchestrator`, `LiteratureDiscoveryAgent`, `PaperAnalystAgent`, `ComparisonAgent`, `ResearchGapAgent`, `ReviewerAgent`, `WritingAgent`, and `ProjectAgentToolkit`. `Dataset`, `Implementation`, `Experiment`, and `Analysis` services currently operate as deterministic Release 3 domain services (`datasets.py`, `experiments.py`, `statistics.py`) and can be wrapped as advisor agents post-baseline.

---

## 3. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| UI | Existing component system, Lucide |
| PDF rendering | PDF.js |
| Backend | Python, FastAPI |
| Persistence | SQLite |
| ORM and migrations | SQLAlchemy, Alembic |
| PDF extraction | PyMuPDF + optional RapidOCR/Tesseract `ocr_pdf` worker fallback |
| Search | SQLite FTS5 + Hybrid cosine semantic RRF (`chunk_embeddings`) |
| Background processing | SQLite-backed persistent worker |
| Local LLM | Ollama |
| Hosted LLMs | Provider adapters |
| Dataset processing | Existing Python data-processing services |
| Statistical analysis | Deterministic Python implementation |
| Agent framework | Custom typed Python orchestrator (`ResearchOrchestrator` + specialized agents) |
| Local embeddings | Ollama `/api/embed` (`nomic-embed-text`) powering hybrid RRF search with FTS5 fallback |

Do not make the application dependent on a single model provider or agent framework.

---

## 4. Actual Module Boundaries

```text
backend/
  app/
    api/
      router.py
      routes/ (health, auth, projects, documents, jobs, annotations, search, intelligence, release2, release3, release4, agents)
    core/ (config.py, errors.py, logging.py)
    db/ (base.py, session.py)
    models/ (project, document, job, annotation, conversation, research_intelligence, research_studio, manuscript_collaboration, agents)
    schemas/ (system, project, document, annotation, search, intelligence, release2, release3, release4, agents)
    services/
      ai/ (base.py, factory.py, ollama.py, hosted.py, telemetry.py)
      agents/ (contracts.py, tools.py, orchestrator.py, discovery.py, paper_analyst.py, comparison.py, research_gap.py, reviewer.py, writing.py, dataset_agent.py, experiment_agent.py, analysis_agent.py, evaluation.py)
      projects.py, documents.py, extraction.py, ocr.py, indexing.py, search.py, retrieval.py, annotations.py
      intelligence.py, release2.py, datasets.py, experiments.py, statistics.py, manuscripts.py, collaboration.py, backup.py, storage.py
    workers/ (queue.py, runner.py)
  migrations/versions/ (0001 through 0013)
frontend/
  src/
    App.tsx (React.lazy + Suspense route-level code splitting across all 12 page views)
  src/
    api/ (client.ts, types.ts, projects.ts, documents.ts, intelligence.ts, release2.ts, release3.ts, release4.ts, agents.ts)
    components/ (ui/, layout/, projects/, reader/, intelligence/ [ComparisonWorkspace, InsightsWorkspace, AgentRunsWorkspace])
    pages/ (HomePage, ProjectsPage, CreateProjectPage, ProjectOverviewPage, LiteraturePage, PaperReaderPage, ResearchIntelligencePage, DatasetsPage, ExperimentsPage, ResultsPage, ManuscriptPage, SettingsPage)
```

### Architectural rules

- API routes validate input, enforce access, and delegate to services.
- Domain services own business logic.
- Repositories own persistence queries.
- Workers own long-running background operations.
- Agent code must call approved services and tools rather than bypassing application boundaries.
- Model providers must be accessed through a common adapter.
- Citation validation must be independent of the LLM.
- Statistical computations must be deterministic.

---

## 5. Agent Runtime

### 5.1 Research Orchestrator

The Research Orchestrator is the entry point for complex research tasks.

Responsibilities:
1. Receive a research task from the API.
2. Validate the project and user permissions.
3. Classify the request.
4. Create a persistent agent run.
5. Construct a task plan.
6. Select agents and tools.
7. Execute dependent tasks in the required order.
8. Validate agent results.
9. Manage failures and retries.
10. Request user approval where required.
11. Persist outputs and provenance.
12. Return a consolidated result.

The orchestrator should use explicit workflow logic and structured model outputs. It should not depend on unrestricted autonomous loops.

### 5.2 Typed Agent Contracts (`app/services/agents/contracts.py` & `app/schemas/agents.py`)

Each specialized agent exposes a deterministic Python entry point exchanging validated Pydantic models:
- `DiscoveryOutput`: discovered document summaries, grounded `AgentEvidenceItem` passages, and selection rationale.
- `PaperAnalystOutput`: single-paper `qa` answer or 8-field `structured_fields`, `limitations`, and validated `evidence`.
- `ComparisonOutput`: aligned 7-dimension comparison matrix, similarities, differences, and cross-paper contradictions.
- `ResearchGapOutput`: provisional contradictions, gaps, research questions, hypotheses, and uncertainty notes.
- `WritingOutput`: editable manuscript draft sections containing `[@cite:<document_id>|p.<page>]` tokens, cited document IDs, and limitations.
- `ReviewerOutput`: deterministic + semantic audit returning `validation_status` (`passed`, `needs_review`, `failed`), checked/supported counts, and categorized `ReviewerIssue` items (`unsupported_claim`, `citation_mismatch`, `contradiction_scope`, `overstatement`).

Run statuses: `queued`, `running`, `completed`, `failed`, `cancelled`.  
Task statuses: `pending`, `running`, `completed`, `failed`, `cancelled`.

---

## 6. Agent Responsibilities and Implementation Status

| Component | Status | Primary responsibility | Permitted tools / services |
|---|---|---|---|
| `ResearchOrchestrator` | Implemented | Plan workflow, dispatch tasks, parallelize independent analysts, retry/fail/cancel, synthesize | `ProjectAgentToolkit`, SQLAlchemy session, all implemented agents |
| `LiteratureDiscoveryAgent` | Implemented | Find and rank relevant project papers & passages | `FTS5` search, keyword fallback, `validate_project_document_scope` |
| `PaperAnalystAgent` | Implemented | Analyze one paper (`qa` or `structured_extraction`) with cached reuse | Scoped passage retrieval, `PaperAnalysis` cache |
| `ComparisonAgent` | Implemented | Align findings across papers & surface contradictions | `PaperAnalystOutput` inputs, LLM comparison synthesis |
| `ResearchGapAgent` | Implemented | Propose provisional contradictions, gaps, questions, hypotheses | `DiscoveryOutput`, `PaperAnalystOutput`, LLM synthesis |
| `ReviewerAgent` | Implemented | Audit evidence support, project scope, `[@cite:...]` tokens, overstatements | `filter_valid_project_document_ids`, citation checks |
| `WritingAgent` | Implemented | Draft editable literature-review sections from approved findings | Approved `ResearchCandidate`, `ResearchFinding`, `DiscoveryOutput` |
| `DatasetAgent` | Implemented | Inspect project datasets, schema profiles, missingness & readiness | `list_project_datasets`, `filter_valid_project_dataset_ids` |
| `ExperimentAgent` | Implemented | Audit planned vs executed runs, dataset links & reproducibility | `list_project_experiments`, `filter_valid_project_experiment_ids` |
| `AnalysisAgent` | Implemented | Compute deterministic metric summaries, CIs & Welch's $t$-tests | `get_project_results_summary`, `run_project_statistics` |

---

## 7. Research Context and Memory

Research context must be project-scoped.

It should include:
- Project metadata.
- Selected source documents.
- Extracted document metadata.
- Relevant passages and evidence references.
- Accepted research questions and hypotheses.
- Dataset metadata.
- Experiment and run records.
- Approved findings.
- Manuscript sections and citation references.
- Relevant prior agent outputs.

Do not indiscriminately inject the entire project into every prompt.

Use retrieval and explicit context assembly. Agent outputs should be stored as records with provenance, not treated as permanent truth merely because an agent generated them.

### Memory categories

1. **Source memory:** Original papers, datasets, and experiment artifacts.
2. **Derived memory:** Extracted metadata, summaries, and comparisons.
3. **Research memory:** Accepted questions, hypotheses, and findings.
4. **Execution memory:** Agent runs, task states, tool operations, and errors.
5. **Writing memory:** Manuscript sections, revisions, and verified citations.

---

## 8. Tool Layer

Agents should use deterministic tools for operations that require correctness.

### Literature tools
- Search project library.
- Retrieve document chunks.
- Fetch page text.
- Open original PDF.
- Find supporting passages.

### Dataset tools
- Inspect schema.
- Calculate missing-value statistics.
- Calculate descriptive statistics.
- Inspect selected rows.

### Experiment tools
- Create experiment plans.
- Record runs.
- Retrieve run metrics.
- Compare runs.
- Link artifacts.

### Analysis tools
- Calculate confidence intervals.
- Run Welch's t-test.
- Calculate Pearson correlation.
- Produce chart-ready result data.

### Validation tools
- Verify document references.
- Verify page references.
- Audit manuscript citation tokens.
- Validate structured agent output.
- Check project permissions.

An LLM may interpret tool results, but must not replace deterministic computation with invented values.

---

## 9. Model Provider Architecture

Use a common model-provider interface.

```text
Agent
  |
Model Router
  |
  +-- Ollama Provider
  |
  +-- Hosted Provider Adapter(s)
```

The router should support:
- Provider selection.
- Model configuration.
- Capability checks.
- Timeouts.
- Error normalization.
- Token and context limits.
- Retry policies.
- Model-specific prompt constraints.

Local Ollama remains the preferred option for local/private workflows. Hosted APIs are optional and must be explicitly configured.

Do not send local documents to hosted providers without the configured provider and privacy policy allowing it.

Do not assume every model supports tool calling, structured output, or long context equally well.

---

## 10. Existing Application Workflows

The agentic layer must reuse existing application services.

| Existing capability | Reuse in agentic architecture |
|---|---|
| PDF upload and extraction | Literature and Paper Analyst tools |
| FTS5 search | Literature retrieval tool |
| Paper Q&A | Paper Analyst workflow |
| Structured extraction | Paper Analyst tool |
| Paper comparison | Research Strategist workflow |
| Gap and hypothesis generation | Research Strategist workflow |
| Dataset inspection | Dataset Agent tools |
| Experiment management | Experiment Agent tools |
| Statistical analysis | Analysis Agent tools |
| Manuscript editing | Writing Agent workflow |
| Citation audit | Reviewer and Writing validation tools |
| Backup and restore | System administration service |

Do not duplicate these services inside agents.

---

## 11. Persistence and Actual Data Model (`0001`–`0013`)

All schema evolution is managed via Alembic under `backend/migrations/versions/` with `PRAGMA foreign_keys=ON`, WAL mode, and `busy_timeout=5000` in SQLite:

- **`0001`–`0005` (Release 1)**: `projects`, `processing_jobs`, `documents`, `document_pages`, `document_chunks`, `notes`, `highlights`, `document_chunks_fts` (FTS5 virtual table), `conversations`, `messages`, `message_citations`.
- **`0006` (Release 2)**: `paper_analyses` (unique `document_id`), `paper_comparisons`, `research_candidates`.
- **`0007` (Release 3)**: `datasets`, `experiments`, `experiment_runs` (unique `(experiment_id, run_number)`), `experiment_metrics`, `experiment_artifacts`, `research_findings`.
- **`0008` (Release 4)**: `users`, `project_members` (unique `(project_id, user_id)` with `owner`/`researcher`/`viewer` roles), `manuscripts`, `manuscript_sections`, `manuscript_revisions`, `manuscript_figures`.
- **`0009` (Multi-Agent Runtime)**:
  - `agent_runs`: `id`, `project_id`, `workflow_type`, `request_text`, `scope_json`, `plan_json`, `status`, `validation_status`, `provider`, `model`, `result_json`, `error_message`, `created_at`, `started_at`, `finished_at`, `updated_at`.
  - `agent_tasks`: `id`, `run_id`, `project_id`, `agent_name`, `title`, `task_order`, `depends_on_json`, `target_document_id`, `input_json`, `output_json`, `evidence_json`, `status`, `attempts`, `max_attempts`, `error_message`, `started_at`, `finished_at`, `created_at`, `updated_at`.
  - `agent_events`: `id`, `run_id`, `task_id`, `event_type`, `agent_name`, `summary`, `payload_json`, `created_at`.
- **`0010` (Hybrid Semantic Retrieval)**:
  - `chunk_embeddings`: `chunk_id` (unique FK -> `document_chunks.id`), `document_id`, `project_id`, `model_name`, `dimensions`, `vector_json`, `created_at`.

- **`0011` (Multi-Agent Approval Gate & Worker Queue)**: Updates `agent_runs.status` CHECK constraint (`queued`, `running`, `waiting_for_approval`, `completed`, `failed`, `cancelled`), integrates `"agent_workflow"` handler in `workers/runner.py`, and adds `POST /api/agent-runs/{run_id}/approve` for committing staged Release 2 outputs after researcher review.
- **`0012` (Research Studio Advisor Agents)**: Updates `agent_runs.workflow_type` (`studio_advisory`) and `agent_tasks.agent_name` (`dataset`, `experiment`, `analysis`) CHECK constraints; `evaluation.py` adds golden extraction & citation-grounding evaluation helpers.
- **`0013` (User Preferences & Session Auth)**: Adds `users.password_hash`, `users.preferences_json`, and `user_sessions` (`token_hash`, `expires_at`, `revoked_at`), supporting optional Bearer session authentication (`RESEARCHPILOT_AUTH_REQUIRED`), per-user defaults, and unified launcher script `scripts/start-researchpilot.sh`.

### Agent Execution, Concurrency & Security Notes
- Independent `PaperAnalystAgent` subtasks execute concurrently via `ThreadPoolExecutor` while DB reads/commits stay synchronized on the orchestrator session (avoiding SQLite write contention). `OllamaProvider` serializes local HTTP `/api/generate` and `/api/embed` calls via `_OLLAMA_REQUEST_LOCK` to prevent CPU slot starvation and timeout stacking.
- Workflows launched with `execute_async=True` persist `AgentRun(status="queued")` and enqueue a SQLite `ProcessingJob` (`agent_workflow`), returning immediately so the frontend polls live progress without browser HTTP timeouts.
- Workflows launched with `require_approval=True` pause at `waiting_for_approval` after `ReviewerAgent` finishes auditing, holding staged `PaperComparison` / `ResearchCandidate` writes until `POST /api/agent-runs/{id}/approve` (or discarding on `/cancel`).
- Every agent tool in `ProjectAgentToolkit` runs `validate_project_document_scope(db, project_id, ...)` before returning passages, analyses, or findings.
- Collaborator access is enforced via optional `X-User-Id` checks (`check_project_permission`) across manuscript, collaboration, and agent orchestration routes, defaulting to the single local owner when omitted.
- Subtask retry limits (`max_attempts=2`), explicit cancellation (`POST /api/agent-runs/{id}/cancel`), and `raise_on_failure` handling guarantee failed subtasks mark the workflow `failed` and never report false completion.

