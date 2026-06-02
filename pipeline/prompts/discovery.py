from pipeline.models import CrawledLink


def build_discovery_prompt(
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
