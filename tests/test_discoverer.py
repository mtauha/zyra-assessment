from pipeline.discoverer import keyword_score, shortlist_candidates
from pipeline.models import CrawledLink


ADMISSIONS_LINK = CrawledLink(
    url="https://www.bucknell.edu/admissions-aid/admissions-dates-deadlines",
    anchor_text="Admissions Dates & Deadlines",
    page_title="Admissions Dates and Deadlines | Bucknell",
    headings=["Admissions Deadlines", "Important Dates"],
)

TUITION_LINK = CrawledLink(
    url="https://www.bucknell.edu/admissions-aid/tuition-fees-financial-aid",
    anchor_text="Tuition, Fees & Financial Aid",
    page_title="Tuition, Fees and Financial Aid | Bucknell",
    headings=["Cost of Attendance"],
)

IRRELEVANT_LINK = CrawledLink(
    url="https://www.bucknell.edu/about/history",
    anchor_text="Our History",
    page_title="History of Bucknell University",
    headings=["Founded in 1846"],
)

ATHLETICS_LINK = CrawledLink(
    url="https://www.bucknell.edu/athletics/fees",
    anchor_text="Athletics Fees",
    page_title="Athletics Fee Schedule",
    headings=["Sports Fees"],
)

WEAK_ADMISSIONS_LINK = CrawledLink(
    url="https://www.bucknell.edu/apply",
    anchor_text="Apply Now",
    page_title=None,
    headings=[],
)


def test_admissions_link_scores_high_for_admissions():
    score = keyword_score(ADMISSIONS_LINK, "admissions")
    assert score >= 4


def test_tuition_link_scores_high_for_tuition():
    score = keyword_score(TUITION_LINK, "tuition")
    assert score >= 4


def test_irrelevant_link_scores_zero_for_admissions():
    assert keyword_score(IRRELEVANT_LINK, "admissions") == 0


def test_irrelevant_link_scores_zero_for_tuition():
    assert keyword_score(IRRELEVANT_LINK, "tuition") == 0


def test_admissions_link_scores_lower_for_tuition():
    assert keyword_score(ADMISSIONS_LINK, "tuition") < keyword_score(ADMISSIONS_LINK, "admissions")


def test_denylist_excludes_athletics_from_shortlist():
    # ATHLETICS_LINK contains "fees" (tuition keyword) but "athletics" is denylisted
    candidates = shortlist_candidates([ATHLETICS_LINK, TUITION_LINK], "tuition")
    urls = [link.url for link, _ in candidates]
    assert ATHLETICS_LINK.url not in urls
    assert TUITION_LINK.url in urls


def test_shortlist_excludes_irrelevant_links():
    links = [ADMISSIONS_LINK, TUITION_LINK, IRRELEVANT_LINK]
    candidates = shortlist_candidates(links, "admissions")
    urls = [link.url for link, _ in candidates]
    assert IRRELEVANT_LINK.url not in urls


def test_shortlist_sorted_descending_by_score():
    links = [WEAK_ADMISSIONS_LINK, ADMISSIONS_LINK, IRRELEVANT_LINK]
    candidates = shortlist_candidates(links, "admissions")
    scores = [score for _, score in candidates]
    assert scores == sorted(scores, reverse=True)


def test_shortlist_empty_when_no_candidates_above_threshold():
    # IRRELEVANT_LINK scores 0, WEAK_ADMISSIONS_LINK may score 2 ("apply" URL + anchor = 4)
    # Only true irrelevant links should return empty
    links = [IRRELEVANT_LINK]
    candidates = shortlist_candidates(links, "admissions")
    assert candidates == []
