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


from unittest.mock import MagicMock, patch, call
from pipeline.discoverer import discover
from pipeline.models import DiscoveredPage, DiscoveryResponse


@patch("pipeline.discoverer.genai.Client")
def test_discover_uses_llm_result_when_confident(mock_client_cls):
    mock_client = MagicMock()
    mock_client_cls.return_value = mock_client

    llm_pages = DiscoveryResponse(pages=[
        DiscoveredPage(
            url=ADMISSIONS_LINK.url,
            category="admissions",
            confidence=0.9,
            reason="Explicit admissions deadlines URL",
            provenance="llm",
        ),
        DiscoveredPage(
            url=TUITION_LINK.url,
            category="tuition",
            confidence=0.85,
            reason="Tuition and fees page",
            provenance="llm",
        ),
    ])
    mock_llm_response = MagicMock()
    mock_llm_response.text = llm_pages.model_dump_json()
    mock_client.models.generate_content.return_value = mock_llm_response

    with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
        results = discover([ADMISSIONS_LINK, TUITION_LINK, IRRELEVANT_LINK])

    admissions = [p for p in results if p.category == "admissions"]
    tuition = [p for p in results if p.category == "tuition"]
    assert len(admissions) >= 1
    assert admissions[0].provenance == "llm"
    assert admissions[0].confidence == 0.9
    assert len(tuition) >= 1
    assert tuition[0].provenance == "llm"


@patch("pipeline.discoverer.genai.Client")
def test_discover_returns_up_to_two_per_category(mock_client_cls):
    """discover() returns at most MAX_PAGES_PER_CATEGORY pages per category."""
    mock_client = MagicMock()
    mock_client_cls.return_value = mock_client

    llm_pages = DiscoveryResponse(pages=[
        DiscoveredPage(url="https://example.com/admissions/deadlines",
                       category="admissions", confidence=0.9,
                       reason="Deadlines", provenance="llm"),
        DiscoveredPage(url="https://example.com/admissions/transfer",
                       category="admissions", confidence=0.75,
                       reason="Transfer", provenance="llm"),
        DiscoveredPage(url="https://example.com/admissions/freshman",
                       category="admissions", confidence=0.6,
                       reason="Freshman", provenance="llm"),
    ])
    mock_llm_response = MagicMock()
    mock_llm_response.text = llm_pages.model_dump_json()
    mock_client.models.generate_content.return_value = mock_llm_response

    link_d = CrawledLink(url="https://example.com/admissions/deadlines",
                         anchor_text="Deadlines", page_title="Deadlines",
                         headings=["Admissions Deadlines"])
    link_t = CrawledLink(url="https://example.com/admissions/transfer",
                         anchor_text="Transfer Admissions", page_title="Transfer",
                         headings=["Transfer Admission"])
    link_f = CrawledLink(url="https://example.com/admissions/freshman",
                         anchor_text="Freshman Admissions", page_title="Freshman",
                         headings=["First Year Admissions"])

    with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
        results = discover([link_d, link_t, link_f])

    from pipeline.config import DISCOVERY_MAX_PAGES_PER_CATEGORY as MAX_PAGES_PER_CATEGORY
    admissions = [p for p in results if p.category == "admissions"]
    assert len(admissions) <= MAX_PAGES_PER_CATEGORY


@patch("pipeline.discoverer.time.sleep")
@patch("pipeline.discoverer.genai.Client")
def test_discover_retries_on_transient_error(mock_client_cls, mock_sleep):
    mock_client = MagicMock()
    mock_client_cls.return_value = mock_client

    success_response = MagicMock()
    success_response.text = DiscoveryResponse(pages=[
        DiscoveredPage(url=ADMISSIONS_LINK.url, category="admissions",
                       confidence=0.9, reason="OK", provenance="llm"),
    ]).model_dump_json()

    # Fail once, then succeed
    mock_client.models.generate_content.side_effect = [
        Exception("503 rate limit"),
        success_response,
    ]

    with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
        results = discover([ADMISSIONS_LINK])

    admissions = [p for p in results if p.category == "admissions"]
    assert len(admissions) == 1
    assert admissions[0].provenance == "llm"
    assert mock_client.models.generate_content.call_count == 2


@patch("pipeline.discoverer.genai.Client")
def test_discover_falls_back_to_heuristic_when_llm_abstains(mock_client_cls):
    mock_client = MagicMock()
    mock_client_cls.return_value = mock_client
    mock_llm_response = MagicMock()
    mock_llm_response.text = DiscoveryResponse(pages=[]).model_dump_json()
    mock_client.models.generate_content.return_value = mock_llm_response

    with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
        results = discover([ADMISSIONS_LINK, IRRELEVANT_LINK])

    admissions = [p for p in results if p.category == "admissions"]
    assert len(admissions) == 1
    assert admissions[0].provenance == "heuristic_fallback"
    assert admissions[0].url == ADMISSIONS_LINK.url


@patch("pipeline.discoverer.genai.Client")
def test_discover_returns_empty_when_no_candidates_and_llm_fails(mock_client_cls):
    mock_client = MagicMock()
    mock_client_cls.return_value = mock_client
    mock_client.models.generate_content.side_effect = Exception("API error")

    with patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
        results = discover([IRRELEVANT_LINK])

    assert results == []
