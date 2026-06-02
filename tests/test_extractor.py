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
    from pipeline.extractor import MAX_CONTENT_CHARS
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
