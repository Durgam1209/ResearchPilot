from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_user_preferences_and_optional_session_auth(
    client: TestClient, test_settings: Settings
) -> None:
    # 1. Local default workspace preferences work cleanly without sign-in when auth_required=False
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["auth_required"] is False
    assert me.json()["authenticated"] is False

    prefs_init = client.get("/api/users/me/preferences")
    assert prefs_init.status_code == 200
    assert prefs_init.json()["default_search_mode"] == "hybrid"

    prefs_upd = client.patch(
        "/api/users/me/preferences",
        json={"default_search_mode": "lexical", "require_agent_approval": True},
    )
    assert prefs_upd.status_code == 200
    assert prefs_upd.json()["default_search_mode"] == "lexical"
    assert prefs_upd.json()["require_agent_approval"] is True

    # 2. Enforce session auth in multi-user LAN deployment mode (auth_required=True)
    hardened_settings = test_settings.model_copy(
        update={
            "auth_required": True,
            "session_secret": "test-super-secret-key",
        }
    )
    with TestClient(create_app(hardened_settings)) as auth_client:
        # Health endpoint stays reachable for monitoring; workspace endpoints require Bearer token
        assert auth_client.get("/api/health").status_code == 200
        unauth = auth_client.get("/api/projects")
        assert unauth.status_code == 401
        assert unauth.json()["error"]["code"] == "auth_required"

        # Register owner and viewer accounts
        reg_owner = auth_client.post(
            "/api/auth/register",
            json={
                "display_name": "Dr. Kavya",
                "email": "kavya@research.org",
                "password": "secure-pass-123",
            },
        )
        assert reg_owner.status_code == 201
        owner_data = reg_owner.json()
        assert "password_hash" not in str(owner_data)
        owner_token = owner_data["token"]
        owner_id = owner_data["user"]["id"]

        reg_viewer = auth_client.post(
            "/api/auth/register",
            json={
                "display_name": "Viewer Bob",
                "email": "bob@research.org",
                "password": "viewer-pass-456",
            },
        )
        assert reg_viewer.status_code == 201
        viewer_token = reg_viewer.json()["token"]
        viewer_id = reg_viewer.json()["user"]["id"]

        owner_headers = {"Authorization": f"Bearer {owner_token}"}
        viewer_headers = {"Authorization": f"Bearer {viewer_token}"}

        # Owner creates shared project and adds Bob as read-only viewer
        proj = auth_client.post(
            "/api/projects",
            json={"name": "Hardened LAN Project"},
            headers=owner_headers,
        )
        assert proj.status_code == 201
        proj_id = proj.json()["id"]
        assert (
            auth_client.post(
                f"/api/projects/{proj_id}/members",
                json={"user_id": owner_id, "role": "owner"},
                headers=owner_headers,
            ).status_code
            == 201
        )
        assert (
            auth_client.post(
                f"/api/projects/{proj_id}/members",
                json={"user_id": viewer_id, "role": "viewer"},
                headers=owner_headers,
            ).status_code
            == 201
        )

        # Viewer spoofing X-User-Id=owner_id cannot bypass RBAC when Bearer token identifies viewer
        spoof_attempt = auth_client.post(
            f"/api/projects/{proj_id}/manuscripts",
            json={"title": "Spoofed Write"},
            headers={**viewer_headers, "X-User-Id": owner_id},
        )
        assert spoof_attempt.status_code == 403
        assert spoof_attempt.json()["error"]["code"] == "forbidden_read_only_member"

        # Per-user preferences isolated per authenticated user & persisted across login/restart
        assert (
            auth_client.patch(
                "/api/users/me/preferences",
                json={"default_provider": "hosted", "execute_agents_async": False},
                headers=viewer_headers,
            ).status_code
            == 200
        )
        assert (
            auth_client.get("/api/users/me/preferences", headers=owner_headers).json()[
                "default_provider"
            ]
            == "ollama"
        )

        # Logout revokes session token immediately; re-login restores access & preferences
        assert auth_client.post("/api/auth/logout", headers=viewer_headers).status_code == 204
        assert auth_client.get("/api/projects", headers=viewer_headers).status_code == 401

        assert (
            auth_client.post(
                "/api/auth/login",
                json={"email": "bob@research.org", "password": "wrong"},
            ).status_code
            == 401
        )
        relogin = auth_client.post(
            "/api/auth/login",
            json={"email": "bob@research.org", "password": "viewer-pass-456"},
        )
        assert relogin.status_code == 200
        assert relogin.json()["user"]["preferences"]["default_provider"] == "hosted"
        assert relogin.json()["user"]["preferences"]["execute_agents_async"] is False
