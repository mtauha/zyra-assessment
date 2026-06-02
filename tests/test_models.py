import pytest
from pydantic import ValidationError

from schema import (
    UniversityData, Overview, Location, Contact,
    TuitionItem, AdmissionDeadline, DeadlineType, PageMetadata,
)
from pipeline.models import (
    CrawledLink, DiscoveredPage, DiscoveryResponse,
    AdmissionsExtraction, TuitionExtraction,
)
from pipeline.models import IssueSeverity, QualityIssue


def test_quality_issue_roundtrip():
    issue = QualityIssue(
        severity=IssueSeverity.ERROR,
        field="overview.university_name",
        message="university_name is missing",
    )
    assert issue.severity == IssueSeverity.ERROR
    assert issue.field == "overview.university_name"
    dumped = issue.model_dump()
    assert dumped["severity"] == "error"


def test_quality_issue_warning_severity():
    issue = QualityIssue(
        severity=IssueSeverity.WARNING,
        field="tuition_breakdown[0].cost",
        message="cost is missing",
    )
    assert issue.severity == IssueSeverity.WARNING
    assert issue.model_dump()["severity"] == "warning"


# --- Schema contract tests (validates the official schema shape) ---

def test_university_data_empty_is_valid():
    data = UniversityData()
    assert data.overview is None
    assert data.tuition_breakdown == []
    assert data.admission_deadlines == []
    assert data.page_metadata == []


def test_university_data_full_roundtrip():
    data = UniversityData(
        overview=Overview(
            university_name="Test University",
            location=Location(city="Lewisburg", state="PA", country="USA", postal_code="17837"),
            contact=Contact(phone="570-577-2000", email="admissions@test.edu"),
        ),
        tuition_breakdown=[TuitionItem(fee_type="Tuition", cost=60000, currency="USD")],
        admission_deadlines=[AdmissionDeadline(
            deadline_type=DeadlineType.EARLY_DECISION,
            deadline_date="November 1",
            notes=None,
        )],
        page_metadata=[PageMetadata(
            url="https://test.edu/admissions",
            page_title="Admissions",
            scraped_at="2026-06-02T10:00:00+00:00",
            status_code="200",
        )],
    )
    json_str = data.model_dump_json()
    assert "Test University" in json_str
    assert "Early Decision" in json_str
    assert "60000" in json_str


def test_schema_contract_top_level_fields():
    """Verify the official schema has exactly the required top-level fields."""
    data = UniversityData()
    fields = set(data.model_fields.keys())
    assert "overview" in fields
    assert "tuition_breakdown" in fields
    assert "admission_deadlines" in fields
    assert "page_metadata" in fields


def test_schema_contract_tuition_item_fields():
    item = TuitionItem()
    fields = set(item.model_fields.keys())
    assert "fee_type" in fields
    assert "cost" in fields
    assert "currency" in fields


def test_schema_contract_admission_deadline_fields():
    d = AdmissionDeadline()
    fields = set(d.model_fields.keys())
    assert "deadline_type" in fields
    assert "deadline_date" in fields
    assert "notes" in fields


def test_schema_contract_page_metadata_fields():
    m = PageMetadata()
    fields = set(m.model_fields.keys())
    assert "url" in fields
    assert "page_title" in fields
    assert "scraped_at" in fields
    assert "status_code" in fields


def test_deadline_type_enum_values():
    assert DeadlineType.EARLY_DECISION.value == "Early Decision"
    assert DeadlineType.REGULAR_DECISION.value == "Regular Decision"
    assert DeadlineType.TRANSFER_ADMISSION.value == "Transfer Admission"


def test_invalid_email_raises():
    with pytest.raises(ValidationError):
        Contact(email="not-an-email")


# --- Pipeline model tests ---

def test_crawled_link_required_fields():
    link = CrawledLink(url="https://example.com/admissions", anchor_text="Admissions")
    assert link.page_title is None
    assert link.headings == []


def test_discovered_page_provenance_field():
    page = DiscoveredPage(
        url="https://example.com/admissions",
        category="admissions",
        confidence=0.9,
        reason="Explicit URL match",
        provenance="llm",
    )
    assert page.provenance == "llm"
    assert page.confidence == 0.9


def test_discovered_page_invalid_category_raises():
    with pytest.raises(ValidationError):
        DiscoveredPage(
            url="https://example.com",
            category="invalid",
            confidence=0.5,
            reason="test",
            provenance="llm",
        )


def test_discovery_response_wraps_list():
    resp = DiscoveryResponse(pages=[])
    assert resp.pages == []


def test_admissions_extraction_empty_is_valid():
    result = AdmissionsExtraction()
    assert result.overview is None
    assert result.admission_deadlines == []


def test_tuition_extraction_empty_is_valid():
    result = TuitionExtraction()
    assert result.overview is None
    assert result.tuition_breakdown == []
