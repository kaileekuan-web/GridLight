"""Core data types."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Evidence:
    """One piece of evidence from one source.

    `raw` holds the source response (or a summary of it). Structured values the
    rules engine may use live in `raw["metrics"]` (numbers only).
    """

    source: str
    url: str
    retrieved_at: str  # ISO-8601 UTC; the time the data was actually fetched
    summary: str
    raw: dict[str, Any] = field(default_factory=dict)
    connector: str = ""
    is_demo: bool = False
    manual_required: bool = False
    id: str = ""  # assigned per memo, e.g. "E3"

    @property
    def key(self) -> str:
        """Stable identity across runs (used to detect new evidence)."""
        return hashlib.sha1(f"{self.connector}|{self.source}|{self.summary}".encode()).hexdigest()[:12]

    @property
    def metrics(self) -> dict[str, float]:
        return dict(self.raw.get("metrics", {}))

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["key"] = self.key
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Evidence":
        d = {k: v for k, v in d.items() if k != "key"}
        return cls(**d)


@dataclass
class IssueResult:
    issue_id: str
    name: str
    grade: str | None  # "Small" | "Moderate" | "Large" | None (not assessed)
    label: str  # display text; "Not assessed: data gap" when grade is None
    next_step: str
    evidence_ids: list[str] = field(default_factory=list)
    triggers: list[str] = field(default_factory=list)  # human-readable rule trace
    data_gaps: list[str] = field(default_factory=list)
    uses_demo: bool = False
    evidence_needed: list[str] = field(default_factory=list)
    expert_notes: str = ""
    cost_delay_flag: str = ""
    nrc_section: str = ""
    phase: str = ""
    applicant_provided: bool = False
    min_next_step: str = ""
    cost_delay: dict[str, str] = field(default_factory=dict)  # grade -> qualitative flag
    related_evidence_ids: list[str] = field(default_factory=list)  # all evidence from this issue's connectors, incl. non-gradable

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
