# ResearchPilot — User Journeys

**Version:** 2.0  
**Product:** ResearchPilot  
**Experience:** Integrated, agentic research workspace  
**Deployment:** Local-first

---

## 1. Journey Design Principles

ResearchPilot should feel like one integrated research environment, not a collection of disconnected AI tools.

The researcher should be able to move naturally between:
- Projects.
- Literature.
- Paper reading.
- Research intelligence.
- Datasets.
- Experiments.
- Results.
- Manuscripts.

Agents should participate in the existing workflows. They should not force the researcher into a separate interface for every task.

### Core interaction principles

1. The researcher initiates or approves research tasks.
2. ResearchPilot shows meaningful task progress.
3. Agents explain their outputs with evidence and provenance.
4. The researcher can inspect original sources.
5. Generated insights remain distinguishable from accepted findings.
6. Errors and uncertainty are visible.
7. Existing manual workflows remain available.

---

## 2. Main Application Navigation

The primary workspace contains:

1. Home
2. Projects
3. Literature Library
4. Paper Reader
5. Research Intelligence
6. Datasets
7. Experiments
8. Results and Analysis
9. Manuscript Studio
10. Settings

The agent execution timeline and task history should be accessible within the relevant workflow.

---

## 3. Journey A — Create and Manage a Research Project

**Goal:** Establish an isolated workspace for a research topic.

### Steps

1. Researcher opens Home.
2. Selects Create Project.
3. Enters project name and description.
4. Creates the project.
5. ResearchPilot opens the project overview.
6. Researcher sees project activity, literature, datasets, experiments, and recent findings.
7. Researcher can switch between projects using the workspace selector.

### System behavior

- Create a project record.
- Assign the current user as owner.
- Initialize project-level data relationships.
- Ensure all subsequent operations use the selected project ID.
- Show meaningful empty states.

### Success condition

The researcher has a project workspace ready for literature and research work.

---

## 4. Journey B — Upload and Organize Literature

**Goal:** Build a searchable literature collection.

### Steps

1. Researcher opens Literature Library.
2. Uploads one or more PDF papers.
3. ResearchPilot validates the uploaded files.
4. Original PDFs are stored.
5. SHA-256 duplicate detection runs.
6. Processing jobs are created.
7. Background workers extract page text and chunks.
8. Search indexes are updated.
9. Researcher sees processing states.
10. Researcher opens a successfully processed paper.

### System behavior

- Preserve the original PDF.
- Record processing status accurately.
- Handle duplicate files safely.
- Store extracted text with page references.
- Record failures and expose retry options.
- Keep the PDF accessible while processing where supported.

### Failure handling

If extraction fails:
- Preserve the original PDF.
- Display the actual error state.
- Provide a retry action where appropriate.
- Never show a completed state for failed extraction.

### Success condition

The paper is available in the project library and can be read and searched.

---

## 5. Journey C — Read, Highlight, and Annotate a Paper

**Goal:** Understand a paper while preserving the researcher's own observations.

### Steps

1. Researcher opens a paper.
2. PDF.js renders the original document.
3. Researcher navigates pages and zoom levels.
4. Researcher searches within the paper.
5. Researcher selects text.
6. Researcher creates a highlight or note.
7. ResearchPilot saves the annotation.
8. Researcher can return to the annotation later.

### System behavior

- Keep the original PDF as the authoritative source.
- Store annotations against the correct document and location.
- Preserve reading progress.
- Expose extracted text and extraction limitations.
- Navigate between extracted text and original PDF pages.

### Success condition

The researcher can read, annotate, and revisit a paper without losing context.

---

## 6. Journey D — Ask Questions About Research Papers

**Goal:** Get evidence-grounded answers from one or multiple papers.

### Steps

1. Researcher opens Research Intelligence or a paper's Q&A interface.
2. Selects one or more papers.
3. Enters a research question.
4. ResearchPilot retrieves relevant passages.
5. The Paper Analyst workflow interprets the evidence.
6. The answer is returned with source references.
7. Researcher selects a citation.
8. The original paper opens at the cited page.
9. Researcher can ask a follow-up question.

