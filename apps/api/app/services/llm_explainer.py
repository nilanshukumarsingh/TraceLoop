"""
Grounded LLM Synthesis Layer via `instructor` with strict Pydantic structured outputs.

Rules enforced by system prompt & deterministic fallback:
1. Receive ONLY the top-k deterministically ranked candidates and their raw diffs/changelogs.
2. Cite exact commit SHAs, PR IDs, file paths, and lockfile diffs from context.
3. Never invent edges or alter the deterministic rank order.
4. Explicitly flag uncertainty if evidence is weak (composite_score < 0.45 or F=0 and D=0).
"""

from __future__ import annotations

import json
from typing import Any

from app.config import settings
from app.models import ErrorEvent
from app.schemas import EvidenceCitation, RootCauseSynthesis

SYSTEM_PROMPT = """You are TraceLoop's grounded root-cause diagnostic engine.
STRICT RULES:
- You are given ONLY the top-k deterministically ranked PR candidates and their raw diffs/dependency changelogs.
- Cite ONLY exact commit SHAs, PR IDs, file paths, and package version diffs present in the provided context.
- NEVER invent edges, files, commits, or causes not in the context.
- NEVER alter the deterministic rank order. `primary_suspect_pr_id` MUST be rank #1's pr_id (or null if evidence is weak).
- Explicitly set `uncertainty_flag = true` and explain why if the top candidate's composite_score < 0.45 or both F == 0 and D == 0."""


def _deterministic_grounded_synthesis(error: ErrorEvent, candidates: list[dict[str, Any]]) -> RootCauseSynthesis:
    if not candidates:
        return RootCauseSynthesis(
            summary=f"No candidate pull requests found within the lookback window for `{error.error_type}`.",
            primary_suspect_pr_id=None,
            confidence="LOW",
            uncertainty_flag=True,
            uncertainty_reason="Zero candidate changes within the configured temporal lookback window.",
            citations=[],
        )

    top = candidates[0]
    b = top["breakdown"]
    weak = top["composite_score"] < 0.45 or (b.F == 0.0 and b.D == 0.0)
    confidence = "LOW" if weak else ("HIGH" if top["composite_score"] >= 0.72 else "MEDIUM")

    citations: list[EvidenceCitation] = [
        EvidenceCitation(
            kind="pr",
            identifier=f"PR #{top['pr_number']}",
            detail=f"{top['pr_title']} (composite S={top['composite_score']:.3f})",
        )
    ]
    for sha in top["matched_commits"][:2]:
        citations.append(EvidenceCitation(kind="commit", identifier=sha[:12], detail=f"Commit in PR #{top['pr_number']}"))
    for fp in top["matched_files"][:2]:
        citations.append(EvidenceCitation(kind="file", identifier=fp, detail="Overlaps runtime stack trace frame"))
    for dep in top["matched_dependencies"][:2]:
        citations.append(
            EvidenceCitation(
                kind="dependency",
                identifier=f"{dep['package']}@{dep['old_version']}->{dep['new_version']}",
                detail=f"{dep['semver_bump_type']} bump in {dep['manifest']}: {dep.get('release_note_excerpt', '')}",
            )
        )

    parts = [
        f"Top-ranked suspect is PR #{top['pr_number']} (`{top['pr_title']}`) by `{top['author']}` with composite score S={top['composite_score']:.3f} (T={b.T:.2f}, F={b.F:.2f}, D={b.D:.2f}, M={b.M:.2f})."
    ]
    if top["matched_files"]:
        parts.append(f"Stack-trace frames overlap modified file(s): {', '.join(f'`{f}`' for f in top['matched_files'][:3])}.")
    if top["matched_dependencies"]:
        dep_strs = [f"`{d['package']}` ({d['old_version']} -> {d['new_version']}, {d['semver_bump_type']})" for d in top["matched_dependencies"]]
        parts.append(f"Dependency diff matches error context: {', '.join(dep_strs)}.")
    if weak:
        parts.append("Evidence is weak (low file/dependency overlap); manual verification is required before reverting.")

    return RootCauseSynthesis(
        summary=" ".join(parts),
        primary_suspect_pr_id=top["pr_id"] if not weak else None,
        confidence=confidence,
        uncertainty_flag=weak,
        uncertainty_reason="Low composite score or zero file/dependency overlap with stack trace." if weak else None,
        citations=citations,
    )


