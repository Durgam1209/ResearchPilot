# Local Inference Performance & Telemetry Guide

ResearchPilot runs local LLM inference (`generate`, `generate_structured`) and local semantic embeddings (`nomic-embed-text`) through `OllamaProvider` with `_OLLAMA_REQUEST_LOCK` serialization and configurable context/prediction budgets.

## 1. Environment Variables (`backend/.env`)

| Variable | Default | Purpose |
|---|---|---|
| `RESEARCHPILOT_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama API endpoint (local WSL2 daemon or Windows host GPU daemon) |
| `RESEARCHPILOT_OLLAMA_MODEL` | `llama3.2` | Default chat/synthesis model (`llama3.2:1b` recommended on CPU-only hosts) |
| `RESEARCHPILOT_OLLAMA_EMBED_MODEL` | `nomic-embed-text` | Dense embedding model for hybrid RRF literature retrieval |
| `RESEARCHPILOT_OLLAMA_NUM_CTX` | `1536` | Context window budget per prompt (lower = lower RAM + faster prefill) |
| `RESEARCHPILOT_OLLAMA_NUM_PREDICT` | `350` | Max generated tokens per structured call (prevents runaway CPU latency) |
| `RESEARCHPILOT_OLLAMA_KEEP_ALIVE` | `3m` | Keeps chat weights warm briefly while letting idle weights free RAM/swap |
| `RESEARCHPILOT_OLLAMA_NUM_THREAD` | *(unset)* | Optional CPU thread override (`2`–`4` on dual-core laptops) |
| `RESEARCHPILOT_AUTO_EMBED_ON_EXTRACT` | `false` | Opt-in chunk embedding during PDF/OCR extraction (leave `false` on CPU/low-RAM hosts; trigger manually in Settings -> Search) |
| `RESEARCHPILOT_AI_TIMEOUT_SECONDS` | `300.0` | HTTP read timeout after acquiring `_OLLAMA_REQUEST_LOCK` |

## 2. Optional Windows Host GPU Offload (WSL2)

When running ResearchPilot inside WSL2 while an NVIDIA/AMD GPU is available on Windows:

1. Install Ollama for Windows and verify `nvidia-smi` / GPU layers locally on Windows.
2. Run [configure-wsl-gpu-ollama.ps1](file:///home/durga_12/ResearchPilot/scripts/configure-wsl-gpu-ollama.ps1) in an elevated PowerShell window to:
   - Open TCP port `11434` on `vEthernet (WSL*)` in Windows Defender Firewall.
   - Set user variable `OLLAMA_HOST=0.0.0.0:11434` and restart the Windows Ollama app.
3. Size WSL2 memory cleanly in `%USERPROFILE%\.wslconfig`:
   ```ini
   [wsl2]
   memory=10GB
   swap=4GB
   ```
4. Inside WSL2 `backend/.env`, set `RESEARCHPILOT_OLLAMA_URL` to your Windows host gateway IP (`ip route | awk '/^default/ {print $3}'`).
5. Inspect live GPU/VRAM offload state (`GPU` vs `Hybrid` vs `CPU`) and token throughput (`tokens/s`, average latency) in **Settings -> Inference Telemetry & Local Tuning** or via `GET /api/system/inference-telemetry`.
