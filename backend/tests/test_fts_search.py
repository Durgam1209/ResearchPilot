import pymupdf
from sqlalchemy import text

from app.core.config import Settings
from app.db.session import build_session_factory
from app.workers.runner import build_default_handlers, process_single_cycle


def _make_pdf(pages: list[str], *, title: str = "") -> bytes:
    doc = pymupdf.open()
    if title:
        doc.set_metadata({"title": title})
    for page_text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), page_text)
    data = doc.tobytes()
    doc.close()
    return data


def _drain_worker(settings: Settings) -> None:
    engine, session_factory = build_session_factory(settings)
    handlers = build_default_handlers(settings)
    try:
        while process_single_cycle(
            session_factory,
            worker_id="fts-test-worker",
            lease_seconds=60,
            handlers=handlers,
        ):
            pass
    finally:
        engine.dispose()


def test_project_scoped_fts5_phrase_and_pagination(client, test_settings: Settings):
    proj_a = client.post("/api/projects", json={"name": "Project Alpha"}).json()["id"]
    proj_b = client.post("/api/projects", json={"name": "Project Beta"}).json()["id"]

    pdf_a1 = _make_pdf(
        [
            "Abstract on transformer scaling and compute budgets.",
            "Section 2 establishes compute-optimal scaling laws for sparse models.",
            "Section 3 measures downstream perplexity.",
        ],
        title="Scaling Laws Study",
    )
    pdf_a2 = _make_pdf(
        [
            "This paper discusses scaling independently of optimal compute allocation.",
            "Compute-optimal scaling reappears in our ablation study.",
        ],
        title="Ablation Study",
    )
    pdf_b1 = _make_pdf(
        ["Confidential Project Beta compute-optimal scaling results."],
        title="Beta Confidential Paper",
    )

    doc_a1 = client.post(
        f"/api/projects/{proj_a}/documents",
        files={"file": ("a1.pdf", pdf_a1, "application/pdf")},
    ).json()["id"]
    client.post(
        f"/api/projects/{proj_a}/documents",
        files={"file": ("a2.pdf", pdf_a2, "application/pdf")},
    )
    client.post(
        f"/api/projects/{proj_b}/documents",
        files={"file": ("b1.pdf", pdf_b1, "application/pdf")},
    )

    # Queued (not yet ready) document must not appear in search
    pre_search = client.get(f"/api/projects/{proj_a}/search?q=scaling").json()
    assert pre_search["total"] == 0

    _drain_worker(test_settings)

    # Exact phrase search matches exact pages in Project Alpha only (never Project Beta)
    phrase_res = client.get(
        f'/api/projects/{proj_a}/search?q="compute-optimal scaling"'
    ).json()
    assert phrase_res["total"] == 2
    returned_doc_titles = {hit["document_title"] for hit in phrase_res["items"]}
    assert returned_doc_titles == {"Scaling Laws Study", "Ablation Study"}
    assert "Beta Confidential Paper" not in returned_doc_titles
    # Verify exact page number mapping (page 2 in Scaling Laws Study)
    a1_hits = [h for h in phrase_res["items"] if h["document_id"] == doc_a1]
    assert len(a1_hits) == 1
    assert a1_hits[0]["page_index"] == 1
    assert a1_hits[0]["page_number"] == 2
    assert any(part["matched"] for part in a1_hits[0]["snippet_parts"])

    # Pagination
    page1 = client.get(f"/api/projects/{proj_a}/search?q=scaling&limit=1&offset=0").json()
    page2 = client.get(f"/api/projects/{proj_a}/search?q=scaling&limit=1&offset=1").json()
    assert page1["total"] >= 2
    assert len(page1["items"]) == 1
    assert len(page2["items"]) == 1
    assert page1["items"][0]["chunk_id"] != page2["items"][0]["chunk_id"]

    # Special punctuation / malformed FTS characters must not crash
    weird = client.get(f'/api/projects/{proj_a}/search?q=??? --- "unbalanced')
    assert weird.status_code == 200

    # Delete document purges FTS5 entries; rebuild restores remaining ready docs
    assert client.delete(f"/api/documents/{doc_a1}").status_code == 204
    after_del = client.get(f'/api/projects/{proj_a}/search?q="compute-optimal scaling"').json()
    assert after_del["total"] == 1
    assert after_del["items"][0]["document_title"] == "Ablation Study"

    # Wipe FTS table manually and test rebuild endpoint
    engine, session_factory = build_session_factory(test_settings)
    try:
        with session_factory() as db:
            db.execute(text("DELETE FROM document_chunks_fts"))
            db.commit()
    finally:
        engine.dispose()

    assert client.get(f'/api/projects/{proj_a}/search?q="compute-optimal scaling"').json()["total"] == 0
    rebuild_res = client.post(f"/api/projects/{proj_a}/search/rebuild")
    assert rebuild_res.status_code == 200
    assert rebuild_res.json()["indexed_chunks"] >= 1
    assert client.get(f'/api/projects/{proj_a}/search?q="compute-optimal scaling"').json()["total"] == 1


