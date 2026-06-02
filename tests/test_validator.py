import pytest

from schema import (
    UniversityData, Overview, Location, Contact,
    TuitionItem, AdmissionDeadline, DeadlineType,
)
from pipeline.models import IssueSeverity
from pipeline.validator import validate


def _full_result() -> UniversityData:
    """A fully populated UniversityData with no quality issues."""
    return UniversityData(
        overview=Overview(
            university_name="Test University",
            location=Location(city="Lewisburg", state="PA"),
            contact=Contact(phone="570-577-2000"),
        ),
        tuition_breakdown=[TuitionItem(fee_type="Tuition", cost=60000, currency="USD")],
        admission_deadlines=[
            AdmissionDeadline(
                deadline_type=DeadlineType.REGULAR_DECISION,
                deadline_date="2025-01-15",
            )
        ],
    )


def test_no_issues_for_complete_data():
    assert validate(_full_result()) == []


def test_missing_university_name_is_error():
    result = _full_result()
    result.overview.university_name = None
    issues = validate(result)
    errors = [i for i in issues if i.severity == IssueSeverity.ERROR]
    assert any(i.field == "overview.university_name" for i in errors)


def test_empty_tuition_breakdown_is_error():
    result = _full_result()
    result.tuition_breakdown = []
    issues = validate(result)
    errors = [i for i in issues if i.severity == IssueSeverity.ERROR]
    assert any(i.field == "tuition_breakdown" for i in errors)


def test_empty_admission_deadlines_is_error():
    result = _full_result()
    result.admission_deadlines = []
    issues = validate(result)
    errors = [i for i in issues if i.severity == IssueSeverity.ERROR]
    assert any(i.field == "admission_deadlines" for i in errors)


def test_missing_location_city_is_warning():
    result = _full_result()
    result.overview.location.city = None
    issues = validate(result)
    warnings = [i for i in issues if i.severity == IssueSeverity.WARNING]
    assert any(i.field == "overview.location.city" for i in warnings)


def test_missing_location_state_is_warning():
    result = _full_result()
    result.overview.location.state = None
    issues = validate(result)
    warnings = [i for i in issues if i.severity == IssueSeverity.WARNING]
    assert any(i.field == "overview.location.state" for i in warnings)


def test_both_contact_fields_missing_is_warning():
    result = _full_result()
    result.overview.contact = Contact(phone=None, email=None)
    issues = validate(result)
    warnings = [i for i in issues if i.severity == IssueSeverity.WARNING]
    assert any(i.field == "overview.contact" for i in warnings)


def test_one_contact_field_present_no_warning():
    result = _full_result()
    result.overview.contact = Contact(phone="570-577-2000", email=None)
    issues = validate(result)
    warnings = [i for i in issues if i.severity == IssueSeverity.WARNING]
    assert not any(i.field == "overview.contact" for i in warnings)


def test_tuition_item_missing_cost_is_warning():
    result = _full_result()
    result.tuition_breakdown[0].cost = None
    issues = validate(result)
    warnings = [i for i in issues if i.severity == IssueSeverity.WARNING]
    assert any(i.field == "tuition_breakdown[0].cost" for i in warnings)


def test_tuition_item_missing_currency_is_warning():
    result = _full_result()
    result.tuition_breakdown[0].currency = None
    issues = validate(result)
    warnings = [i for i in issues if i.severity == IssueSeverity.WARNING]
    assert any(i.field == "tuition_breakdown[0].currency" for i in warnings)


def test_deadline_missing_date_is_warning():
    result = _full_result()
    result.admission_deadlines[0].deadline_date = None
    issues = validate(result)
    warnings = [i for i in issues if i.severity == IssueSeverity.WARNING]
    assert any(i.field == "admission_deadlines[0].deadline_date" for i in warnings)


def test_deadline_non_date_string_is_warning():
    result = _full_result()
    result.admission_deadlines[0].deadline_date = "TBD"
    issues = validate(result)
    warnings = [i for i in issues if i.severity == IssueSeverity.WARNING]
    assert any(i.field == "admission_deadlines[0].deadline_date" for i in warnings)


def test_deadline_spring_string_is_warning():
    result = _full_result()
    result.admission_deadlines[0].deadline_date = "Spring"
    issues = validate(result)
    warnings = [i for i in issues if i.severity == IssueSeverity.WARNING]
    assert any(i.field == "admission_deadlines[0].deadline_date" for i in warnings)


def test_deadline_valid_long_format_no_warning():
    result = _full_result()
    result.admission_deadlines[0].deadline_date = "January 15, 2025"
    issues = validate(result)
    date_warnings = [
        i for i in issues
        if "deadline_date" in i.field and i.severity == IssueSeverity.WARNING
    ]
    assert date_warnings == []


def test_empty_string_university_name_is_error():
    result = _full_result()
    result.overview.university_name = ""
    issues = validate(result)
    errors = [i for i in issues if i.severity == IssueSeverity.ERROR]
    assert any(i.field == "overview.university_name" for i in errors)


def test_deadline_digit_embedded_string_is_warning():
    result = _full_result()
    result.admission_deadlines[0].deadline_date = "ID-20245"
    issues = validate(result)
    warnings = [i for i in issues if i.severity == IssueSeverity.WARNING]
    assert any(i.field == "admission_deadlines[0].deadline_date" for i in warnings)


def test_overview_none_emits_only_name_error():
    result = _full_result()
    result.overview = None
    issues = validate(result)
    assert len(issues) == 1
    assert issues[0].field == "overview.university_name"
    assert issues[0].severity == IssueSeverity.ERROR


def test_multiple_tuition_items_each_checked():
    result = _full_result()
    result.tuition_breakdown = [
        TuitionItem(fee_type="Tuition", cost=None, currency="USD"),
        TuitionItem(fee_type="Fees", cost=500, currency=None),
    ]
    issues = validate(result)
    fields = [i.field for i in issues if i.severity == IssueSeverity.WARNING]
    assert "tuition_breakdown[0].cost" in fields
    assert "tuition_breakdown[1].currency" in fields
