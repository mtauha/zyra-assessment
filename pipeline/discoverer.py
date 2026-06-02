import logging
import os
import re
import time
from typing import Optional

from google import genai
from google.genai import types

from pipeline.config import (
    GEMINI_API_KEY, GEMINI_MODEL, GEMINI_RETRY_COUNT, GEMINI_RETRY_BACKOFF,
    DISCOVERY_CONFIDENCE_THRESHOLD, DISCOVERY_KEYWORD_SCORE_THRESHOLD,
    DISCOVERY_MAX_PAGES_PER_CATEGORY,
)
from pipeline.models import CrawledLink, DiscoveredPage, DiscoveryResponse

logger = logging.getLogger(__name__)

# Keywords scored per signal source for each category
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "admissions": [
        "admissions", "admission", "deadlines", "deadline",
        "apply", "application", "dates", "first-year", "transfer",
    ],
    "tuition": [
        "tuition", "fees", "cost", "financial",
        "cost-of-attendance", "paying", "expenses", "budget",
    ],
}

# Short keywords that need word-boundary matching to avoid false positives
# e.g. "aid" matches "afraid", "paid"; "fee" matches "coffee"
SHORT_KEYWORDS: dict[str, list[str]] = {
    "admissions": [],
    "tuition": ["aid", "fee"],
}

# Pages matching any denylist term are excluded from shortlist regardless of score
DENYLIST: set[str] = {
    "athletics", "alumni", "giving", "news", "events",
    "jobs", "directory", "portal", "athletics", "career",
    "research", "faculty", "library", "parking",
}



def _is_denylisted(link: CrawledLink) -> bool:
    """Return True if the link matches any denylist term."""
    combined = (link.url + " " + link.anchor_text + " " + (link.page_title or "")).lower()
    return any(term in combined for term in DENYLIST)


def _word_boundary_match(text: str, keyword: str) -> bool:
    """Check if keyword appears as a whole word in text."""
    pattern = r"(?<![a-z])" + re.escape(keyword) + r"(?![a-z])"
    return bool(re.search(pattern, text, re.IGNORECASE))


def keyword_score(link: CrawledLink, category: str) -> int:
    """
    Score a CrawledLink for relevance to a category.
    URL path and anchor text matches weight 2; title and heading matches weight 1.
    Short ambiguous keywords require word-boundary matching.
    """
    keywords = CATEGORY_KEYWORDS[category]
    short_kws = SHORT_KEYWORDS[category]
    url_lower = link.url.lower()
    anchor_lower = link.anchor_text.lower()
    title_lower = (link.page_title or "").lower()
    headings_lower = " ".join(link.headings).lower()

    score = 0
    for kw in keywords:
        use_boundary = kw in short_kws
        if use_boundary:
            if _word_boundary_match(url_lower, kw):
                score += 2
            if _word_boundary_match(anchor_lower, kw):
                score += 2
            if _word_boundary_match(title_lower, kw):
                score += 1
            if _word_boundary_match(headings_lower, kw):
                score += 1
        else:
            if kw in url_lower:
                score += 2
            if kw in anchor_lower:
                score += 2
            if kw in title_lower:
                score += 1
            if kw in headings_lower:
                score += 1
    return score


def shortlist_candidates(
    links: list[CrawledLink],
    category: str,
    min_score: int = DISCOVERY_KEYWORD_SCORE_THRESHOLD,
) -> list[tuple[CrawledLink, int]]:
    """
    Return (link, score) pairs above min_score and not denylisted,
    sorted by score descending, capped at DISCOVERY_MAX_PAGES_PER_CATEGORY.
    """
    scored = [
        (link, keyword_score(link, category))
        for link in links
        if not _is_denylisted(link)
    ]
    candidates = [(link, score) for link, score in scored if score >= min_score]
    candidates.sort(key=lambda x: x[1], reverse=True)
    return candidates[:DISCOVERY_MAX_PAGES_PER_CATEGORY]


