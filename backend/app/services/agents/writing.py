from app.services.agents.contracts import (
    AgentEvidenceItem,
    DiscoveryOutput,
    WritingDraftSection,
    WritingOutput,
)
from app.services.agents.tools import ProjectAgentToolkit, format_evidence_prompt, resolve_cited_evidence
from app.services.ai.base import AIProvider

WRITING_SYSTEM_PROMPT = (
    "You are ResearchPilot's Academic Writing Agent. "
    "Draft a concise, editable literature-review and synthesis draft using ONLY the approved evidence passages and verified project findings provided. "
    "Do NOT invent facts, citations, or experiment numbers. "
    "Cite passages using exact passage handles like P1, P2 in cited_ids. "
    'Respond strictly as JSON: {"title": string, "sections": [{"section_type": "abstract"|"related_work"|"results"|"discussion", "title": string, "content": string, "cited_ids": ["P1"]}], "limitations": [string]}.'
)


class WritingAgent:
    """Produces editable literature-review drafts grounded in approved library papers and findings."""

    agent_name = "writing"

    def run(
        self,
        toolkit: ProjectAgentToolkit,
        *,
        topic: str,
        discovery: DiscoveryOutput,
        provider: AIProvider,
        model: str | None = None,
        requested_title: str | None = None,
    ) -> WritingOutput:
        approved_candidates = toolkit.get_approved_candidates()
        findings = toolkit.get_project_findings()
        passages = discovery.passages[:6]

        findings_lines = [
            f"- Finding '{f.title}': {f.summary}" for f in findings[:4]
        ] + [
            f"- Approved {c.kind}: {c.title} — {c.description}" for c in approved_candidates[:4]
        ]
        findings_block = (
            "\n".join(findings_lines)
            if findings_lines
            else "No approved insights or experiment findings recorded yet; synthesize strictly from library passages."
        )

        prompt, key_map = format_evidence_prompt(
            f"Topic: {topic}\n\nApproved project findings & insights:\n{findings_block}",
            passages,
            max_chars=280,
        )
        raw = provider.generate_structured(
            prompt,
            system_prompt=WRITING_SYSTEM_PROMPT,
            model=model,
        )

        draft_title = (
            (requested_title or "").strip()
            or str(raw.get("title") or "").strip()
            or f"Literature Review: {topic[:80]}"
        )

        sections_out: list[WritingDraftSection] = []
        collected_evidence: list[AgentEvidenceItem] = []
        seen_chunks: set[str] = set()
        cited_docs: list[str] = []

        raw_sections = raw.get("sections")
        if isinstance(raw_sections, list):
            for idx, item in enumerate(raw_sections[:5]):
                if not isinstance(item, dict):
                    continue
                sec_type = str(item.get("section_type") or "custom").strip()
                if sec_type not in {
                    "abstract", "introduction", "related_work", "methods",
                    "results", "discussion", "conclusion", "appendix", "custom",
                }:
                    sec_type = "custom"
                sec_title = str(item.get("title") or f"Section {idx + 1}").strip()
                sec_content = str(item.get("content") or "").strip()
                if not sec_content:
                    continue

                cits = resolve_cited_evidence(
                    item.get("cited_ids") or item.get("citations"), key_map
                )
                # Append verifiable library citation tokens [@cite:<doc_id>|p.<page>] so Reviewer & Manuscript verify them
                cite_tokens: list[str] = []
                for c in cits:
                    if c.chunk_id not in seen_chunks:
                        seen_chunks.add(c.chunk_id)
                        collected_evidence.append(c)
                    if c.document_id not in cited_docs:
                        cited_docs.append(c.document_id)
                    token = f"[@cite:{c.document_id}|p.{c.page_number}]"
                    if token not in sec_content and token not in cite_tokens:
                        cite_tokens.append(token)
                if cite_tokens:
                    sec_content = f"{sec_content} {' '.join(cite_tokens)}"

                sections_out.append(
                    WritingDraftSection(
                        section_type=sec_type,
                        title=sec_title,
                        content=sec_content,
                    )
                )

        if not sections_out and passages:
            # Deterministic grounded fallback if small model returns empty sections
            first = passages[0]
            collected_evidence.append(first)
            if first.document_id not in cited_docs:
                cited_docs.append(first.document_id)
            sections_out.append(
                WritingDraftSection(
                    section_type="related_work",
                    title="Literature Synthesis Draft",
                    content=f"{first.quoted_excerpt} [@cite:{first.document_id}|p.{first.page_number}]",
                )
            )

        raw_lims = raw.get("limitations")
        limitations = (
            [str(l).strip() for l in raw_lims if str(l).strip()]
            if isinstance(raw_lims, list)
            else []
        )

        return WritingOutput(
            title=draft_title[:300],
            sections=sections_out,
            cited_document_ids=cited_docs,
            included_finding_ids=[f.id for f in findings[:4]],
            limitations=limitations,
            evidence=collected_evidence,
        )
