import logging
import os
import time
from datetime import datetime, timezone
from typing import Optional

import requests
from bs4 import BeautifulSoup
from google import genai
from google.genai import types

from pipeline.config import (
    GEMINI_API_KEY, GEMINI_MODEL, GEMINI_RETRY_COUNT, GEMINI_RETRY_BACKOFF,
    CRAWL_DELAY, CRAWL_TIMEOUT, CRAWL_USER_AGENT,
    EXTRACTION_MAX_CONTENT_CHARS,
)
from pipeline.models import AdmissionsExtraction, DiscoveredPage, TuitionExtraction
from schema import Contact, Location, Overview, PageMetadata, UniversityData

logger = logging.getLogger(__name__)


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
    - Assembles content in priority order until EXTRACTION_MAX_CONTENT_CHARS:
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
        if total + len(text) > EXTRACTION_MAX_CONTENT_CHARS:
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


from pipeline.crawler import is_auth_redirect

EXTRACTION_PROMPT = """\
You are extracting university data from a web page.
Extract ONLY information explicitly stated on the page.
Return null for any field you cannot find with reasonable confidence.
Do NOT fabricate, infer, or guess values.

Rules:
- TuitionItem.cost must be an integer (strip $, commas, "per year", etc.)
- currency must be an ISO 4217 code (e.g. "USD")
- deadline_type must be one of: "Early Decision", "Regular Decision", "Transfer Admission"
  When the page distinguishes Early Decision rounds (ED I / ED II, Round 1 / Round 2), use deadline_type "Early Decision" for both and record the round in the notes field (e.g. notes="Early Decision I" or notes="Early Decision II")
- Return null, not "N/A", "unknown", or empty strings for missing values

Page URL: {url}
Page content:
{content}"""


def _parse_llm_response(response_text: str, model_cls: type) -> object:
    """Parse and Pydantic-validate a Gemini JSON response. Raises on failure."""
    return model_cls.model_validate_json(response_text)


def _gemini_with_retry(fn, retries: int = GEMINI_RETRY_COUNT, backoff: float = GEMINI_RETRY_BACKOFF):
    """Retry fn() on transient errors with exponential backoff. ValidationError is not retried."""
    from pydantic import ValidationError
    last_exc: Exception = Exception("no attempts made")
    for attempt in range(retries + 1):
        try:
            return fn()
        except ValidationError:
            raise
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                logger.warning(f"Gemini call failed (attempt {attempt+1}): {exc}. Retrying in {backoff}s")
                time.sleep(backoff)
                backoff *= 2
    logger.error(f"Gemini call failed after {retries+1} attempts: {last_exc}")
    raise last_exc


def _get_page_metadata(
    url: str, response: requests.Response, soup: BeautifulSoup
) -> PageMetadata:
    title_tag = soup.find("title")
    page_title = title_tag.get_text(strip=True) if title_tag else None
    return PageMetadata(
        url=url,
        page_title=page_title,
        scraped_at=datetime.now(timezone.utc).isoformat(),
        status_code=str(response.status_code),
    )


def _fetch_and_clean(url: str) -> Optional[tuple[str, requests.Response, BeautifulSoup]]:
    """
    Fetch a URL, check for auth walls, clean the HTML.
    Returns (cleaned_text, response, soup) or None on any failure.
    """
    try:
        time.sleep(CRAWL_DELAY)
        response = requests.get(
            url, timeout=CRAWL_TIMEOUT, headers={"User-Agent": CRAWL_USER_AGENT},
            allow_redirects=True,
        )
        if response.status_code != 200:
            logger.warning(f"Non-200 ({response.status_code}) for {url}")
            return None
        soup = BeautifulSoup(response.text, "html.parser")
        if is_auth_redirect(response, url, soup):
            logger.warning(f"Auth wall detected during extraction at {url}, skipping")
            return None
        cleaned = clean_page(soup)
        if len(cleaned) < 100:
            logger.warning(f"Page too short after cleaning ({len(cleaned)} chars): {url}")
            return None
        return cleaned, response, soup
    except requests.RequestException as exc:
        logger.warning(f"Fetch failed for {url}: {exc}")
        return None


def _extract_admissions(url: str, content: str) -> Optional[AdmissionsExtraction]:
    client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = EXTRACTION_PROMPT.format(url=url, content=content)
    try:
        def _call():
            return client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=AdmissionsExtraction,
                ),
            )
        response = _gemini_with_retry(_call)
        return _parse_llm_response(response.text, AdmissionsExtraction)
    except Exception as exc:
        logger.warning(f"Admissions extraction failed for {url}: {exc}")
        return None


def _extract_tuition(url: str, content: str) -> Optional[TuitionExtraction]:
    client = genai.Client(api_key=GEMINI_API_KEY)
    prompt = EXTRACTION_PROMPT.format(url=url, content=content)
    try:
        def _call():
            return client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=TuitionExtraction,
                ),
            )
        response = _gemini_with_retry(_call)
        return _parse_llm_response(response.text, TuitionExtraction)
    except Exception as exc:
        logger.warning(f"Tuition extraction failed for {url}: {exc}")
        return None


def extract(discovered_pages: list[DiscoveredPage]) -> UniversityData:
    """
    Fetch and extract each discovered page into a category-specific schema.
    Multiple pages per category have their lists accumulated (not overwritten).
    Overview is deep-merged across all pages; admissions pages take precedence.
    """
    all_admission_deadlines = []
    all_tuition_breakdown = []
    merged_overview: Optional[Overview] = None
    metadata: list[PageMetadata] = []

    # Process admissions pages first so their overview takes precedence
    admissions_pages = [p for p in discovered_pages if p.category == "admissions"]
    tuition_pages = [p for p in discovered_pages if p.category == "tuition"]

    for page in admissions_pages:
        fetched = _fetch_and_clean(page.url)
        if not fetched:
            continue
        cleaned, response, soup = fetched
        metadata.append(_get_page_metadata(page.url, response, soup))
        result = _extract_admissions(page.url, cleaned)
        if result:
            all_admission_deadlines.extend(result.admission_deadlines)
            merged_overview = _merge_overview(merged_overview, result.overview)

    for page in tuition_pages:
        fetched = _fetch_and_clean(page.url)
        if not fetched:
            continue
        cleaned, response, soup = fetched
        metadata.append(_get_page_metadata(page.url, response, soup))
        result = _extract_tuition(page.url, cleaned)
        if result:
            all_tuition_breakdown.extend(result.tuition_breakdown)
            merged_overview = _merge_overview(merged_overview, result.overview)

    # Deduplicate lists: same key seen across multiple pages should appear once
    seen_tuition: set[tuple] = set()
    deduped_tuition = []
    for item in all_tuition_breakdown:
        key = (item.fee_type, item.cost)
        if key not in seen_tuition:
            seen_tuition.add(key)
            deduped_tuition.append(item)

    seen_deadlines: set[tuple] = set()
    deduped_deadlines = []
    for item in all_admission_deadlines:
        key = (item.deadline_type, item.deadline_date)
        if key not in seen_deadlines:
            seen_deadlines.add(key)
            deduped_deadlines.append(item)

    return UniversityData(
        overview=merged_overview,
        tuition_breakdown=deduped_tuition,
        admission_deadlines=deduped_deadlines,
        page_metadata=metadata,
    )
