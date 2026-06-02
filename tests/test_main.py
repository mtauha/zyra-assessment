import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from schema import UniversityData, Overview, TuitionItem, AdmissionDeadline, Location, Contact, PageMetadata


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


@patch("main.extract")
@patch("main.discover")
@patch("main.crawl")
def test_domains_file_is_collected(mock_crawl, mock_discover, mock_extract, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()

    domains_file = tmp_path / "domains.txt"
    domains_file.write_text("https://www.alpha.edu\nhttps://www.beta.edu\n")

    mock_crawl.return_value = []
    mock_discover.return_value = [
        MagicMock(category="admissions"),
        MagicMock(category="tuition"),
    ]
    mock_extract.return_value = UniversityData(
        overview=Overview(university_name="Alpha"),
        tuition_breakdown=[TuitionItem(fee_type="Tuition", cost=50000, currency="USD")],
        admission_deadlines=[
            AdmissionDeadline(deadline_date="2025-01-15")
        ],
        page_metadata=[],
    )

    from main import main
    main(["--domains-file", str(domains_file)])

    assert mock_crawl.call_count == 2


@patch("main.extract")
@patch("main.discover")
@patch("main.crawl")
def test_repeated_domain_flag_deduplicates(mock_crawl, mock_discover, mock_extract, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()

    mock_crawl.return_value = []
    mock_discover.return_value = [
        MagicMock(category="admissions"),
        MagicMock(category="tuition"),
    ]
    mock_extract.return_value = UniversityData(
        overview=Overview(university_name="Test"),
        tuition_breakdown=[TuitionItem(fee_type="Tuition", cost=50000, currency="USD")],
        admission_deadlines=[
            AdmissionDeadline(deadline_date="2025-01-15")
        ],
        page_metadata=[],
    )

    from main import main
    # Same domain twice — should only process once
    main(["--domain", "https://www.test.edu", "--domain", "https://www.test.edu"])

    assert mock_crawl.call_count == 1


@patch("main.extract")
@patch("main.discover")
@patch("main.crawl")
def test_one_domain_fails_others_continue(mock_crawl, mock_discover, mock_extract, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()

    call_count = 0

    def crawl_side_effect(domain):
        nonlocal call_count
        call_count += 1
        if "fail" in domain:
            raise RuntimeError("connection timeout")
        return []

    mock_crawl.side_effect = crawl_side_effect
    mock_discover.return_value = [
        MagicMock(category="admissions"),
        MagicMock(category="tuition"),
    ]
    mock_extract.return_value = UniversityData(
        overview=Overview(university_name="Good"),
        tuition_breakdown=[TuitionItem(fee_type="Tuition", cost=50000, currency="USD")],
        admission_deadlines=[
            AdmissionDeadline(deadline_date="2025-01-15")
        ],
        page_metadata=[],
    )

    from main import main
    exit_code = main([
        "--domain", "https://www.fail.edu",
        "--domain", "https://www.good.edu",
    ])

    assert call_count == 2          # both attempted
    assert exit_code == 1           # failed domain → non-zero
    assert (tmp_path / "output" / "www_good_edu.json").exists()


@patch("main.extract")
@patch("main.discover")
@patch("main.crawl")
def test_all_succeed_no_errors_returns_zero(mock_crawl, mock_discover, mock_extract, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()

    mock_crawl.return_value = []
    mock_discover.return_value = [
        MagicMock(category="admissions"),
        MagicMock(category="tuition"),
    ]
    mock_extract.return_value = UniversityData(
        overview=Overview(
            university_name="Test University",
            location=Location(city="City", state="PA"),
            contact=Contact(phone="555-0000", email=None),
        ),
        tuition_breakdown=[TuitionItem(fee_type="Tuition", cost=50000, currency="USD")],
        admission_deadlines=[
            AdmissionDeadline(deadline_date="2025-01-15")
        ],
        page_metadata=[PageMetadata(url="https://www.test.edu")],
    )

    from main import main
    exit_code = main(["--domain", "https://www.test.edu"])

    assert exit_code == 0


@patch("main.extract")
@patch("main.discover")
@patch("main.crawl")
def test_quality_report_file_written(mock_crawl, mock_discover, mock_extract, tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()

    mock_crawl.return_value = []
    mock_discover.return_value = [
        MagicMock(category="admissions"),
        MagicMock(category="tuition"),
    ]
    mock_extract.return_value = UniversityData(
        overview=Overview(university_name="Test"),
        tuition_breakdown=[TuitionItem(fee_type="Tuition", cost=50000, currency="USD")],
        admission_deadlines=[
            AdmissionDeadline(deadline_date="2025-01-15")
        ],
        page_metadata=[],
    )

    from main import main
    main(["--domain", "https://www.test.edu"])

    output_dir = tmp_path / "output"
    report_files = list(output_dir.glob("www_test_edu_quality_*.json"))
    assert len(report_files) == 1

    report = json.loads(report_files[0].read_text())
    assert report["domain"] == "https://www.test.edu"
    assert "generated_at" in report
    assert isinstance(report["issues"], list)
