import uuid

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


def test_create_list_get_update_archive_and_delete_project(client):
    # Empty initially
    empty_res = client.get("/api/projects")
    assert empty_res.status_code == 200
    assert empty_res.json() == {"items": [], "total": 0}

    # Create project
    create_res = client.post(
        "/api/projects",
        json={
            "name": "  Transformer Interpretability  ",
            "description": "Mechanistic circuits in sparse autoencoders",
            "research_objective": "Evaluate feature monosemanticity across layers.",
            "research_questions": [
                "How does dictionary size affect feature splitting?",
                "  ",
                "Which layers preserve causal circuits?",
            ],
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    uuid.UUID(created["id"])
    assert created["name"] == "Transformer Interpretability"
    assert created["status"] == "active"
    assert created["research_questions"] == [
        "How does dictionary size affect feature splitting?",
        "Which layers preserve causal circuits?",
    ]

    project_id = created["id"]

    # Get project
    get_res = client.get(f"/api/projects/{project_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == project_id

    # Update project
    patch_res = client.patch(
        f"/api/projects/{project_id}",
        json={
            "name": "SAE Mechanistic Interpretability",
            "research_objective": "Measure causal circuit faithfulness.",
        },
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["name"] == "SAE Mechanistic Interpretability"
    assert patch_res.json()["research_objective"] == "Measure causal circuit faithfulness."

    # Archive project
    archive_res = client.patch(f"/api/projects/{project_id}", json={"status": "archived"})
    assert archive_res.status_code == 200
    assert archive_res.json()["status"] == "archived"

    # Active filter excludes archived; archived/all include it
    active_list = client.get("/api/projects?status=active").json()
    assert active_list["total"] == 0
    archived_list = client.get("/api/projects?status=archived").json()
    assert archived_list["total"] == 1
    assert archived_list["items"][0]["id"] == project_id

    # Restore and search
    client.patch(f"/api/projects/{project_id}", json={"status": "active"})
    search_res = client.get("/api/projects?status=active&search=Mechanistic").json()
    assert search_res["total"] == 1

    # Delete project
    del_res = client.delete(f"/api/projects/{project_id}")
    assert del_res.status_code == 204
    missing_res = client.get(f"/api/projects/{project_id}")
    assert missing_res.status_code == 404
    assert missing_res.json()["error"]["code"] == "project_not_found"


def test_project_validation_errors(client):
    res = client.post("/api/projects", json={"name": "   "})
    assert res.status_code == 422
    body = res.json()
    assert body["error"]["code"] == "validation_error"

    bad_status = client.get("/api/projects?status=unknown")
    assert bad_status.status_code == 400
    assert bad_status.json()["error"]["code"] == "invalid_filter"


def test_project_persists_across_app_restart(test_settings: Settings):
    app_one = create_app(test_settings)
    with TestClient(app_one) as client_one:
        created = client_one.post(
            "/api/projects",
            json={"name": "Restart Persistence Study"},
        ).json()

    app_two = create_app(test_settings)
    with TestClient(app_two) as client_two:
        fetched = client_two.get(f"/api/projects/{created['id']}")
        assert fetched.status_code == 200
        assert fetched.json()["name"] == "Restart Persistence Study"
