from dataclasses import asdict, dataclass, field
from uuid import uuid4


@dataclass
class Bug:
    id: str = field(default_factory=lambda: str(uuid4()))
    category: str = "TestFailure"
    severity: str = "medium"
    file: str = ""
    line: int = 0
    function: str = ""
    test_id: str = ""
    message: str = ""
    trace: str = ""
    related_files: list[str] = field(default_factory=list)
    status: str = "reproduced"
    root_cause: str = ""
    design_note: str = ""
    evidence_before: str = ""
    evidence_after: str = ""
    diff: str = ""
    verify_reason: str = ""
    attempts: int = 0
    llm_confidence: float = 0.0
    risk: str | None = None
    recommended_action: str | None = None
    policy_findings: list[str] = field(default_factory=list)
    time_to_fix_s: float | None = None
    from_cache: bool | None = None
    suspect_commit: dict | None = None

    def to_dict(self) -> dict:
        return asdict(self)
