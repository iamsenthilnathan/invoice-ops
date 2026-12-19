from enum import Enum
from typing import List
from pydantic import BaseModel


class DecisionStatus(str, Enum):
    APPROVED = "APPROVED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    REJECTED = "REJECTED"


class RuleOutcome(str, Enum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"


class ValidationCheck(BaseModel):
    rule_evaluated: str
    observed_value: str
    expected_value: str
    outcome: RuleOutcome
    reason: str


class DecisionResult(BaseModel):
    status: DecisionStatus
    checks: List[ValidationCheck]
    reasons: List[str]
