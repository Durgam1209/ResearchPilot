import io
import zipfile

from fastapi.testclient import TestClient
import pymupdf

from app.core.config import Settings
from app.main import create_app


def _make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(50, 50, 540, 760), text, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_release4_manuscript_citations_revisions_export_and_collaboration(
    client: TestClient, test_settings: Settings
) -> None:
    proj_id = client.post(
        "/api/projects",
        json={"name": "Shared Vision Paper", "research_objective": "Publish field robustness paper"},
    ).json()["id"]

    # Create collaborators and verify shared project role enforcement
    owner = client.post(
        "/api/users", json={"display_name": "Dr. Kavya", "email": "kavya@lab.edu"}
    ).json()
    viewer = client.post(
        "/api/users", json={"display_name": "Reviewer Bob", "email": "bob@lab.edu"}
    ).json()
    outsider = client.post(
        "/api/users", json={"display_name": "External Eve", "email": "eve@other.edu"}
    ).json()

    assert (
        client.post(
            f"/api/projects/{proj_id}/members",
            json={"user_id": owner["id"], "role": "owner"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/projects/{proj_id}/members",
            json={"user_id": viewer["id"], "role": "viewer"},
        ).status_code
        == 201
    )

    # Viewer can read manuscripts but cannot create/modify; outsider is blocked completely
    assert (
        client.get(
            f"/api/projects/{proj_id}/manuscripts", headers={"X-User-Id": viewer["id"]}
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/projects/{proj_id}/manuscripts",
            json={"title": "Blocked Draft"},
            headers={"X-User-Id": viewer["id"]},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/projects/{proj_id}/manuscripts", headers={"X-User-Id": outsider["id"]}
        ).status_code
        == 403
    )

    # Upload a library paper so citations can reference it
    doc = client.post(
        f"/api/projects/{proj_id}/documents",
        files={"file": ("field_paper.pdf", _make_pdf("MobileNetV3 field crop study."), "application/pdf")},
    ).json()

    # Owner creates manuscript with starter sections
    ms_res = client.post(
        f"/api/projects/{proj_id}/manuscripts",
        json={"title": "Robust Field Crop Diagnosis", "target_venue": "CVPR Workshop"},
        headers={"X-User-Id": owner["id"]},
    )
    assert ms_res.status_code == 201
    ms = ms_res.json()
    assert len(ms["sections"]) == 7

    intro = next(s for s in ms["sections"] if s["section_type"] == "introduction")
    # Include both a valid library citation AND an unsupported bogus citation
    upd = client.patch(
        f"/api/manuscript-sections/{intro['id']}",
        json={
            "content": (
                f"Prior field CNNs achieve strong speed [@cite:{doc['id']}|p.1], "
                "whereas fabricated cite [@cite:nonexistent_paper_99] must be flagged."
            )
        },
        headers={"X-User-Id": owner["id"]},
    )
    assert upd.status_code == 200
    audit = upd.json()["citation_audit"]
    assert audit["all_citations_valid"] is False
    assert len(audit["resolved_references"]) == 1
    assert audit["resolved_references"][0]["document_id"] == doc["id"]
    assert audit["resolved_references"][0]["cited_pages"] == [1]
    assert len(audit["unsupported_citations"]) == 1
    assert audit["unsupported_citations"][0]["document_id"] == "nonexistent_paper_99"

    # Save revision v1, modify section to valid-only citation, then test restore
    rev1 = client.post(
        f"/api/manuscripts/{ms['id']}/revisions",
        json={"label": "Initial draft with flag", "author_name": "Dr. Kavya"},
    )
    assert rev1.status_code == 201
    rev1_id = rev1.json()["revisions"][0]["id"]

    clean_upd = client.patch(
        f"/api/manuscript-sections/{intro['id']}",
        json={"content": f"Prior field CNNs achieve strong speed [@cite:{doc['id']}|p.1]."},
    )
    assert clean_upd.json()["citation_audit"]["all_citations_valid"] is True

    # Attach a table backed by a project experiment
    exp = client.post(
        f"/api/projects/{proj_id}/experiments",
        json={"name": "Field Eval Run", "objective": "Accuracy table"},
    ).json()
    fig_res = client.post(
        f"/api/manuscripts/{ms['id']}/figures",
        json={
            "kind": "table",
            "label": "Table 1",
            "caption": "Field accuracy across architectures.",
            "experiment_id": exp["id"],
            "content_markdown": "| Model | Acc |\n|---|---|\n| MobileNetV3 | 92.1% |",
        },
    )
    assert fig_res.status_code == 201
    assert len(fig_res.json()["figures"]) == 1

    # Export in Markdown, LaTeX, BibTeX, and HTML
    md_exp = client.get(f"/api/manuscripts/{ms['id']}/export?format=markdown")
    assert md_exp.status_code == 200
    assert "[1, p. 1]" in md_exp.text
    assert "## References" in md_exp.text

    tex_exp = client.get(f"/api/manuscripts/{ms['id']}/export?format=latex")
    assert tex_exp.status_code == 200
    assert "\\cite[p.~1]" in tex_exp.text
    assert "\\begin{thebibliography}" in tex_exp.text

    bib_exp = client.get(f"/api/manuscripts/{ms['id']}/export?format=bibtex")
    assert bib_exp.status_code == 200
    assert "@article{" in bib_exp.text

    html_exp = client.get(f"/api/manuscripts/{ms['id']}/export?format=html")
    assert html_exp.status_code == 200
    assert "<h1>Robust Field Crop Diagnosis</h1>" in html_exp.text

    # Restore v1 and verify auto-backup snapshot preserves history
    restored = client.post(f"/api/manuscripts/{ms['id']}/revisions/{rev1_id}/restore")
    assert restored.status_code == 200
    assert len(restored.json()["revisions"]) == 2
    assert restored.json()["citation_audit"]["all_citations_valid"] is False

    # Verify backup snapshot & download (excluding .env secrets)
    bkp = client.post("/api/system/backups")
    assert bkp.status_code == 201
    bkp_name = bkp.json()["filename"]
    dl = client.get(f"/api/system/backups/{bkp_name}/download")
    assert dl.status_code == 200
    with zipfile.ZipFile(io.BytesIO(dl.content)) as zf:
        names = zf.namelist()
        assert "manifest.json" in names
        assert not any(".env" in n for n in names)

    # Delete project, verify gone, then verify backup restoration recovers project & document!
    assert client.delete(f"/api/projects/{proj_id}").status_code == 204
    assert client.get(f"/api/projects/{proj_id}").status_code == 404

    assert (
        client.post(f"/api/system/backups/{bkp_name}/restore", json={"confirm": False}).status_code
        == 400
    )
    restored_bkp = client.post(f"/api/system/backups/{bkp_name}/restore", json={"confirm": True})
    assert restored_bkp.status_code == 200
    rdata = restored_bkp.json()
    assert rdata["verified_projects"] >= 1
    assert rdata["verified_documents"] >= 1
    assert rdata["pre_restore_backup"] is not None
    assert client.get(f"/api/projects/{proj_id}").status_code == 200
    assert client.get(f"/api/documents/{doc['id']}/file").status_code == 200

    # Restart persistence check
    app2 = create_app(test_settings)
    with TestClient(app2) as c2:
        assert c2.get(f"/api/projects/{proj_id}/manuscripts").json()["total"] == 1
        assert c2.get(f"/api/projects/{proj_id}/members").json()["total"] == 2
