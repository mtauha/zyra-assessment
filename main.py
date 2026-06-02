import argparse
import json
import logging
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from dotenv import load_dotenv

from pipeline.crawler import crawl
from pipeline.discoverer import discover
from pipeline.extractor import extract
from pipeline.models import QualityIssue
from pipeline.validator import validate

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def slugify(domain: str) -> str:
    return urlparse(domain).netloc.replace(".", "_")


@dataclass
class _DomainResult:
    domain: str
    slug: str
    status: Literal["ok", "failed"]
    pages: int = 0
    issues: list[QualityIssue] = field(default_factory=list)
    error: str = ""
    missing_categories: set[str] = field(default_factory=set)


def _collect_domains(args) -> list[str]:
    domains: list[str] = list(args.domain or [])
    if args.domains_file:
        text = Path(args.domains_file).read_text(encoding="utf-8")
        for line in text.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                domains.append(line)
    seen: set[str] = set()
    deduped: list[str] = []
    for d in domains:
        d = d.rstrip("/")
        if d not in seen:
            seen.add(d)
            deduped.append(d)
    return deduped


def _run_domain(domain: str) -> _DomainResult:
    slug = slugify(domain)
    logger.info(f"Starting ETL for: {domain}")

    logger.info("Stage 1: Crawling...")
    links = crawl(domain)
    logger.info(f"Collected {len(links)} candidate links")

    logger.info("Stage 1: Discovering relevant pages...")
    discovered = discover(links)

    if not discovered:
        logger.error("No relevant pages discovered.")
        return _DomainResult(domain=domain, slug=slug, status="failed",
                             error="No relevant pages discovered")

    found_categories = {p.category for p in discovered}
    missing = {"admissions", "tuition"} - found_categories

    for page in discovered:
        try:
            confidence_str = f"{page.confidence:.2f}"
        except (TypeError, ValueError):
            confidence_str = str(page.confidence)
        logger.info(
            f"  [{page.category}] {page.url} "
            f"(confidence={confidence_str}, provenance={page.provenance})"
        )
    if missing:
        logger.warning(f"No pages found for: {', '.join(sorted(missing))}")

    logger.info("Stage 2: Extracting structured data...")
    result = extract(discovered)

    issues = validate(result)
    for issue in issues:
        if issue.severity.value == "error":
            logger.error(f"Quality [{issue.field}]: {issue.message}")
        else:
            logger.warning(f"Quality [{issue.field}]: {issue.message}")

    Path("output").mkdir(exist_ok=True)

    output_path = Path("output") / f"{slug}.json"
    output_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    now = datetime.now()
    timestamp = now.strftime("%Y%m%d_%H%M%S")
    report_path = Path("output") / f"{slug}_quality_{timestamp}.json"
    report_data = {
        "domain": domain,
        "generated_at": now.isoformat(timespec="seconds"),
        "issues": [issue.model_dump() for issue in issues],
    }
    report_path.write_text(json.dumps(report_data, indent=2), encoding="utf-8")

    return _DomainResult(
        domain=domain,
        slug=slug,
        status="ok",
        pages=len(result.page_metadata),
        issues=issues,
        missing_categories=missing,
    )


def _print_batch_summary(results: list[_DomainResult]) -> None:
    n = len(results)
    print(f"\n{'=' * 50}")
    print(f"Batch Summary ({n} domain{'s' if n != 1 else ''})")
    print(f"{'=' * 50}")
    for r in results:
        if r.status == "failed":
            print(f"  {r.slug:<22} FAILED  {r.error}")
        else:
            errors = sum(1 for i in r.issues if i.severity.value == "error")
            warnings = sum(1 for i in r.issues if i.severity.value == "warning")
            print(
                f"  {r.slug:<22} OK      {r.pages} pages  "
                f"{errors} error{'s' if errors != 1 else ''}  "
                f"{warnings} warning{'s' if warnings != 1 else ''}"
            )
    print(f"{'=' * 50}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="University ETL pipeline")
    parser.add_argument(
        "--domain",
        action="append",
        metavar="URL",
        help="University domain URL (repeatable)",
    )
    parser.add_argument(
        "--domains-file",
        metavar="FILE",
        help="Path to a file with one domain URL per line (blank lines and # comments ignored)",
    )
    args = parser.parse_args(argv)

    if not os.environ.get("GEMINI_API_KEY"):
        logger.error("GEMINI_API_KEY not set. Add it to .env or environment.")
        return 1

    try:
        domains = _collect_domains(args)
    except FileNotFoundError as exc:
        logger.error(f"Cannot read domains file: {exc}")
        return 1
    if not domains:
        parser.error("Provide at least one --domain URL or --domains-file path.")

    results: list[_DomainResult] = []
    for domain in domains:
        try:
            results.append(_run_domain(domain))
        except Exception as exc:
            logger.error(f"Unhandled error for {domain}: {exc}")
            results.append(_DomainResult(
                domain=domain,
                slug=slugify(domain),
                status="failed",
                error=str(exc),
            ))

    _print_batch_summary(results)

    failed = any(r.status == "failed" for r in results)
    has_errors = any(
        any(i.severity.value == "error" for i in r.issues)
        for r in results if r.status == "ok"
    )
    has_missing = any(r.missing_categories for r in results if r.status == "ok")
    return 1 if (failed or has_errors or has_missing) else 0


if __name__ == "__main__":
    sys.exit(main())
