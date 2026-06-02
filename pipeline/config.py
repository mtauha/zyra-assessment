import os

# --- Gemini / LLM ---
GEMINI_API_KEY: str = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL: str = "gemini-2.5-flash"
GEMINI_RETRY_COUNT: int = 2
GEMINI_RETRY_BACKOFF: float = 5.0   # seconds; doubles on each retry

# --- Crawling ---
CRAWL_DELAY: float = 1.0             # polite delay between requests (seconds)
CRAWL_TIMEOUT: int = 10              # HTTP request timeout (seconds)
CRAWL_USER_AGENT: str = "Mozilla/5.0 (compatible; UniversityETL/1.0)"
CRAWL_MAX_DEPTH1_PAGES: int = 50     # max depth-1 pages to full-fetch
CRAWL_MAX_DEPTH2_FETCHES: int = 100  # max depth-2 pages to lightweight-fetch

# --- Discovery ---
DISCOVERY_CONFIDENCE_THRESHOLD: float = 0.5  # minimum LLM confidence to keep a page
DISCOVERY_KEYWORD_SCORE_THRESHOLD: int = 2   # minimum keyword score to shortlist a link
DISCOVERY_MAX_PAGES_PER_CATEGORY: int = 2    # top-N pages per category sent to extraction

# --- Extraction ---
EXTRACTION_MAX_CONTENT_CHARS: int = 32_000   # max cleaned page content sent to LLM (~8k tokens)

# --- Prompts ---
from pipeline.prompts.extraction import EXTRACTION_PROMPT
from pipeline.prompts.discovery import build_discovery_prompt

__all__ = [
    "GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_RETRY_COUNT", "GEMINI_RETRY_BACKOFF",
    "CRAWL_DELAY", "CRAWL_TIMEOUT", "CRAWL_USER_AGENT",
    "CRAWL_MAX_DEPTH1_PAGES", "CRAWL_MAX_DEPTH2_FETCHES",
    "DISCOVERY_CONFIDENCE_THRESHOLD", "DISCOVERY_KEYWORD_SCORE_THRESHOLD",
    "DISCOVERY_MAX_PAGES_PER_CATEGORY",
    "EXTRACTION_MAX_CONTENT_CHARS",
    "EXTRACTION_PROMPT", "build_discovery_prompt",
]
