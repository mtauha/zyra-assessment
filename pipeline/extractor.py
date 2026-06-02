import logging
import os
import time
from datetime import datetime, timezone
from typing import Optional

import requests
from bs4 import BeautifulSoup
from google import genai
from google.genai import types

from pipeline.models import AdmissionsExtraction, DiscoveredPage, TuitionExtraction
from schema import Contact, Location, Overview, PageMetadata, UniversityData

logger = logging.getLogger(__name__)

DELAY_SECONDS = 1.0
TIMEOUT_SECONDS = 10
USER_AGENT = "Mozilla/5.0 (compatible; UniversityETL/1.0)"
MAX_CONTENT_CHARS = 32_000

RELEVANCE_KEYWORDS = [
    "tuition", "deadline", "fees", "cost", "in-state", "out-of-state",
    "first-year", "transfer", "apply", "financial aid", "cost of attendance",
    "admission", "notification", "deposit", "phone", "email", "contact",
]


def _table_to_markdown(table: BeautifulSoup) -> str:
    """Convert an HTML table element to a markdown table string."""
    rows = []
    for tr in table.find_all("tr"):
        cells = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
        if cells:
            rows.append("| " + " | ".join(cells) + " |")
    if not rows:
        return ""
    n_cols = max(len(row.split("|")) - 2 for row in rows)
    separator = "| " + " | ".join(["---"] * n_cols) + " |"
    return "\n".join([rows[0], separator] + rows[1:])


def clean_page(soup: BeautifulSoup) -> str:
    """
    Extract readable text from a BeautifulSoup parse tree.

    - Strips script, style, nav, head unconditionally.
    - Strips footer ONLY when it contains no relevance keywords (contact info,
      deadlines, costs are often in footers and should be preserved).
    - Converts tables to markdown and preserves H1-H3 headings.
    - Assembles content in priority order until MAX_CONTENT_CHARS:
        1 — Headings (H1-H3)
        2 — Tables (markdown)
        3 — Keyword-adjacent paragraphs/list items
        4 — Remaining body text
    """
    for tag in soup.find_all(["script", "style", "nav", "head"]):
        tag.decompose()

    # Selectively strip footers: keep if they contain relevance keywords
    for footer in soup.find_all("footer"):
        footer_text = footer.get_text().lower()
        if not any(kw in footer_text for kw in RELEVANCE_KEYWORDS):
            footer.decompose()

    blocks: list[tuple[int, str]] = []

    # Priority 1: headings with markdown prefix
    for h in soup.find_all(["h1", "h2", "h3"]):
        text = h.get_text(strip=True)
        if text:
            level = int(h.name[1])
            blocks.append((1, "#" * level + " " + text))

    # Priority 2: tables → markdown
    for table in soup.find_all("table"):
        md = _table_to_markdown(table)
        if md:
            blocks.append((2, md))
        table.decompose()

    # Priority 3 & 4: paragraphs, list items, definition terms/descriptions
    for tag in soup.find_all(["p", "li", "dt", "dd"]):
        text = tag.get_text(strip=True)
        if not text:
            continue
        priority = 3 if any(kw in text.lower() for kw in RELEVANCE_KEYWORDS) else 4
        blocks.append((priority, text))

    blocks.sort(key=lambda x: x[0])
    parts: list[str] = []
    total = 0
    for _, text in blocks:
        if total + len(text) > MAX_CONTENT_CHARS:
            break
        parts.append(text)
        total += len(text) + 1

    return "\n".join(parts)


def _merge_location(a: Optional[Location], b: Optional[Location]) -> Optional[Location]:
    """Deep-merge two Location objects field-by-field; a wins per field."""
    if a is None:
        return b
    if b is None:
        return a
    return Location(
        city=a.city or b.city,
        state=a.state or b.state,
        country=a.country or b.country,
        postal_code=a.postal_code or b.postal_code,
    )


def _merge_contact(a: Optional[Contact], b: Optional[Contact]) -> Optional[Contact]:
    """Deep-merge two Contact objects field-by-field; a wins per field."""
    if a is None:
        return b
    if b is None:
        return a
    return Contact(
        phone=a.phone or b.phone,
        email=a.email or b.email,
    )


def _merge_overview(a: Optional[Overview], b: Optional[Overview]) -> Optional[Overview]:
    """Deep-merge two Overview objects. a wins per field; Location and Contact merged recursively."""
    if a is None:
        return b
    if b is None:
        return a
    return Overview(
        university_name=a.university_name or b.university_name,
        location=_merge_location(a.location, b.location),
        contact=_merge_contact(a.contact, b.contact),
    )


# Stubs for LLM extraction (implemented in Task 7)
def extract(discovered_pages: list[DiscoveredPage]) -> UniversityData:
    raise NotImplementedError