### Agentic behavior (Implemented)

1. Orchestrator (`ResearchOrchestrator`) receives the question via `POST /api/conversations/{id}/messages` or `/agents/runs`.
2. Selects `single_paper_qa` (1 paper) or `multi_paper_synthesis` (multiple papers).
3. `LiteratureDiscoveryAgent` retrieves relevant project-scoped evidence passages (`multi_paper_synthesis`).
4. `PaperAnalystAgent` analyzes each paper (concurrently for multi-paper synthesis).
5. `ReviewerAgent` validates citation grounding and potential overstatements.
6. Orchestrator consolidates outputs, persists the `AgentRun`/`AgentTask`/`AgentEvent` trace, and returns the answer with page citations.

### What the researcher sees

- Answer, direct evidence, interpretation, and limitations.
- Supporting papers, page numbers, and quoted excerpts.
- Full execution plan, subtask outputs, and Reviewer validation in the **Agent Activity** tab.

### Important behavior

If evidence is insufficient, ResearchPilot returns an explicit `insufficient_evidence` response rather than inventing claims.

### Success condition

The researcher receives an answer that can be independently checked against the original papers.

---

## 7. Journey E — Analyze and Compare Papers

**Goal:** Understand similarities and differences across research papers.

### Steps

1. Researcher selects multiple papers.
2. Opens Compare Papers.
3. ResearchPilot extracts structured information for each paper.
4. The comparison matrix displays:
   - Objective.
   - Methodology.
   - Dataset.
   - Model.
   - Metrics.
   - Results.
   - Limitations.
   - Future work.
5. Researcher inspects individual values.
6. Researcher opens supporting source evidence.
7. Researcher exports the comparison into project notes.

### Agentic behavior (Implemented)

1. Orchestrator creates one `PaperAnalystAgent` task per selected paper (reusing cached analyses or analyzing concurrently).
2. `ComparisonAgent` aligns dimensions and surfaces similarities, differences, and contradictions.
3. `ReviewerAgent` checks that identified cells and contradictions are backed by verified citations.
4. ResearchPilot persists the comparison matrix and exposes the full trace in **Agent Activity**.

### Failure handling

- Clearly mark missing fields.
- Distinguish unavailable information from failed extraction.
- Do not invent values to complete a comparison.
- Allow a failed paper analysis to be retried independently.

### Success condition

The researcher can compare methods and findings without manually switching between every paper.

---

## 8. Journey F — Discover Research Gaps and Form Hypotheses

**Goal:** Identify promising research opportunities from existing literature.

### Steps

1. Researcher selects a group of papers or enters a research topic.
2. Starts a research-gap discovery task.
3. ResearchPilot gathers relevant literature evidence.
4. Paper analyses are prepared.
5. Cross-paper synthesis is performed.
6. Candidate gaps are presented.
7. Researcher inspects supporting and conflicting evidence.
8. Researcher accepts, rejects, or refines a candidate.
9. Researcher generates research questions or hypotheses.
10. Accepted items are saved to the project.

### Agentic behavior (Implemented)

**Orchestrator (`ResearchOrchestrator`)**
- Plans the multi-paper discovery pipeline and coordinates retrieval, analysis, gap synthesis, and review.

**Literature Discovery Agent (`LiteratureDiscoveryAgent`)**
- Finds relevant project papers and passages via `ProjectAgentToolkit`.

**Paper Analyst Agent (`PaperAnalystAgent`)**
- Extracts or reuses each paper's structured findings and limitations.

**Research Gap Agent (`ResearchGapAgent`)**
- Identifies cross-paper contradictions ($\ge 2$ papers), candidate gaps, research questions, hypotheses, and uncertainty notes.

**Reviewer Agent (`ReviewerAgent`)**
- Audits citation support, multi-paper contradiction scope, and overgeneralization.

