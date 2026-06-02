import logging
import time
from typing import Optional
from urllib.parse import urljoin, urldefrag, urlparse

import certifi
import requests
from bs4 import BeautifulSoup

from pipeline.models import CrawledLink

logger = logging.getLogger(__name__)

DELAY_SECONDS = 1.0
TIMEOUT_SECONDS = 10
USER_AGENT = "Mozilla/5.0 (compatible; UniversityETL/1.0)"
AUTH_PATH_PATTERNS = {"/login", "/auth", "/signin", "/sso", "/cas", "/saml", "/portal"}


def normalize_url(href: str, base_url: str) -> Optional[str]:
    """Resolve relative URLs and strip fragments. Returns None for non-HTTP schemes."""
    url, _ = urldefrag(urljoin(base_url, href))
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return None
    if parsed.scheme == "http":
        url = "https://" + url[len("http://"):]
    return url


def get_host(url: str) -> str:
    return urlparse(url).netloc


def is_same_host(url: str, base_host: str) -> bool:
    return get_host(url) == base_host


def is_auth_redirect(
    response: requests.Response,
    requested_url: str,
    soup: Optional[BeautifulSoup] = None,
) -> bool:
    """Detect auth walls via redirect URL path or password input in HTML."""
    if response.url != requested_url:
        final_path = urlparse(response.url).path.lower()
        if any(pat in final_path for pat in AUTH_PATH_PATTERNS):
            return True
    if soup and soup.find("input", {"type": "password"}):
        return True
    return False


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    session.verify = certifi.where()  # use bundled CA certs for cross-platform SSL
    return session


def _is_html_response(response: requests.Response) -> bool:
    """Return True only for text/html responses."""
    content_type = response.headers.get("content-type", "")
    return "text/html" in content_type


def fetch_page(
    url: str, session: requests.Session
) -> Optional[tuple[requests.Response, BeautifulSoup]]:
    """Fetch a page and return (response, soup). Returns None on error or auth wall."""
    try:
        time.sleep(DELAY_SECONDS)
        response = session.get(url, timeout=TIMEOUT_SECONDS, allow_redirects=True)
        if response.status_code != 200:
            logger.warning(f"Non-200 ({response.status_code}) for {url}")
            return None
        if not _is_html_response(response):
            logger.debug(f"Skipping non-HTML response for {url}")
            return None
        soup = BeautifulSoup(response.text, "html.parser")
        if is_auth_redirect(response, url, soup):
            logger.warning(f"Auth wall at {url}, skipping")
            return None
        return response, soup
    except requests.RequestException as exc:
        logger.warning(f"Request failed for {url}: {exc}")
        return None


def collect_links(
    soup: BeautifulSoup, base_url: str, base_host: str
) -> set[tuple[str, str]]:
    """Return URL-deduplicated set of (url, anchor_text) for same-host links.

    When the same URL appears multiple times with different anchor text, only
    the first-encountered anchor text is kept.
    """
    seen: dict[str, str] = {}
    for tag in soup.find_all("a", href=True):
        url = normalize_url(tag["href"], base_url)
        if url and is_same_host(url, base_host) and url not in seen:
            seen[url] = tag.get_text(strip=True)
    return set(seen.items())


def lightweight_fetch(
    url: str, session: requests.Session
) -> tuple[Optional[str], list[str]]:
    """Fetch a page and extract only its title and H1/H2 headings."""
    try:
        time.sleep(DELAY_SECONDS)
        response = session.get(url, timeout=TIMEOUT_SECONDS, allow_redirects=True)
        if response.status_code != 200:
            return None, []
        if not _is_html_response(response):
            logger.debug(f"Skipping non-HTML response for {url}")
            return None, []
        soup = BeautifulSoup(response.text, "html.parser")
        if is_auth_redirect(response, url, soup):
            return None, []
        title_tag = soup.find("title")
        title = title_tag.get_text(strip=True) if title_tag else None
        headings = [h.get_text(strip=True) for h in soup.find_all(["h1", "h2"])]
        return title, headings
    except (requests.RequestException, ValueError) as exc:
        logger.debug(f"lightweight_fetch failed for {url}: {exc}")
        return None, []


def crawl(domain: str, session: Optional[requests.Session] = None) -> list[CrawledLink]:
    """
    Crawl a university domain up to depth 2.

    Establishes crawl scope from the FINAL homepage URL (after redirects) so that
    apex->www or www->apex canonical redirects are handled correctly.

    Phase 1: fetch homepage + depth-1 pages to collect internal links.
    Phase 2: lightweight-fetch depth-2 candidates not already visited.
    Returns a deduplicated list of CrawledLink enriched with title and headings.
    """
    if session is None:
        session = make_session()

    # Depth 0: homepage — derive canonical host from response URL after redirects
    result = fetch_page(domain, session)
    if not result:
        logger.error(f"Could not fetch homepage: {domain}")
        return []
    homepage_response, homepage_soup = result
    canonical_domain = homepage_response.url.rstrip("/")
    base_host = get_host(homepage_response.url)  # use post-redirect host

    depth1_links = collect_links(homepage_soup, canonical_domain, base_host)

    # Depth 1: fetch each depth-1 page to collect depth-2 links
    visited: dict[str, tuple[Optional[str], list[str]]] = {}
    depth2_raw: set[tuple[str, str]] = set()
    for url, anchor in depth1_links:
        page_result = fetch_page(url, session)
        if not page_result:
            continue
        _, soup = page_result
        title_tag = soup.find("title")
        title = title_tag.get_text(strip=True) if title_tag else None
        headings = [h.get_text(strip=True) for h in soup.find_all(["h1", "h2"])]
        visited[url] = (title, headings)
        depth2_raw |= collect_links(soup, url, base_host)

    # Assemble depth-1 candidates
    candidates: dict[str, tuple[str, Optional[str], list[str]]] = {}
    for url, anchor in depth1_links:
        title, headings = visited.get(url, (None, []))
        candidates[url] = (anchor, title, headings)

    # Depth 2: lightweight-fetch new candidates not already visited
    for url, anchor in depth2_raw:
        if url in candidates:
            continue
        title, headings = lightweight_fetch(url, session)
        if title is not None:
            candidates[url] = (anchor, title, headings)

    return [
        CrawledLink(url=url, anchor_text=anchor, page_title=title, headings=headings)
        for url, (anchor, title, headings) in candidates.items()
    ]
