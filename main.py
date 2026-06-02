import argparse
import logging
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

from pipeline.crawler import crawl
from pipeline.discoverer import discover
from pipeline.extractor import extract

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def slugify(domain: str) -> str:
    """Convert a domain URL to a safe filename slug."""
    return urlparse(domain).netloc.replace(".", "_")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="University ETL pipeline")
    parser.add_argument(
        "--domain",
        required=True,
        help="University domain URL (e.g. https://www.bucknell.edu)",
    )
    args = parser.parse_args(argv)

    if not os.environ.get("GEMINI_API_KEY"):
        logger.error("GEMINI_API_KEY not set. Add it to .env or environment.")
        return 1

    domain = args.domain.rstrip("/")
    logger.info(f"Starting ETL for: {domain}")

    # Stage 1: Crawl + Discover
    logger.info("Stage 1: Crawling...")
    links = crawl(domain)
    logger.info(f"Collected {len(links)} candidate links")

    logger.info("Stage 1: Discovering relevant pages...")
    discovered = discover(links)

    if not discovered:
        logger.error("No relevant pages discovered.")
        return 1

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

    # Stage 2: Extract
    logger.info("Stage 2: Extracting structured data...")
    result = extract(discovered)

    # Write output
    Path("output").mkdir(exist_ok=True)
    slug = slugify(domain)
    output_path = Path("output") / f"{slug}.json"
    output_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")

    # Summary
    name = result.overview.university_name if result.overview else "Unknown"
    print(f"\n{'=' * 50}")
    print(f"University   : {name}")
    print(f"Tuition items: {len(result.tuition_breakdown)}")
    print(f"Deadlines    : {len(result.admission_deadlines)}")
    print(f"Pages scraped: {len(result.page_metadata)}")
    print(f"Output       : {output_path}")
    print(f"{'=' * 50}\n")

    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
