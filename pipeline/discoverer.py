import logging
import os
import re
from typing import Optional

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

CONFIDENCE_THRESHOLD = 0.5
KEYWORD_SCORE_THRESHOLD = 2   # raised from 1 to reduce false positives
MAX_PAGES_PER_CATEGORY = 2    # top-2 per category sent to LLM and extraction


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
    min_score: int = KEYWORD_SCORE_THRESHOLD,
) -> list[tuple[CrawledLink, int]]:
    """
    Return (link, score) pairs above min_score and not denylisted,
    sorted by score descending, capped at MAX_PAGES_PER_CATEGORY.
    """
    scored = [
        (link, keyword_score(link, category))
        for link in links
        if not _is_denylisted(link)
    ]
    candidates = [(link, score) for link, score in scored if score >= min_score]
    candidates.sort(key=lambda x: x[1], reverse=True)
    return candidates[:MAX_PAGES_PER_CATEGORY]
