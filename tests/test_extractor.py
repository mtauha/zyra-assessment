import pytest
from bs4 import BeautifulSoup

from pipeline.extractor import _table_to_markdown, clean_page, _merge_overview, _merge_location, _merge_contact
from schema import Overview, Location, Contact


def test_table_to_markdown_basic():
    html = """
    <table>
      <tr><th>Fee Type</th><th>Cost</th></tr>
      <tr><td>Tuition</td><td>$60,000</td></tr>
      <tr><td>Room &amp; Board</td><td>$15,000</td></tr>
    </table>
    """
    soup = BeautifulSoup(html, "html.parser")
    result = _table_to_markdown(soup.find("table"))
    assert "Fee Type" in result
    assert "Tuition" in result
    assert "|" in result
    assert "---" in result


def test_table_to_markdown_empty_returns_empty():
    html = "<table></table>"
    soup = BeautifulSoup(html, "html.parser")
    assert _table_to_markdown(soup.find("table")) == ""


def test_clean_page_strips_scripts_and_nav():
    html = """
    <html><body>
      <script>alert('xss')</script>
      <nav><a href="/">Home</a></nav>
      <main><h1>Tuition</h1><p>In-state tuition is $10,000 per year.</p></main>
    </body></html>
    """
    soup = BeautifulSoup(html, "html.parser")
    result = clean_page(soup)
    assert "alert" not in result
    assert "Home" not in result
    assert "Tuition" in result
    assert "In-state tuition" in result


def test_clean_page_preserves_headings_with_markdown_prefix():
    html = "<html><body><h1>Admissions Deadlines</h1><h2>Fall 2026</h2><h3>Early Decision</h3></body></html>"
    soup = BeautifulSoup(html, "html.parser")
    result = clean_page(soup)
    assert "# Admissions Deadlines" in result
    assert "## Fall 2026" in result
    assert "### Early Decision" in result


def test_clean_page_preserves_tables_as_markdown():
    html = """
    <html><body>
      <h1>Tuition</h1>
      <table>
        <tr><th>Type</th><th>Cost</th></tr>
        <tr><td>In-state</td><td>$10,000</td></tr>
      </table>
    </body></html>
    """
    soup = BeautifulSoup(html, "html.parser")
    result = clean_page(soup)
    assert "In-state" in result
    assert "|" in result


def test_clean_page_preserves_footer_with_contact_info():
    """Footer containing relevant keywords (phone, email, address) must be kept."""
    html = """
    <html><body>
      <main><h1>Admissions</h1></main>
      <footer>
        <p>Contact admissions: 570-577-1101</p>
        <p>admissions@bucknell.edu</p>
      </footer>
    </body></html>
    """
    soup = BeautifulSoup(html, "html.parser")
    result = clean_page(soup)
    assert "570-577-1101" in result or "admissions@bucknell.edu" in result


def test_clean_page_strips_footer_without_relevant_keywords():
    html = """
    <html><body>
      <main><h1>Tuition</h1><p>Cost is $50,000</p></main>
      <footer><p>Copyright 2026 Bucknell University. All rights reserved.</p></footer>
    </body></html>
    """
    soup = BeautifulSoup(html, "html.parser")
    result = clean_page(soup)
    assert "Copyright" not in result


def test_clean_page_truncates_to_max_chars():
    long_text = "This is a paragraph about admissions. " * 2000
    html = f"<html><body><p>{long_text}</p></body></html>"
    soup = BeautifulSoup(html, "html.parser")
    result = clean_page(soup)
    from pipeline.config import EXTRACTION_MAX_CONTENT_CHARS as MAX_CONTENT_CHARS
    assert len(result) <= MAX_CONTENT_CHARS + 100


# --- Deep merge tests ---

def test_merge_location_fills_missing_fields_from_b():
    a = Location(city="Lewisburg")           # has city, no state/country
    b = Location(state="PA", country="USA")   # has state+country, no city
    merged = _merge_location(a, b)
    assert merged.city == "Lewisburg"   # from a
    assert merged.state == "PA"         # from b (a had None)
    assert merged.country == "USA"      # from b (a had None)


def test_merge_location_a_wins_when_both_set():
    a = Location(city="City A", state="SA")
    b = Location(city="City B", state="SB")
    merged = _merge_location(a, b)
    assert merged.city == "City A"
    assert merged.state == "SA"


def test_merge_location_none_a_returns_b():
    b = Location(city="Lewisburg", state="PA")
    assert _merge_location(None, b).city == "Lewisburg"


def test_merge_contact_fills_missing_fields_from_b():
    a = Contact(phone="570-577-2000")    # has phone, no email
    b = Contact(email="admissions@test.edu")  # has email, no phone
    merged = _merge_contact(a, b)
    assert merged.phone == "570-577-2000"
    assert merged.email == "admissions@test.edu"


