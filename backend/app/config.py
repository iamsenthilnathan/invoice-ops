from dataclasses import dataclass
from decimal import Decimal
import os
from pathlib import Path

from dotenv import load_dotenv

# Automatically load backend/.env without overriding explicit environment variables
_BACKEND_ENV = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=_BACKEND_ENV, override=False)


@dataclass(frozen=True)
class ToleranceConfig:
    """Explicit, configurable tolerance rules for deterministic AP validation."""

    # Maximum allowed percentage variance on invoice total vs. PO line/expected amount
    # before triggering NEEDS_REVIEW (e.g. 0.02 = 2%).
    amount_variance_pct: Decimal = Decimal("0.02")
    # Maximum allowed absolute variance (e.g. $5.00).
    amount_variance_abs: Decimal = Decimal("5.00")
    # Maximum allowed tax rate/amount variance percentage (e.g. 0.01 = 1%).
    tax_variance_pct: Decimal = Decimal("0.01")
    # Minimum extraction confidence required for critical fields to auto-approve.
    min_extraction_confidence: Decimal = Decimal("0.80")


DEFAULT_DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./invoice_to_decision.db")
