from unittest.mock import MagicMock, patch

import pytest
from bs4 import BeautifulSoup

from pipeline.crawler import (
    collect_links,
    crawl,
    is_auth_redirect,
    is_same_host,
    lightweight_fetch,
    normalize_url,
)


def test_normalize_url_relative_path():
    assert normalize_url("/admissions/", "https://www.bucknell.edu") == "https://www.bucknell.edu/admissions/"


def test_normalize_url_fragment_stripped():
    assert normalize_url("/page#section", "https://www.bucknell.edu") == "https://www.bucknell.edu/page"


def test_normalize_url_http_upgraded_to_https():
    result = normalize_url("http://www.bucknell.edu/page", "https://www.bucknell.edu")
    assert result == "https://www.bucknell.edu/page"


def test_normalize_url_mailto_returns_none():
    assert normalize_url("mailto:info@bucknell.edu", "https://www.bucknell.edu") is None


def test_normalize_url_javascript_returns_none():
    assert normalize_url("javascript:void(0)", "https://www.bucknell.edu") is None


def test_is_same_host_same_host():
    assert is_same_host("https://www.bucknell.edu/admissions/", "www.bucknell.edu") is True


def test_is_same_host_different_subdomain():
    assert is_same_host("https://athletics.bucknell.edu/", "www.bucknell.edu") is False


def test_is_same_host_different_domain():
    assert is_same_host("https://commonapp.org/apply", "www.bucknell.edu") is False


def test_is_auth_redirect_by_login_path():
    response = MagicMock()
    response.url = "https://www.bucknell.edu/login"
    response.history = [MagicMock()]
    assert is_auth_redirect(response, "https://www.bucknell.edu/admissions/") is True


def test_is_auth_redirect_by_sso_path():
    response = MagicMock()
    response.url = "https://www.bucknell.edu/sso/callback"
    response.history = [MagicMock()]
    assert is_auth_redirect(response, "https://www.bucknell.edu/admissions/") is True


def test_is_auth_redirect_password_input_in_html():
    html = '<html><body><form><input type="password" name="pass"/></form></body></html>'
    soup = BeautifulSoup(html, "html.parser")
    response = MagicMock()
    response.url = "https://www.bucknell.edu/admissions/"
    response.history = []
    assert is_auth_redirect(response, "https://www.bucknell.edu/admissions/", soup=soup) is True


def test_is_auth_redirect_clean_page_returns_false():
    html = "<html><body><h1>Admissions</h1><p>Apply here</p></body></html>"
    soup = BeautifulSoup(html, "html.parser")
    response = MagicMock()
    response.url = "https://www.bucknell.edu/admissions/"
    response.history = []
    assert is_auth_redirect(response, "https://www.bucknell.edu/admissions/", soup=soup) is False


def test_collect_links_returns_internal_only():
    html = """
    <html><body>
      <a href="/admissions/">Admissions</a>
      <a href="https://www.bucknell.edu/tuition">Tuition</a>
      <a href="https://external.com/page">External</a>
      <a href="mailto:info@bucknell.edu">Email</a>
    </body></html>
    """
    soup = BeautifulSoup(html, "html.parser")
    links = collect_links(soup, "https://www.bucknell.edu", "www.bucknell.edu")
    urls = {url for url, _ in links}
    assert "https://www.bucknell.edu/admissions/" in urls
    assert "https://www.bucknell.edu/tuition" in urls
    assert not any("external.com" in url for url in urls)
    assert not any("mailto" in url for url in urls)


def test_collect_links_deduplicates():
    html = """
    <html><body>
      <a href="/admissions/">Admissions</a>
      <a href="/admissions/">Admissions Again</a>
    </body></html>
    """
    soup = BeautifulSoup(html, "html.parser")
    links = collect_links(soup, "https://www.bucknell.edu", "www.bucknell.edu")
    urls = [url for url, _ in links]
    assert urls.count("https://www.bucknell.edu/admissions/") == 1


