from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel

from schema import Overview, AdmissionDeadline, TuitionItem


class IssueSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"


class QualityIssue(BaseModel):
    severity: IssueSeverity
    field: str
    message: str


class CrawledLink(BaseModel):
    """A discovered internal link enriched with lightweight page metadata."""
    url: str
    anchor_text: str
    page_title: Optional[str] = None
    headings: list[str] = []


class DiscoveredPage(BaseModel):
    """A candidate page identified for extraction, with LLM or heuristic provenance."""
    url: str
    category: Literal["admissions", "tuition"]
    confidence: float          # 0.0–1.0, calibrated by prompt rubric
    reason: str                # model's explanation, aids debugging
    provenance: Literal["llm", "heuristic_fallback"]


class DiscoveryResponse(BaseModel):
    """Schema-enforced LLM response for the discovery stage."""
    pages: list[DiscoveredPage]


class AdmissionsExtraction(BaseModel):
    """Category-specific extraction schema for admissions pages."""
    overview: Optional[Overview] = None
    admission_deadlines: list[AdmissionDeadline] = []


class TuitionExtraction(BaseModel):
    """Category-specific extraction schema for tuition/cost pages."""
    overview: Optional[Overview] = None
    tuition_breakdown: list[TuitionItem] = []