def test_merge_overview_deep_merges_location():
    """Partial location from a must be supplemented by b's fields, not replaced wholesale."""
    a = Overview(university_name="Bucknell", location=Location(city="Lewisburg"))
    b = Overview(university_name="Other",    location=Location(state="PA", country="USA"),
                 contact=Contact(phone="570-577-2000"))
    merged = _merge_overview(a, b)
    assert merged.university_name == "Bucknell"  # from a
    assert merged.location.city == "Lewisburg"   # from a's location
    assert merged.location.state == "PA"         # filled from b's location
    assert merged.contact.phone == "570-577-2000"  # from b (a had no contact)


def test_merge_overview_none_a_returns_b():
    b = Overview(university_name="Bucknell")
    assert _merge_overview(None, b).university_name == "Bucknell"


def test_merge_overview_none_b_returns_a():
    a = Overview(university_name="Bucknell")
    assert _merge_overview(a, None).university_name == "Bucknell"


def test_merge_overview_both_none_returns_none():
    assert _merge_overview(None, None) is None


import os
from unittest.mock import MagicMock, patch

from pipeline.extractor import extract
from pipeline.models import AdmissionsExtraction, DiscoveredPage, TuitionExtraction
from schema import AdmissionDeadline, DeadlineType, TuitionItem, Overview


ADMISSIONS_PAGE = DiscoveredPage(
    url="https://example.com/admissions/deadlines",
    category="admissions",
    confidence=0.9,
    reason="Explicit deadlines URL",
    provenance="llm",
)

ADMISSIONS_PAGE_2 = DiscoveredPage(
    url="https://example.com/admissions/transfer",
    category="admissions",
    confidence=0.75,
    reason="Transfer admissions",
    provenance="llm",
)

TUITION_PAGE = DiscoveredPage(
    url="https://example.com/tuition",
    category="tuition",
    confidence=0.85,
    reason="Tuition page",
    provenance="llm",
)

AUTH_PAGE = DiscoveredPage(
    url="https://example.com/apply/portal",
    category="admissions",
    confidence=0.6,
    reason="Apply portal",
    provenance="llm",
)

HOMEPAGE_HTML = """
<html>
<head><title>Test University</title></head>
<body>
  <h1>Welcome to Test University</h1>
  <p>Test University offers excellent programs in admissions and financial aid.</p>
  <p>Our tuition fees are competitive. Apply by the deadline for early decision.</p>
  <p>Contact our admissions office for more information about cost of attendance.</p>
</body>
</html>
"""

AUTH_HTML = """
<html><body>
<form><input type="password" name="pass"/><input type="text" name="user"/></form>
</body></html>
"""