class _FakeEmbedProvider:
    model_name = "fake-embed"

    @staticmethod
    def _embed_one(text_val: str) -> list[float]:
        low = text_val.lower()
        # Orthogonal semantic concept buckets:
        # [plant-disease/foliar, optimization/compute, unrelated]
        if any(tok in low for tok in ("foliar", "leaf", "blight", "pathogen")):
            return [0.95, 0.1, 0.0]
        if any(tok in low for tok in ("compute", "scaling", "optimizer")):
            return [0.1, 0.95, 0.0]
        return [0.0, 0.0, 1.0]

    def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        _ = model
        return [self._embed_one(t) for t in texts]


class _OfflineEmbedProvider:
    def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        _ = model
        from app.services.ai.base import AIProviderError

        raise AIProviderError("embed_unavailable", "Embedding service unavailable", status_code=503)


def test_hybrid_semantic_search_rrf_isolation_and_fallback(client, test_settings: Settings):
    from app.services.indexing import rebuild_project_embeddings
    from app.services.search import search_project_literature

    proj_a = client.post("/api/projects", json={"name": "Hybrid Alpha"}).json()["id"]
    proj_b = client.post("/api/projects", json={"name": "Hybrid Beta"}).json()["id"]

    # Contains no literal words "foliar" or "detection", only semantic neighbor "leaf blight"
    doc_semantic = client.post(
        f"/api/projects/{proj_a}/documents",
        files={
            "file": (
                "sem.pdf",
                _make_pdf(["Leaf blight severity grading with convolutional classifiers."], title="Leaf Study"),
                "application/pdf",
            )
        },
    ).json()["id"]
    # Contains both literal keyword "pathogen" and semantic match
    doc_hybrid = client.post(
        f"/api/projects/{proj_a}/documents",
        files={
            "file": (
                "hyb.pdf",
                _make_pdf(["Rapid pathogen identification on infected tomato foliage."], title="Pathogen Survey"),
                "application/pdf",
            )
        },
    ).json()["id"]
    # Project B confidential doc with matching semantics must stay isolated
    client.post(
        f"/api/projects/{proj_b}/documents",
        files={
            "file": (
                "beta.pdf",
                _make_pdf(["Leaf blight foliar pathogen proprietary dataset."], title="Beta Secret"),
                "application/pdf",
            )
        },
    )

    _drain_worker(test_settings)

    engine, session_factory = build_session_factory(test_settings)
    try:
        with session_factory() as db:
            count_a = rebuild_project_embeddings(
                db, test_settings, proj_a, provider_override=_FakeEmbedProvider()
            )
            count_b = rebuild_project_embeddings(
                db, test_settings, proj_b, provider_override=_FakeEmbedProvider()
            )
            assert count_a == 2
            assert count_b == 1

            # Lexical-only misses Leaf Study when searching for "pathogen"
            lex = search_project_literature(db, proj_a, "pathogen", mode="lexical", settings=test_settings)
            assert [h.document_id for h in lex.items] == [doc_hybrid]
            assert lex.items[0].match_type == "lexical"

            # Hybrid fuses lexical + semantic RRF and surfaces both Project Alpha docs without Project Beta
            hyb = search_project_literature(
                db,
                proj_a,
                "pathogen",
                mode="hybrid",
                settings=test_settings,
                provider_override=_FakeEmbedProvider(),
            )
            assert hyb.mode == "hybrid"
            hit_types = {h.document_id: h.match_type for h in hyb.items}
            assert hit_types[doc_hybrid] == "hybrid"
            assert hit_types[doc_semantic] == "semantic"
            assert all(h.document_title != "Beta Secret" for h in hyb.items)
            # Hybrid hit (lexical + semantic) outranks semantic-only hit via RRF
            assert hyb.items[0].document_id == doc_hybrid

            # When embedding provider fails, hybrid gracefully degrades to lexical FTS5
            fallback = search_project_literature(
                db,
                proj_a,
                "pathogen",
                mode="hybrid",
                settings=test_settings,
                provider_override=_OfflineEmbedProvider(),
            )
            assert [h.document_id for h in fallback.items] == [doc_hybrid]
            assert fallback.items[0].match_type == "lexical"
    finally:
        engine.dispose()