### What each gap should contain

- Gap description.
- Supporting papers.
- Supporting page references.
- Relevant limitations or missing areas.
- Conflicting evidence, if any.
- Confidence or uncertainty.
- Suggested research question.
- Suggested hypothesis, where appropriate.

### Researcher control

The researcher must explicitly accept, reject, or edit proposed gaps and hypotheses.

Generated hypotheses must not automatically become verified findings.

### Success condition

The researcher obtains a traceable set of research opportunities rather than an unsupported list of AI-generated ideas.

---

## 9. Journey G — Upload and Inspect Datasets

**Goal:** Understand the data available for research.

### Steps

1. Researcher opens Datasets.
2. Uploads a CSV, TSV, or JSON file.
3. ResearchPilot validates and stores the file.
4. Schema and data types are inferred.
5. Missing-value statistics are calculated.
6. Descriptive statistics are generated.
7. Researcher inspects rows and edits metadata.
8. Dataset is linked to a research project or experiment.

### Agentic target behavior

1. Researcher asks the Dataset Agent to inspect a dataset.
2. Agent calls deterministic dataset tools.
3. Tools return schema, missing-value information, and statistics.
4. Dataset Agent interprets the results.
5. Reviewer or validation logic checks numerical claims.
6. ResearchPilot presents the inspection with the actual calculated values.

### Success condition

The researcher understands the dataset's structure and potential quality issues before using it in an experiment.

---

## 10. Journey H — Plan and Record Experiments

**Goal:** Connect research questions, datasets, methods, and experimental runs.

### Steps

1. Researcher opens Experiments.
2. Creates an experiment.
3. Adds the research objective and method.
4. Links the dataset.
5. Records relevant code or version information.
6. Marks the experiment as planned.
7. Executes the experiment outside ResearchPilot or through an explicitly supported execution integration.
8. Records the run.
9. Adds metrics and artifacts.
10. Compares runs.

### Agentic target behavior

**Implementation Agent**
- Helps translate the research method into implementation steps.
- Identifies dependencies and configuration requirements.

**Experiment Agent**
- Helps structure the experiment.
- Links datasets and code versions.
- Coordinates execution only if an execution tool is available and authorized.
- Records run metadata and results.

### Important behavior

ResearchPilot must distinguish:
- Planned experiment.
- Externally executed experiment.
- Experiment executed through an integrated execution tool.
- Recorded run.
- Failed or incomplete run.

It must never claim that training or evaluation happened when only a plan or record was created.

### Success condition

Every recorded run can be traced to its experiment, dataset, configuration, metrics, and artifacts.

---

## 11. Journey I — Analyze Experimental Results

**Goal:** Interpret experiment outcomes using reproducible analysis.

### Steps

1. Researcher opens Results and Analysis.
2. Selects experiments or runs.
3. ResearchPilot displays metric comparisons.
4. Researcher selects a statistical analysis.
5. Deterministic analysis services calculate the requested statistics.
6. Charts and result tables are displayed.
7. Researcher records a finding.
8. Finding is linked to the relevant experiment and dataset.
9. Researcher exports the finding to project notes.

### Agentic target behavior

1. Orchestrator receives the analysis request.
2. Analysis Agent identifies the required comparison.
3. Agent calls deterministic statistical tools.
4. Tools calculate the statistics.
5. Analysis Agent interprets the results.
6. Reviewer checks numerical consistency and overclaiming.
7. ResearchPilot presents findings with experiment provenance.

### Success condition

The researcher obtains interpretable results without losing the connection to the original experimental records.

---

## 12. Journey J — Prepare a Research Manuscript

**Goal:** Turn accepted research work into a structured manuscript.

### Steps

1. Researcher opens Manuscript Studio.
2. Creates or selects manuscript sections.
3. Adds content manually or requests an AI draft.
4. Selects approved findings to insert.
5. Adds figures and tables linked to experiments or datasets.
6. Adds citations.
7. Runs citation verification.
8. Reviews unsupported claims.
9. Saves a revision snapshot.
10. Exports to Markdown, LaTeX, BibTeX, or HTML.

