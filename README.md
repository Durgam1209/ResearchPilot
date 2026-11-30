# ResearchPilot

**A local-first AI research workspace where every claim, comparison, and manuscript draft stays strictly grounded in your uploaded papers and experimental records.**

ResearchPilot brings together PDF literature management, hybrid full-text + semantic search, multi-agent literature analysis & synthesis, experiment tracking, and a citation-linked manuscript editor—all backed by local SQLite and configurable local ([Ollama](https://ollama.com)) or OpenAI-compatible AI providers.

---

## Visual Tour

### Research Workspace & Project Isolation
Organize independent research topics with their own isolated PDF libraries, research questions, agent workflows, datasets, experiments, and manuscripts.

![Research Workspace](docs/screenshots/00-home-workspace.png)

![Project Overview & Approved Research Questions](docs/screenshots/03-project-overview.png)

---

### Literature Library & Hybrid Passage Search
Upload research PDFs with SHA-256 duplicate detection, background PyMuPDF extraction (with optional RapidOCR fallback for scanned pages), Unicode ligature cleanup, reading status tracking, and project-scoped SQLite FTS5 + semantic vector search.

![Literature Library](docs/screenshots/02-literature-library.png)

---

### Research Intelligence: 12-Dimension Paper Comparison
Compare two or more papers side by side across **12 structured scientific dimensions** (Research Objective, Proposed Methodology, Adaptation Objective, Parameters Updated, Model Architecture, Procedure, Datasets & Distribution Shifts, Evaluation Metrics, Quantitative Results, Reported Benefits, Explicit Limitations, and Failure Cases & Assumptions)—each cell linked directly back to exact PDF page numbers.

![Paper Comparison Matrix](docs/screenshots/05-paper-comparison.png)

---

### Multi-Agent Orchestrator & Live Agent Activity
Run specialized multi-agent workflows asynchronously via the persistent SQLite worker or synchronously via the API, with live stage tracking, elapsed timers, Reviewer citation/attribution verification, execution log inspection, and full final responses with clickable page citations.

![Multi-Agent Activity & Grounded Response](docs/screenshots/06-agent-activity.png)

---

### Research Studio & Citation-Linked Manuscript Editor
Track datasets, planned vs. executed experiments, metrics, and statistical summaries, then draft and revise Markdown manuscripts with verified `[@cite:...]` library references and BibTeX / Markdown / LaTeX export.

![Manuscript Editor & Exports](docs/screenshots/04-manuscript-editor.png)

![Research Studio Experiments](docs/screenshots/07-research-studio.png)

---

### System Diagnostics, Backups & Inference Telemetry
Inspect SQLite connectivity, background worker queue state, one-click workspace ZIP backups/restores, and live Ollama inference telemetry (model placement, TTFT, prompt processing time, token throughput, retrieval latency, and RAM/swap pressure).

![Settings & Inference Telemetry](docs/screenshots/08-settings-telemetry.png)

---

## Key Capabilities

| Area | What ResearchPilot Provides |
|---|---|
| **Literature Foundation** | Isolated project workspaces, immutable `original.pdf` storage, PyMuPDF text/metadata extraction, RapidOCR scanned-page fallback, 3-pane PDF.js reader with highlights and page-anchored notes |
| **Evidence-Grounded Search** | Project-scoped SQLite FTS5 lexical search + optional `nomic-embed-text` dense embeddings fused via Reciprocal Rank Fusion (RRF), plus balanced per-paper retrieval |
| **Multi-Agent Workflows** | **Workflow A:** Single-Paper Q&A · **Workflow B:** Multi-Paper Synthesis · **Workflow C:** 12-Dimension Paper Comparison · **Workflow D:** Contradictions & Research-Gap Discovery · **Workflow E:** Literature Review Drafting · **Workflow F:** Studio Advisory |
| **Scientific Guardrails** | Strict per-paper passage separation, proposed-vs-baseline method distinction, metadata/author-footnote rejection in limitations, explicit `"Not established by the retrieved evidence."` reporting, and `ReviewerAgent` attribution & citation checks |
| **Research Studio & Writing** | Dataset registry, hypothesis/experiment/run tracking, deterministic metric stats, citation-validated Markdown manuscript editor, revision history, and BibTeX/LaTeX/Markdown export |
| **Local-First Reliability** | Persistent SQLite job queue with lease heartbeats & stale/orphaned run recovery, workspace backup/restore ZIP archives, and optional multi-user session auth |

---

## Architecture Overview

```text
React + TypeScript + Vite (PDF.js, TanStack Query)   [:5173]
                        │  HTTP /api/* + NDJSON streaming
                        ▼
           FastAPI Backend + SQLite (WAL + FTS5)     [:8000]
              ├── REST API & Auth / Preferences
              ├── ResearchOrchestrator (9 Specialized Agents + Reviewer)
              └── Persistent ProcessingJob Queue
                        │
          ┌─────────────┴─────────────┐
          ▼                           ▼
Background Worker (`runner.py`)   AI Provider Layer
  ├── PyMuPDF + RapidOCR            ├── Ollama (`127.0.0.1:11434` or Host GPU)
  ├── FTS5 Chunk Indexing           └── OpenAI-Compatible Hosted API (Optional)
  └── Async Agent Workflows
```

All user data (SQLite database, uploaded PDFs, backups, exports) lives **outside** the repository at `~/ResearchPilotData` by default so your research library never mixes with source code.

---

## Quick Start

### Prerequisites
- **Python 3.12+** (tested on Python 3.14.4)
- **Node.js 22+** and **npm 10+**
- *(Optional for AI workflows)* **[Ollama](https://ollama.com)** running locally or an OpenAI-compatible API key (core library reading, PDF annotation, and FTS5 search work without AI).

### 1. Backend Setup (Terminal 1)

```bash
cd backend
python3 -m venv .venv
./.venv/bin/python -m pip install -e ".[test]"
cp .env.example .env
./.venv/bin/python -m alembic upgrade head
./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

### 2. Background Worker (Terminal 2)

```bash
cd backend
./.venv/bin/python -m app.workers.runner --poll-seconds 2
```

### 3. Frontend Setup (Terminal 3)

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Open **`http://127.0.0.1:5173`** in your browser.

---

## Local AI & Ollama Configuration

Edit `backend/.env` (never committed to git) to switch models or tune local CPU/RAM budgets without modifying source code:

```ini
RESEARCHPILOT_AI_PROVIDER=ollama
RESEARCHPILOT_OLLAMA_URL=http://127.0.0.1:11434
RESEARCHPILOT_OLLAMA_MODEL=llama3.2:latest
RESEARCHPILOT_OLLAMA_EMBED_MODEL=nomic-embed-text
RESEARCHPILOT_OLLAMA_NUM_CTX=1536
RESEARCHPILOT_OLLAMA_NUM_PREDICT=420
RESEARCHPILOT_OLLAMA_KEEP_ALIVE=3m
RESEARCHPILOT_AUTO_EMBED_ON_EXTRACT=false
```

- **Accuracy vs. Speed on Local Hardware**: Larger instruction models (e.g. `llama3.2:latest` 3.2B) provide stronger scientific attribution and citation accuracy than 1B models, while `llama3.2:1b` runs faster on CPU-only / 4–8 GB RAM laptops.
- **WSL2 GPU Offload**: If running ResearchPilot inside WSL2 with an NVIDIA/AMD GPU on Windows, see [LOCAL_INFERENCE_GUIDE.md](LOCAL_INFERENCE_GUIDE.md) and [`scripts/configure-wsl-gpu-ollama.ps1`](scripts/configure-wsl-gpu-ollama.ps1) to expose Windows Ollama cleanly across WSL2.

---

## Running Tests & Production Build

```bash
# Backend unit, workflow, lifecycle, and attribution regression tests (37 tests)
cd backend
./.venv/bin/python -m pytest -v

# Frontend TypeScript check + Vite production bundle
cd ../frontend
npm run build
```

---

## Repository Structure

```text
ResearchPilot/
├── backend/                  # FastAPI routes, SQLAlchemy models, Alembic migrations, agents, worker & tests
├── frontend/                 # React 19 + TypeScript + Vite + PDF.js workspace
├── docs/screenshots/         # UI screenshots embedded in README
├── scripts/                  # Helper scripts (e.g., WSL2-to-Windows Ollama GPU bridge)
├── LOCAL_INFERENCE_GUIDE.md  # Ollama tuning, telemetry, and GPU offload guide
├── SYSTEM_ARCHITECTURE.md    # Technical architecture & data model overview
├── PRD.md                    # Product requirements & scope
├── ROADMAP.md                # Release milestones & roadmap
├── SCREEN_SPECIFICATIONS.md  # UI/UX screen specs
└── USER_JOURNEYS.md          # End-to-end researcher workflows
```
