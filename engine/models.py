from dataclasses import asdict, dataclass, field
from uuid import uuid4


@dataclass
class Bug:
    id: str = field(default_factory=lambda: str(uuid4()))
    category: str = "TestFailure"
    complexity: str = "unknown"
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
    method: str = "detection"
    llm_confidence: float | None = None

    def to_dict(self) -> dict:
        return asdict(self)