### Agentic behavior (Implemented)

**Writing Agent (`WritingAgent`)**
- Triggered via `Draft review via Agents` (`POST /api/projects/{id}/manuscripts/draft-review`) or Workflow E.
- Drafts editable Markdown sections from approved project insights, verified experiment findings, and library passages with `[@cite:<document_id>|p.<page>]` tokens.

**Reviewer Agent (`ReviewerAgent`)**
- Audits inline citation tokens against the project's document library, flags missing references or overstatements, and reports `passed` / `needs_review` / `failed`.

### Researcher control

- Generated content remains editable.
- No generated content is silently accepted as a verified finding.
- Manuscript changes require researcher review.
- Citation validation remains independent of the model.

### Success condition

The researcher produces an editable manuscript whose important claims can be traced to sources or recorded experiments.

---

## 13. Journey K — Inspect an Agent Run

**Goal:** Understand how ResearchPilot orchestrated and validated a multi-agent research workflow.

### Steps

1. Researcher starts a workflow from Q&A, Paper Comparison, Contradictions & Gaps, Manuscript Studio, or the **Agent Activity** tab.
2. `ResearchOrchestrator` creates a persistent `AgentRun`, high-level execution plan (`plan_json`), dependent `AgentTask` records, and `AgentEvent` operational entries.
3. Researcher selects any run in **Agent Activity** (`AgentRunsWorkspace`) to inspect:
   - Workflow type, status, and Reviewer validation badge.
   - Execution plan steps and task dependencies.
   - Per-agent subtasks (`literature_discovery`, `paper_analyst`, `comparison`, `research_gap`, `reviewer`, `writing`) with evidence counts and attempt history.
   - Reviewer validation summary and any flagged `issues`.
   - Operational timeline events (`plan_created`, `task_started`, `tool_called`, `task_completed`, `validation_checked`, `run_completed`/`run_failed`/`run_cancelled`).
4. For active runs, the researcher can cancel execution cleanly via `POST /api/agent-runs/{id}/cancel`.

### Agent run states

