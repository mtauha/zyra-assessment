# University ETL Pipeline

A CLI-driven ETL pipeline that, given a university domain, automatically discovers Admissions and Tuition/Cost pages and extracts structured data into a validated JSON file.

## Installation

**Requirements:** Python 3.11+

```bash
pip install -r requirements.txt
cp .env.example .env
# Open .env and set GEMINI_API_KEY to your Gemini API key
```

Get a free Gemini API key at: https://aistudio.google.com/app/apikey

## Run

```bash
python main.py --domain https://www.bucknell.edu
```

Output is written to `output/<domain_slug>.json`.

## Run Tests

```bash
pytest -v
```

---

## Overall Approach

Two-stage pipeline:

**Stage 1 — Discovery**
1. Crawl the domain homepage; establish canonical crawl scope from the final redirect URL
2. Fetch depth-1 pages; collect depth-2 links; lightweight-fetch depth-2 candidates for title/headings
3. Score candidates with a deterministic keyword scorer (URL path, anchor text, title, headings) + denylist
4. Ask Gemini to rank the top-2 shortlisted candidates per category (schema-enforced, retried on rate limits)
5. Fall back to the highest-scoring heuristic candidate if Gemini abstains for a category

**Stage 2 — Extraction**
1. For each discovered page, fetch HTML with auth detection (redirect URL patterns + password input check)
2. Clean: strip nav/scripts, selectively preserve relevant footers, convert tables to markdown, preserve headings
3. Ask Gemini to extract into a category-specific schema with retry (`AdmissionsExtraction` or `TuitionExtraction`)
4. Accumulate results across multiple pages per category; deep-merge overview fields
5. Write validated `UniversityData` to `output/<slug>.json`

---

## Key Design Decisions

### Hybrid Discovery (Heuristic + LLM)
Pure LLM discovery is expensive and non-deterministic. Pure keyword matching is brittle. The hybrid: keyword scorer with denylist (athletics, alumni, giving…) shortlists candidates; LLM ranks up to top-2 per category; heuristic fallback when LLM abstains. `provenance` field tracks which path fired.

### Schema-Enforced LLM Outputs
All Gemini calls use `response_mime_type="application/json"` + `response_schema=<PydanticModel>`. Pydantic re-validates on receipt via `_parse_llm_response()`. Every LLM response shape is defined in `pipeline/models.py`.

### Retry + Backoff for Gemini Calls
All LLM call sites use `_gemini_with_retry()` with exponential backoff. `ValidationError` is not retried (schema mismatch is deterministic). Transient errors (rate limits, 503) get up to 2 retries.

### Category-Specific Extraction Schemas
Each page receives a focused schema matching its category: `AdmissionsExtraction` or `TuitionExtraction`. Multiple pages per category have their lists accumulated, not overwritten. Overview is deep-merged field-by-field (including `Location` and `Contact` sub-objects).

### Canonical Redirect Scope
Crawl scope is established from the homepage's final response URL after redirects, not the input domain string. This handles apex↔www redirects correctly.

### Auth Detection at Both Stages
`is_auth_redirect()` is shared between the crawler and extractor. It checks redirect URL path patterns and password inputs in HTML before any page is cleaned or sent to Gemini.

---

## Assumptions & Limitations

- **JavaScript rendering not supported** — pages requiring JS return partial data
- **PDF extraction not implemented** — tuition/admissions in PDFs is ignored
- **Crawl depth is 2 from the homepage** — pages buried deeper will not be found
- **Same canonical-host scope** — subdomains like `athletics.bucknell.edu` are excluded
- **Auth detection is heuristic** — JS-rendered login forms may not be caught
- **`TuitionItem.cost` is `int`** — non-numeric values ("Contact for pricing") return `null`
- **Gemini free tier** — ~5 API calls per university; rate limits apply for bulk runs

---

## How LLM Is Used

| Stage | Purpose | Response Schema |
|---|---|---|
| Discovery | Rank shortlisted candidate URLs by relevance | `DiscoveryResponse` |
| Extraction — admissions page(s) | Extract deadlines + contact info | `AdmissionsExtraction` |
| Extraction — tuition page(s) | Extract cost breakdown + contact info | `TuitionExtraction` |

Model: `gemini-1.5-flash` (free tier). Up to ~5 Gemini API calls per university domain.
