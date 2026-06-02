import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from schema import UniversityData, Overview


MOCK_RESULT = UniversityData(
    overview=Overview(university_name="Test University"),
    tuition_breakdown=[],
    admission_deadlines=[],
    page_metadata=[],
)


@patch("main.extract")
@patch("main.discover")
@patch("main.crawl")
def test_main_writes_output_file(mock_crawl, mock_discover, mock_extract, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()

    mock_crawl.return_value = []
    mock_discover.return_value = [
        MagicMock(category="admissions"),
        MagicMock(category="tuition"),
    ]
    mock_extract.return_value = MOCK_RESULT

    from main import main
    exit_code = main(["--domain", "https://www.test.edu"])

    output_file = tmp_path / "output" / "www_test_edu.json"
    assert output_file.exists()
    data = json.loads(output_file.read_text())
    assert data["overview"]["university_name"] == "Test University"


@patch("main.extract")
@patch("main.discover")
@patch("main.crawl")
def test_main_returns_nonzero_when_category_missing(mock_crawl, mock_discover, mock_extract, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()

    mock_crawl.return_value = []
    mock_discover.return_value = [MagicMock(category="admissions")]
    mock_extract.return_value = MOCK_RESULT

    from main import main
    exit_code = main(["--domain", "https://www.test.edu"])
    assert exit_code != 0


@patch("main.crawl")
def test_main_returns_one_when_no_api_key(mock_crawl, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from main import main
    exit_code = main(["--domain", "https://www.test.edu"])
    assert exit_code == 1
    mock_crawl.assert_not_called()