def _make_mock_http(html: str, url: str, status: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    resp.text = html
    resp.url = url
    resp.history = []
    return resp


@patch("pipeline.extractor.time.sleep")
@patch("pipeline.extractor.genai.Client")
@patch("pipeline.extractor.requests.get")
def test_extract_admissions_page(mock_get, mock_client_cls, mock_sleep):
    mock_get.return_value = _make_mock_http(HOMEPAGE_HTML, ADMISSIONS_PAGE.url)

    mock_client = MagicMock()
    mock_client_cls.return_value = mock_client
    admissions_data = AdmissionsExtraction(
        overview=Overview(university_name="Test University"),
        admission_deadlines=[AdmissionDeadline(
            deadline_type=DeadlineType.EARLY_DECISION,
            deadline_date="November 1",
            notes=None,
        )],
    )
    mock_llm_resp = MagicMock()
    mock_llm_resp.text = admissions_data.model_dump_json()
    mock_client.models.generate_content.return_value = mock_llm_resp

    with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
        result = extract([ADMISSIONS_PAGE])

    assert result.overview.university_name == "Test University"
    assert len(result.admission_deadlines) == 1
    assert result.admission_deadlines[0].deadline_type == DeadlineType.EARLY_DECISION
    assert len(result.page_metadata) == 1
    assert result.page_metadata[0].url == ADMISSIONS_PAGE.url
    assert result.page_metadata[0].status_code == "200"


@patch("pipeline.extractor.time.sleep")
@patch("pipeline.extractor.genai.Client")
@patch("pipeline.extractor.requests.get")
def test_extract_tuition_page(mock_get, mock_client_cls, mock_sleep):
    mock_get.return_value = _make_mock_http(HOMEPAGE_HTML, TUITION_PAGE.url)

    mock_client = MagicMock()
    mock_client_cls.return_value = mock_client
    tuition_data = TuitionExtraction(
        overview=Overview(university_name="Test University"),
        tuition_breakdown=[
            TuitionItem(fee_type="In-State Tuition", cost=10000, currency="USD"),
            TuitionItem(fee_type="Out-of-State Tuition", cost=25000, currency="USD"),
        ],
    )
    mock_llm_resp = MagicMock()
    mock_llm_resp.text = tuition_data.model_dump_json()
    mock_client.models.generate_content.return_value = mock_llm_resp

    with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
        result = extract([TUITION_PAGE])

    assert len(result.tuition_breakdown) == 2
    assert result.tuition_breakdown[0].cost == 10000
    assert result.tuition_breakdown[0].currency == "USD"


@patch("pipeline.extractor.time.sleep")
@patch("pipeline.extractor.requests.get")
def test_extract_skips_auth_page(mock_get, mock_sleep):
    """Pages with password inputs must be skipped — not sent to Gemini."""
    mock_get.return_value = _make_mock_http(AUTH_HTML, AUTH_PAGE.url)

    with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
        with patch("pipeline.extractor.genai.Client") as mock_client_cls:
            result = extract([AUTH_PAGE])
            # Gemini must not be called for auth pages
            mock_client_cls.return_value.models.generate_content.assert_not_called()

    assert result.page_metadata == []


@patch("pipeline.extractor.time.sleep")
@patch("pipeline.extractor.genai.Client")
@patch("pipeline.extractor.requests.get")
def test_extract_accumulates_multiple_admissions_pages(mock_get, mock_client_cls, mock_sleep):
    """Multiple admissions pages must have their deadlines merged, not overwritten."""
    mock_get.side_effect = lambda url, **kwargs: _make_mock_http(HOMEPAGE_HTML, url)

    mock_client = MagicMock()
    mock_client_cls.return_value = mock_client

    page1_data = AdmissionsExtraction(
        admission_deadlines=[AdmissionDeadline(
            deadline_type=DeadlineType.EARLY_DECISION,
            deadline_date="November 1",
        )],
    )
    page2_data = AdmissionsExtraction(
        admission_deadlines=[AdmissionDeadline(
            deadline_type=DeadlineType.TRANSFER_ADMISSION,
            deadline_date="March 1",
        )],
    )

    call_count = 0
    def fake_llm(model, contents, config):
        nonlocal call_count
        resp = MagicMock()
        resp.text = page1_data.model_dump_json() if call_count == 0 else page2_data.model_dump_json()
        call_count += 1
        return resp
    mock_client.models.generate_content.side_effect = fake_llm

    with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
        result = extract([ADMISSIONS_PAGE, ADMISSIONS_PAGE_2])

    assert len(result.admission_deadlines) == 2
    types_found = {d.deadline_type for d in result.admission_deadlines}
    assert DeadlineType.EARLY_DECISION in types_found
    assert DeadlineType.TRANSFER_ADMISSION in types_found


@patch("pipeline.extractor.time.sleep")
@patch("pipeline.extractor.genai.Client")
@patch("pipeline.extractor.requests.get")
def test_extract_merges_overview_deep(mock_get, mock_client_cls, mock_sleep):
    """Overview from admissions (city only) + tuition (state+country) must deep-merge."""
    mock_get.side_effect = lambda url, **kwargs: _make_mock_http(HOMEPAGE_HTML, url)

    mock_client = MagicMock()
    mock_client_cls.return_value = mock_client
    from schema import Location, Contact

    admissions_data = AdmissionsExtraction(
        overview=Overview(
            university_name="Test University",
            location=Location(city="Lewisburg"),
        ),
    )
    tuition_data = TuitionExtraction(
        overview=Overview(
            location=Location(state="PA", country="USA"),
            contact=Contact(phone="570-577-2000"),
        ),
        tuition_breakdown=[TuitionItem(fee_type="Tuition", cost=60000, currency="USD")],
    )

    call_count = 0
    def fake_llm(model, contents, config):
        nonlocal call_count
        resp = MagicMock()
        resp.text = admissions_data.model_dump_json() if call_count == 0 else tuition_data.model_dump_json()
        call_count += 1
        return resp
    mock_client.models.generate_content.side_effect = fake_llm

    with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
        result = extract([ADMISSIONS_PAGE, TUITION_PAGE])

    assert result.overview.university_name == "Test University"
    assert result.overview.location.city == "Lewisburg"  # from admissions
    assert result.overview.location.state == "PA"        # filled from tuition
    assert result.overview.contact.phone == "570-577-2000"


@patch("pipeline.extractor.time.sleep")
@patch("pipeline.extractor.requests.get")
def test_extract_skips_page_on_non_200(mock_get, mock_sleep):
    resp = MagicMock()
    resp.status_code = 404
    mock_get.return_value = resp

    with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}):
        result = extract([ADMISSIONS_PAGE])

    assert result.overview is None
    assert result.admission_deadlines == []
    assert result.page_metadata == []