def _build_discovery_prompt(
    candidates: list[tuple[CrawledLink, int]], category: str
) -> str:
    lines = [
        f"You are identifying which URLs are most likely to contain university {category} information.",
        "",
        "Confidence scoring guide:",
        "  1.0 — URL or link text explicitly names the target",
        '        (e.g. "Admissions Deadlines", "Tuition & Fees")',
        "  0.8 — Clearly related section",
        '        (e.g. "Apply Now", "Cost of Attendance", "Financial Aid")',
        "  0.6 — Plausibly relevant but indirect",
        '        (e.g. "Enrollment", "Paying for College", "Undergraduate Aid")',
        "  0.4 — Weak signal, ambiguous",
        "  0.2 — Unlikely but included for completeness",
        "",
        "Return only pages with confidence >= 0.5.",
        f'Each returned page must have category set to "{category}".',
        "",
        "Candidate pages:",
    ]
    for link, score in candidates:
        lines.append(f"  URL: {link.url}")
        lines.append(f"  Anchor text: {link.anchor_text}")
        if link.page_title:
            lines.append(f"  Page title: {link.page_title}")
        if link.headings:
            lines.append(f"  Headings: {', '.join(link.headings[:3])}")
        lines.append("")
    return "\n".join(lines)


def _parse_llm_response(response_text: str, model_cls: type) -> object:
    """Parse and validate a Gemini JSON response. Raises ValueError on failure."""
    return model_cls.model_validate_json(response_text)


def _gemini_with_retry(fn, retries: int = GEMINI_RETRY_COUNT, backoff: float = GEMINI_RETRY_BACKOFF):
    """
    Call fn() and retry on transient errors with exponential backoff.
    ValidationError and other non-transient failures are not retried.
    """
    from pydantic import ValidationError
    last_exc: Exception = Exception("no attempts made")
    for attempt in range(retries + 1):
        try:
            return fn()
        except ValidationError:
            raise  # schema mismatch — do not retry
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                logger.warning(f"Gemini call failed (attempt {attempt+1}): {exc}. Retrying in {backoff}s")
                time.sleep(backoff)
                backoff *= 2
    logger.error(f"Gemini call failed after {retries+1} attempts: {last_exc}")
    raise last_exc


def _llm_rank(
    candidates: list[tuple[CrawledLink, int]], category: str
) -> list[DiscoveredPage]:
    """Ask Gemini to rank shortlisted candidates. Returns validated DiscoveredPage list."""
    client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = _build_discovery_prompt(candidates, category)
    try:
        def _call():
            return client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=DiscoveryResponse,
                ),
            )
        response = _gemini_with_retry(_call)
        result = _parse_llm_response(response.text, DiscoveryResponse)
        return [p for p in result.pages if p.confidence >= DISCOVERY_CONFIDENCE_THRESHOLD]
    except Exception as exc:
        logger.warning(f"LLM discovery failed for category '{category}': {exc}")
        return []


def discover(links: list[CrawledLink]) -> list[DiscoveredPage]:
    """
    Hybrid page discovery:
      Step A — keyword scorer shortlists up to DISCOVERY_MAX_PAGES_PER_CATEGORY per category
      Step B — LLM ranks the shortlist (schema-enforced, retried on transient errors)
      Step C — heuristic fallback if LLM abstains for a category
    Returns up to DISCOVERY_MAX_PAGES_PER_CATEGORY pages per category, sorted by confidence desc.
    """
    discovered: list[DiscoveredPage] = []

    for category in ("admissions", "tuition"):
        candidates = shortlist_candidates(links, category)
        if not candidates:
            logger.warning(f"No keyword candidates for '{category}'")
            continue

        # Step B: LLM ranking
        llm_results = _llm_rank(candidates, category)
        llm_for_category = [p for p in llm_results if p.category == category]
        llm_for_category.sort(key=lambda p: p.confidence, reverse=True)

        if llm_for_category:
            discovered.extend(llm_for_category[:DISCOVERY_MAX_PAGES_PER_CATEGORY])
        else:
            # Step C: deterministic fallback — use top heuristic candidate
            best_link, best_score = candidates[0]
            logger.info(
                f"Heuristic fallback for '{category}': {best_link.url} (score={best_score})"
            )
            discovered.append(
                DiscoveredPage(
                    url=best_link.url,
                    category=category,
                    confidence=min(best_score / 10.0, 0.9),
                    reason=f"Heuristic fallback: keyword score {best_score}",
                    provenance="heuristic_fallback",
                )
            )

    return discovered