async def _call_gemini(context_payload: dict[str, Any]) -> RootCauseSynthesis | None:
    if not settings.gemini_api_key:
        return None
    import httpx

    model = settings.llm_model if settings.llm_provider == "gemini" and settings.llm_model else "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    schema_hint = json.dumps(RootCauseSynthesis.model_json_schema(), indent=2)
    prompt = (
        f"{SYSTEM_PROMPT}\n\n"
        f"Return ONLY valid JSON matching this Pydantic schema:\n{schema_hint}\n\n"
        f"Context:\n{json.dumps(context_payload, indent=2)}"
    )
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            url,
            params={"key": settings.gemini_api_key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
        )
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return RootCauseSynthesis.model_validate_json(text)


async def _call_openai_compatible(context_payload: dict[str, Any]) -> RootCauseSynthesis | None:
    if not settings.openai_api_key:
        return None
    import instructor
    import openai

    base_url = settings.openai_base_url or (
        "https://api.groq.com/openai/v1" if settings.openai_api_key.startswith("gsk_") else None
    )
    model = settings.llm_model if settings.llm_provider == "openai" and settings.llm_model else (
        "llama-3.3-70b-versatile" if base_url and "groq.com" in base_url else "gpt-4o-mini"
    )
    async_client = openai.AsyncOpenAI(api_key=settings.openai_api_key, base_url=base_url)
    client = instructor.from_openai(async_client)
    return await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(context_payload, indent=2)},
        ],
        response_model=RootCauseSynthesis,
    )


async def _call_anthropic_optional(context_payload: dict[str, Any]) -> RootCauseSynthesis | None:
    if not settings.anthropic_api_key:
        return None
    import anthropic
    import instructor

    client = instructor.from_anthropic(anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key))
    return await client.messages.create(
        model=settings.llm_model or "claude-sonnet-4-5",
        max_tokens=900,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": json.dumps(context_payload, indent=2)}],
        response_model=RootCauseSynthesis,
    )


async def synthesize_root_cause(error: ErrorEvent, candidates: list[dict[str, Any]]) -> RootCauseSynthesis:
    context_payload = {
        "error": {
            "id": error.id,
            "signature": error.normalized_signature,
            "type": error.error_type,
            "message": error.message,
            "service": error.service,
            "release_id": error.release_id,
            "top_frames": (error.parsed_frames or [])[:5],
        },
        "ranked_candidates": [
            {
                "rank": c["rank"],
                "pr_id": c["pr_id"],
                "pr_number": c["pr_number"],
                "pr_title": c["pr_title"],
                "composite_score": c["composite_score"],
                "breakdown": c["breakdown"].model_dump(),
                "matched_commits": c["matched_commits"],
                "matched_files": c["matched_files"],
                "matched_dependencies": c["matched_dependencies"],
                "raw_patches": c.get("raw_patches", []),
            }
            for c in candidates
        ],
    }

    provider_order = {
        "gemini": [_call_gemini, _call_openai_compatible, _call_anthropic_optional],
        "openai": [_call_openai_compatible, _call_gemini, _call_anthropic_optional],
        "anthropic": [_call_anthropic_optional, _call_gemini, _call_openai_compatible],
    }.get(settings.llm_provider.lower(), [_call_gemini, _call_openai_compatible, _call_anthropic_optional])

    for fn in provider_order:
        try:
            result = await fn(context_payload)
            if result is not None:
                return result
        except Exception:
            continue

    return _deterministic_grounded_synthesis(error, candidates)