@patch("pipeline.crawler.time.sleep")
def test_lightweight_fetch_extracts_title_and_headings(mock_sleep):
    html = """
    <html>
    <head><title>Admissions Deadlines | Bucknell</title></head>
    <body>
      <h1>Admissions Deadlines</h1>
      <h2>Important Dates</h2>
    </body>
    </html>
    """
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.text = html
    mock_response.url = "https://www.bucknell.edu/admissions/"
    mock_response.history = []
    mock_response.headers = {"content-type": "text/html; charset=UTF-8"}
    mock_session.get.return_value = mock_response

    title, headings = lightweight_fetch("https://www.bucknell.edu/admissions/", mock_session)

    assert title == "Admissions Deadlines | Bucknell"
    assert "Admissions Deadlines" in headings
    assert "Important Dates" in headings


@patch("pipeline.crawler.time.sleep")
def test_lightweight_fetch_returns_none_on_non_200(mock_sleep):
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 404
    mock_session.get.return_value = mock_response

    title, headings = lightweight_fetch("https://www.bucknell.edu/missing", mock_session)
    assert title is None
    assert headings == []


@patch("pipeline.crawler.time.sleep")
def test_crawl_uses_canonical_host_after_redirect(mock_sleep):
    """If the homepage redirects (e.g. apex → www), crawl scope must use the redirected host."""
    homepage_html = """
    <html><head><title>Bucknell</title></head>
    <body><a href="/admissions/">Admissions</a></body></html>
    """

    def fake_get(url, **kwargs):
        resp = MagicMock()
        resp.history = []
        resp.status_code = 200
        resp.text = homepage_html
        resp.headers = {"content-type": "text/html; charset=UTF-8"}
        # Simulate redirect: input was bucknell.edu, final URL is www.bucknell.edu
        resp.url = "https://www.bucknell.edu/"
        return resp

    mock_session = MagicMock()
    mock_session.headers = {}
    mock_session.get.side_effect = fake_get

    with patch("pipeline.crawler.make_session", return_value=mock_session):
        results = crawl("https://bucknell.edu")

    # The /admissions/ link (on www.bucknell.edu) must appear in results
    urls = {link.url for link in results}
    assert "https://www.bucknell.edu/admissions/" in urls


@patch("pipeline.crawler.time.sleep")
def test_crawl_returns_crawled_links(mock_sleep):
    homepage_html = """
    <html><head><title>Bucknell University</title></head>
    <body>
      <a href="/admissions/">Admissions</a>
      <a href="/tuition">Tuition</a>
    </body></html>
    """
    admissions_html = """
    <html><head><title>Admissions | Bucknell</title></head>
    <body>
      <h1>Admissions Deadlines</h1>
      <a href="/admissions/deadlines">Deadlines Detail</a>
    </body></html>
    """
    tuition_html = """
    <html><head><title>Tuition | Bucknell</title></head>
    <body><h1>Tuition &amp; Fees</h1></body></html>
    """
    deadlines_html = """
    <html><head><title>Deadlines | Bucknell</title></head>
    <body><h1>Key Deadlines</h1></body></html>
    """

    def fake_get(url, **kwargs):
        resp = MagicMock()
        resp.history = []
        resp.url = url
        if url.rstrip("/") == "https://www.bucknell.edu":
            resp.status_code = 200
            resp.text = homepage_html
            resp.headers = {"content-type": "text/html; charset=UTF-8"}
        elif "admissions" in url and "deadlines" not in url:
            resp.status_code = 200
            resp.text = admissions_html
            resp.headers = {"content-type": "text/html; charset=UTF-8"}
        elif "tuition" in url:
            resp.status_code = 200
            resp.text = tuition_html
            resp.headers = {"content-type": "text/html; charset=UTF-8"}
        elif "deadlines" in url:
            resp.status_code = 200
            resp.text = deadlines_html
            resp.headers = {"content-type": "text/html; charset=UTF-8"}
        else:
            resp.status_code = 404
            resp.text = ""
            resp.headers = {}
        return resp

    mock_session = MagicMock()
    mock_session.headers = {}
    mock_session.get.side_effect = fake_get

    with patch("pipeline.crawler.make_session", return_value=mock_session):
        results = crawl("https://www.bucknell.edu")

    urls = {link.url for link in results}
    assert "https://www.bucknell.edu/admissions/" in urls
    assert "https://www.bucknell.edu/tuition" in urls
