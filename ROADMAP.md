# ResearchPilot — Post-Baseline Product Roadmap

**Date:** 2026-11-29  
**Baseline:** Releases 1–4 + Core Multi-Agent Orchestrator + All P1–P9 Roadmap Items Completed (`0001`–`0013`)  

All four planned product releases and the core multi-agent orchestrator (`ResearchOrchestrator` + `LiteratureDiscoveryAgent`, `PaperAnalystAgent`, `ComparisonAgent`, `ResearchGapAgent`, `ReviewerAgent`, `WritingAgent`) are now implemented. Development prioritizes reliability, verification, retrieval quality, and performance rather than adding disconnected features.

---

## Priority Queue

### P1 — Multi-Agent Hardening & Observability Polish (`Completed`)
- Completed baseline: `0009_multi_agent_orchestration`, Workflows A–E, concurrent `PaperAnalyst` execution, `ReviewerAgent` checks, cancellation, and `Agent Activity` tab.
- Completed hardening (`0011_agent_run_approval_status`):
  - True background-worker asynchronous execution (`execute_async=True`, SQLite `ProcessingJob` `"agent_workflow"`) so browser HTTP requests return immediately (`status="queued"`) with automatic progress polling in `AgentRunsWorkspace`.
  - Human-in-the-loop approval checkpoints (`require_approval=True` → `status="waiting_for_approval"`) with `POST /api/agent-runs/{id}/approve` (or `Cancel` / reject) before committing comparison matrices or gap candidates.

### P2 — Interactive Browser QA & UX Polish (`Completed`)
- Executed full interactive Chromium QA (`38/38` checks passed, `0` console/page/HTTP errors, `0` layout overflows) across Desktop (`1440x900`) and Tablet (`768x1024`) viewports covering Home, Projects, Literature + Hybrid search, Paper Reader + PDF.js canvas, Research Intelligence + `Agent Activity`, Datasets CSV pagination, Experiments + Runs, Results SVG charts, Manuscript Studio, and Settings Backup/Restore dialog.
- Fixed `/settings` backup row horizontal overflow (`1457px` → `1440px`), responsive tablet grid stacking (`.rp-agent-split`, `.rp-studio-split`, `.rp-manuscript-grid` in `global.css`), and duplicate `"none"` modal keys in `LiteraturePage.tsx`.

### P3 — Verified Backup Restoration & Round-Trip Testing (`Completed`)
- Implemented `POST /api/system/backups/{filename}/restore` with path-traversal validation, SQLite `PRAGMA integrity_check`, automatic `pre_restore_*` safety snapshot, DB + asset reconciliation, Settings UI Restore confirmation flow, and automated round-trip restore verification (`test_release4_manuscript_collaboration.py`).

### P4 — Hybrid Semantic + Lexical Retrieval (`Completed`)
- Combined existing `FTS5` exact-phrase retrieval with local Ollama embeddings (`nomic-embed-text`) stored in `chunk_embeddings` (`0010_chunk_embeddings`) via Reciprocal Rank Fusion (RRF), wired into `GET /api/projects/{project_id}/search?mode=hybrid|lexical`, `POST /api/projects/{project_id}/search/rebuild-embeddings`, and `ProjectAgentToolkit`, with automatic FTS5 fallback when Ollama embeddings are unavailable.

### P5 — OCR Fallback for Scanned PDFs (`Completed`)
- Implemented `ocr.py` (`rapidocr-onnxruntime` + optional `tesseract` CLI fallback) and worker handler `ocr_pdf` (`ocr_document_job`) plus `POST /api/documents/{id}/ocr` and Literature UI `Run OCR` control.
- Automatic background OCR queuing activates when low-text image pages are detected (`ocr_auto_enqueue`), keeping original PDFs immediately accessible and re-indexing OCR pages into `FTS5` + chunk embeddings.

### P6 — Faster & More Reliable Local Inference (`Completed`)
- Implemented rolling prompt/completion token & latency telemetry (`telemetry.py`) instrumented across `OllamaProvider` (`/api/generate`, `/api/embed`) and `HostedAPIProvider`, plus live `GET /api/ps` CPU/VRAM runner inspection on `GET /api/system/inference-telemetry` and `SettingsPage`.
- Added configurable `RESEARCHPILOT_OLLAMA_NUM_CTX`, `RESEARCHPILOT_OLLAMA_NUM_PREDICT`, and `RESEARCHPILOT_OLLAMA_KEEP_ALIVE` budgets plus optional Windows-host GPU offload script ([configure-wsl-gpu-ollama.ps1](file:///home/durga_12/ResearchPilot/scripts/configure-wsl-gpu-ollama.ps1)) and [LOCAL_INFERENCE_GUIDE.md](file:///home/durga_12/ResearchPilot/LOCAL_INFERENCE_GUIDE.md).

### P7 — Frontend Bundle Splitting & Performance (`Completed`)
- Split all route-level pages in `App.tsx` (`PaperReaderPage` + `PDF.js`, `ResearchIntelligencePage`, `ResultsPage`, `ManuscriptPage`, etc.) via `React.lazy` + `Suspense`, reducing the main entry bundle from `992.38 kB` to `336.49 kB` (`104.53 kB` gzip).

### P8 — Research Studio Advisor Agents & Evaluation (`Completed`)
- Implemented `DatasetAgent`, `ExperimentAgent`, and `AnalysisAgent` wrapping Release 3 deterministic services (`datasets.py`, `experiments.py`, `statistics.py`) under Workflow F (`studio_advisory`, migration `0012_studio_advisor_agents`), guarded by `ReviewerAgent.review_studio_advisory` against cross-project leakage and fabricated metrics on `0`-run planned experiments.
- Added golden evaluation harness (`evaluation.py`) and automated suite (`test_studio_advisors_and_eval.py`) measuring structured extraction completeness/accuracy and citation grounding recall.

### P9 — Advanced Automation & Multi-User Runtime Hardening (`Completed`)
- Added unified local startup script ([start-researchpilot.sh](file:///home/durga_12/ResearchPilot/scripts/start-researchpilot.sh)) launching Ollama, Alembic migrations, FastAPI, SQLite worker, and Vite with clean shutdown traps and `--check` preflight.
- Added migration `0013_user_preferences_and_sessions` (`users.password_hash`, `users.preferences_json`, `user_sessions`), `scrypt` password hashing & Bearer session tokens (`/api/auth/register`, `/login`, `/logout`, `/me`), per-user workspace preferences (`/api/users/me/preferences`), optional strict `RESEARCHPILOT_AUTH_REQUIRED` enforcement blocking `X-User-Id` spoofing, and Settings UI controls.
