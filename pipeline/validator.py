from pipeline.models import QualityIssue
from schema import UniversityData


def validate(result: UniversityData) -> list[QualityIssue]:
    return []