- `queued`, `running`, `completed`, `failed`, `cancelled` (`waiting_for_approval` is planned in [ROADMAP.md](file:///home/durga_12/ResearchPilot/ROADMAP.md)).

### Transparency requirements

Expose execution summaries, tool activity, status, outputs, and evidence. Do not expose hidden chain-of-thought or private internal reasoning.

### Success condition

The researcher can understand what the system did, inspect its evidence, and identify where human judgment is required.

---

## 14. Journey L — Recover From Errors and Restart the Application

**Goal:** Ensure that research work is not lost when processing or the application fails.

### Steps

1. A processing or agent task fails or the application stops.
2. Persistent state remains stored.
3. Application restarts.
4. Worker identifies stale or expired jobs.
5. Recoverable work is safely retried.
6. Non-recoverable failures are displayed.
7. Researcher can inspect the error and retry where supported.

### System behavior

- Persist task state.
- Use safe task claiming and leases.
- Avoid duplicate processing.
- Preserve original documents.
- Preserve completed outputs.
- Record retry attempts.
- Do not silently convert failed jobs into completed jobs.

### Success condition

The researcher can resume work without losing source documents or previously completed research outputs.

---

## 15. Journey M — Back Up and Restore a Research Workspace

**Goal:** Protect research data and recover it when needed.

### Backup steps

1. Researcher opens Settings.
2. Starts a backup.
3. ResearchPilot creates a portable archive.
4. Archive includes database, documents, datasets, and artifacts.
5. Secrets are excluded.
6. Researcher receives the backup result.

### Restore steps

1. Researcher selects a valid backup.
2. ResearchPilot validates archive structure and compatibility.
3. Researcher confirms the restore.
4. Application performs the restore safely.
5. Database and files are reconciled.
6. Application verifies restored records and files.
7. Researcher opens the restored workspace.

### Success condition

The backup can be restored into a working ResearchPilot environment with data integrity verified.

---

## 16. Journey N — Collaborate on a Project

**Goal:** Support research teams while preserving project permissions.

### Roles

**Owner**
- Controls project settings.
- Manages members.
- Performs owner-only actions.

**Researcher**
- Reads and edits research content.
- Manages permitted project resources.

**Viewer**
- Reads permitted project content.
- Cannot modify project data.

### Steps

1. Owner opens project membership settings.
2. Adds or manages collaborators.
3. Assigns a role.
4. Collaborator accesses the project.
5. API validates project membership and role.
6. Collaborator performs permitted actions.
7. Unauthorized actions are rejected.

### Agentic behavior

Agents always operate under the permissions of the requesting user and within the selected project. An agent must never bypass project access controls.

### Success condition

Team members can collaborate without exposing project data to unauthorized users.

---

## 17. Cross-Journey Quality Requirements

Across all workflows:

- Show actual processing and execution status.
- Keep original documents accessible.
- Provide meaningful empty, loading, success, and failure states.
- Preserve project isolation.
- Make source evidence inspectable.
- Label generated content and uncertainty.
- Keep manual workflows available.
- Require approval for consequential actions.
- Preserve provenance when information moves from literature to hypotheses, experiments, results, and manuscripts.
- Never claim that an agent, tool, or external execution ran unless the system records its successful execution.

---

## 18. Implementation Status

| Journey | Current status |
|---|---|
| Project creation and management | Implemented & verified |
| PDF upload, processing & scanned-page OCR fallback (`ocr_pdf`) | Implemented & verified |
| Paper reading and annotations | Implemented & verified |
| Search and grounded Q&A (Workflows A & B) | Implemented & verified via `ResearchOrchestrator` |
| Structured paper extraction & comparison (Workflow C) | Implemented & verified via `PaperAnalyst` + `Comparison` + `Reviewer` |
| Gap and hypothesis discovery (Workflow D) | Implemented & verified via `LiteratureDiscovery` + `PaperAnalyst` + `ResearchGap` + `Reviewer` |
| Literature-review drafting (Workflow E) | Implemented & verified via `WritingAgent` + `ReviewerAgent` |
| Dataset inspection & paginated rows | Implemented & verified |
| Experiment and run management | Implemented & verified |
| Statistical results and findings | Implemented & verified |
| Manuscript editing, revisions, and export | Implemented & verified |
| Citation audit | Implemented & verified |
| Collaboration roles (`owner`/`researcher`/`viewer`) | Implemented & verified |
| Portable ZIP backup creation & verified restoration | Implemented & verified (`POST /api/system/backups/{filename}/restore`) |
| Hybrid semantic + lexical literature retrieval (`FTS5` + `nomic-embed-text` RRF) | Implemented & verified (`0010`) |
| Central Research Orchestrator (`agent_runs`/`tasks`/`events`) | Implemented & verified (`0009`–`0011`: sync, async worker & `waiting_for_approval`) |
| Specialized agents (`Discovery`, `PaperAnalyst`, `Comparison`, `ResearchGap`, `Reviewer`, `Writing`, `Dataset`, `Experiment`, `Analysis`) | Implemented & verified |
| Agent Activity inspection UI (`AgentRunsWorkspace`) | Implemented & verified |
| Frontend route-level code splitting (`React.lazy` + `Suspense`) | Implemented & verified |
| Golden evaluation suite (extraction & citation grounding) | Implemented & verified (`evaluation.py`) |
| Local GPU/inference telemetry & tuning (`/api/system/inference-telemetry`) | Implemented & verified |
| Unified launcher, per-user preferences & optional session auth | Implemented & verified (`0013`) |

Core document, dataset, experiment, and manuscript workflows continue functioning independently alongside the multi-agent orchestration layer.
