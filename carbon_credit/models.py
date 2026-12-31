"""Domain models for the carbon-credit registry.

Units (kept explicit everywhere to avoid the classic tonne/token mix-up):
  * 1 carbon credit == 1 tonne CO2e avoided/removed.
  * Credits are issued in whole tonnes per vintage batch.
  * Tokens are fractional claims on a batch: ``tokens_per_credit``
    tokens == 1 credit, so a holder can own e.g. 0.25 credits.
All money/quantity maths uses :class:`decimal.Decimal`.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field, asdict
from decimal import Decimal
from enum import Enum
from .errors import ValidationError

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")

def require_id(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not _ID.match(value.strip()):
        raise ValidationError(f"{field_name} must be 2-64 chars [A-Za-z0-9_-], got {value!r}")
    return value.strip()

def require_positive(value, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise ValidationError(f"{field_name} must be numeric, got {value!r}")
    try:
        d = Decimal(str(value))
    except Exception as exc:
        raise ValidationError(f"{field_name} must be numeric, got {value!r}") from exc
    if d.is_nan() or d.is_infinite() or d <= 0:
        raise ValidationError(f"{field_name} must be > 0, got {value!r}")
    return d

def require_non_negative(value, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise ValidationError(f"{field_name} must be numeric, got {value!r}")
    try:
        d = Decimal(str(value)) if not isinstance(value, Decimal) else value
    except Exception as exc:
        raise ValidationError(f"{field_name} must be numeric, got {value!r}") from exc
    if d.is_nan() or d.is_infinite() or d < 0:
        raise ValidationError(f"{field_name} must be >= 0, got {value!r}")
    return d

class ProjectType(str, Enum):
    REFORESTATION = "reforestation"; RENEWABLE_ENERGY = "renewable_energy"
    METHANE_CAPTURE = "methane_capture"; DIRECT_AIR_CAPTURE = "direct_air_capture"
    SOIL_CARBON = "soil_carbon"; COOKSTOVES = "cookstoves"; OTHER = "other"

class ProjectStatus(str, Enum):
    DRAFT = "draft"; REGISTERED = "registered"; SUSPENDED = "suspended"; CLOSED = "closed"

class MRVStatus(str, Enum):
    SUBMITTED = "submitted"; VERIFIED = "verified"; REJECTED = "rejected"

class BatchStatus(str, Enum):
    ISSUED = "issued"; TOKENISED = "tokenised"; FULLY_RETIRED = "fully_retired"; CANCELLED = "cancelled"

@dataclass
class Project:
    project_id: str; name: str; owner: str; project_type: ProjectType
    country: str; methodology: str; start_year: int
    status: ProjectStatus = ProjectStatus.REGISTERED
    buffer_percent: Decimal = Decimal("10")   # permanence buffer withheld at issuance
    additionality_score: Decimal = Decimal("0.8")  # 0..1, assessed at registration
    def __post_init__(self):
        require_id(self.project_id, "project_id"); require_id(self.owner, "owner")
        if not self.name.strip() or not self.country.strip() or not self.methodology.strip():
            raise ValidationError("name, country and methodology are required")
        if isinstance(self.start_year, bool) or int(self.start_year) != self.start_year \
                or not (1990 <= int(self.start_year) <= 2100):
            raise ValidationError("start_year must be a whole year in 1990..2100")
        self.buffer_percent = require_non_negative(self.buffer_percent, "buffer_percent")
        self.additionality_score = require_non_negative(self.additionality_score, "additionality_score")
        if self.buffer_percent > Decimal(90):
            raise ValidationError("buffer_percent must be 0..90")
        if self.additionality_score > Decimal(1):
            raise ValidationError("additionality_score must be 0..1")
    def to_dict(self): return _clean(asdict(self))

@dataclass
class MRVRecord:
    """One measurement/reporting/verification cycle for a monitoring period."""
    record_id: str; project_id: str; period_start: str; period_end: str
    measured_tonnes: Decimal; verifier: str = ""
    status: MRVStatus = MRVStatus.SUBMITTED; notes: str = ""
    def __post_init__(self):
        require_id(self.record_id, "record_id"); require_id(self.project_id, "project_id")
        self.measured_tonnes = require_positive(self.measured_tonnes, "measured_tonnes")
        from datetime import date as _date
        try:
            start = _date.fromisoformat(str(self.period_start))
            end = _date.fromisoformat(str(self.period_end))
        except ValueError as exc:
            raise ValidationError("period_start/period_end must be ISO dates (YYYY-MM-DD)") from exc
        if end < start:
            raise ValidationError("period_end must be >= period_start (ISO dates)")
    def to_dict(self): return _clean(asdict(self))

@dataclass
class CreditBatch:
    """Credits issued from one verified MRV record, tagged with a vintage year."""
    batch_id: str; project_id: str; mrv_record_id: str; vintage_year: int
    issued_credits: Decimal; buffer_credits: Decimal
    tokens_per_credit: Decimal = Decimal("1000")
    status: BatchStatus = BatchStatus.ISSUED
    retired_credits: Decimal = Decimal("0")
    def __post_init__(self):
        require_id(self.batch_id, "batch_id")
        self.issued_credits = require_positive(self.issued_credits, "issued_credits")
        self.buffer_credits = require_non_negative(self.buffer_credits, "buffer_credits")
        self.tokens_per_credit = require_positive(self.tokens_per_credit, "tokens_per_credit")
    @property
    def total_tokens(self) -> Decimal:
        return self.issued_credits * self.tokens_per_credit
    @property
    def outstanding_credits(self) -> Decimal:
        return self.issued_credits - self.retired_credits
    def to_dict(self):
        d = _clean(asdict(self)); d["total_tokens"] = str(self.total_tokens)
        d["outstanding_credits"] = str(self.outstanding_credits); return d

@dataclass
class RetirementCertificate:
    certificate_id: str; batch_id: str; holder: str; credits: Decimal
    beneficiary: str; reason: str; retired_at: str
    def to_dict(self): return _clean(asdict(self))

def _clean(d: dict) -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, Decimal): out[k] = str(v)
        elif isinstance(v, Enum): out[k] = v.value
        else: out[k] = v
    return out
