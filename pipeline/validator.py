import re

from pipeline.models import IssueSeverity, QualityIssue
from schema import UniversityData

_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


def validate(result: UniversityData) -> list[QualityIssue]:
    issues: list[QualityIssue] = []

    # --- Error checks ---
    if not result.overview or not result.overview.university_name:
        issues.append(QualityIssue(
            severity=IssueSeverity.ERROR,
            field="overview.university_name",
            message="university_name is missing",
        ))

    if not result.tuition_breakdown:
        issues.append(QualityIssue(
            severity=IssueSeverity.ERROR,
            field="tuition_breakdown",
            message="no tuition items extracted",
        ))

    if not result.admission_deadlines:
        issues.append(QualityIssue(
            severity=IssueSeverity.ERROR,
            field="admission_deadlines",
            message="no admission deadlines extracted",
        ))

    # --- Warning checks ---
    if result.overview:
        loc = result.overview.location
        if loc is None or loc.city is None:
            issues.append(QualityIssue(
                severity=IssueSeverity.WARNING,
                field="overview.location.city",
                message="city is missing",
            ))
        if loc is None or loc.state is None:
            issues.append(QualityIssue(
                severity=IssueSeverity.WARNING,
                field="overview.location.state",
                message="state is missing",
            ))

        contact = result.overview.contact
        if contact is None or (contact.phone is None and contact.email is None):
            issues.append(QualityIssue(
                severity=IssueSeverity.WARNING,
                field="overview.contact",
                message="both phone and email are missing",
            ))

    for i, item in enumerate(result.tuition_breakdown):
        if item.cost is None:
            issues.append(QualityIssue(
                severity=IssueSeverity.WARNING,
                field=f"tuition_breakdown[{i}].cost",
                message="cost is missing",
            ))
        if item.currency is None:
            issues.append(QualityIssue(
                severity=IssueSeverity.WARNING,
                field=f"tuition_breakdown[{i}].currency",
                message="currency is missing",
            ))

    for i, deadline in enumerate(result.admission_deadlines):
        if deadline.deadline_date is None:
            issues.append(QualityIssue(
                severity=IssueSeverity.WARNING,
                field=f"admission_deadlines[{i}].deadline_date",
                message="deadline_date is missing",
            ))
        elif not _YEAR_RE.search(deadline.deadline_date):
            issues.append(QualityIssue(
                severity=IssueSeverity.WARNING,
                field=f"admission_deadlines[{i}].deadline_date",
                message=f"deadline_date '{deadline.deadline_date}' does not contain a 4-digit year",
            ))

    return issues
