def test_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "ResearchPilot"
    assert data["database"] == "connected"
    assert "timestamp" in data


def test_system_status_endpoint(client):
    response = client.get("/api/system/status")
    assert response.status_code == 200
    data = response.json()
    assert data["database_status"] == "connected"
    assert data["worker_queue"] == {
        "queued": 0,
        "running": 0,
        "completed": 0,
        "failed": 0,
    }
    assert "optional for core library & reader" in data["ai_provider_status"]


def test_inference_telemetry_endpoint(client, monkeypatch):
    from app.services.ai.telemetry import clear_inference_telemetry, record_inference

    clear_inference_telemetry()
    monkeypatch.setattr(
        "app.api.routes.health.probe_ollama_active_runners",
        lambda _url: [
            {
                "name": "llama3.2:latest",
                "size_mb": 2048.0,
                "vram_mb": 2048.0,
                "processor_mode": "GPU",
            }
        ],
    )

    record_inference(
        provider="ollama",
        model="llama3.2:latest",
        operation="generate_structured",
        status="ok",
        latency_ms=420.5,
        prompt_tokens=150,
        completion_tokens=60,
        eval_duration_ns=1_000_000_000,
    )

    res = client.get("/api/system/inference-telemetry")
    assert res.status_code == 200
    data = res.json()
    assert data["ollama_num_ctx"] == 1536
    assert data["total_calls"] == 1
    assert data["error_count"] == 0
    assert data["total_prompt_tokens"] == 150
    assert data["total_completion_tokens"] == 60
    assert data["avg_tokens_per_second"] == 60.0
    assert data["active_runners"][0]["processor_mode"] == "GPU"
    assert len(data["recent_calls"]) == 1
