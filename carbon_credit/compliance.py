"""Compliance / integrity checks.

Checks return *every* violation (not just the first) so an operator can fix
a submission in one pass. These encode common voluntary-carbon-market
integrity concerns — additionality, permanence buffer, vintage age,
double-issuance/double-retirement — as executable rules. They are a demo
rule-set, not a certification against Verra/Gold Standard or any registry.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal
from .models import Project, MRVRecord, CreditBatch, ProjectStatus, MRVStatus

@dataclass
class ComplianceReport:
    subject: str; ok: bool; violations: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    def to_dict(self): return {"subject": self.subject, "ok": self.ok,
                               "violations": self.violations, "warnings": self.warnings}

MIN_ADDITIONALITY = Decimal("0.5")
MAX_VINTAGE_AGE_YEARS = 10
PERMANENCE_TYPES = {"reforestation", "soil_carbon"}

def check_project(project: Project) -> ComplianceReport:
    v, w = [], []
    if project.additionality_score < MIN_ADDITIONALITY:
        v.append(f"additionality_score {project.additionality_score} < {MIN_ADDITIONALITY}")
    if project.project_type.value in PERMANENCE_TYPES and project.buffer_percent < Decimal(10):
        v.append("permanence-risk project types require buffer_percent >= 10")
    if project.status == ProjectStatus.SUSPENDED:
        v.append("project is suspended")
    if project.status == ProjectStatus.CLOSED:
        v.append("project is closed")
    if not project.methodology or len(project.methodology) < 3:
        w.append("methodology reference looks too short to audit")
    return ComplianceReport(project.project_id, not v, v, w)

def check_mrv(project: Project, record: MRVRecord, existing_periods: list[tuple[str, str]]) -> ComplianceReport:
    """existing_periods: (start,end) of already-verified records for the project.
    Overlapping verified periods are the classic double-counting vector."""
    v, w = [], []
    if record.project_id != project.project_id:
        v.append("MRV record does not belong to this project")
    for start, end in existing_periods:
        if record.period_start <= end and start <= record.period_end:
            v.append(f"monitoring period overlaps verified period {start}..{end} (double-counting risk)")
    if record.status == MRVStatus.VERIFIED and not record.verifier:
        v.append("verified record must name an independent verifier")
    if record.verifier and record.verifier == project.owner:
        v.append("verifier must be independent of the project owner")
    return ComplianceReport(record.record_id, not v, v, w)

def check_issuance(project: Project, record: MRVRecord, vintage_year: int,
                   current_year: int) -> ComplianceReport:
    v, w = [], []
    if record.status != MRVStatus.VERIFIED:
        v.append("credits can only be issued from a VERIFIED MRV record")
    if vintage_year < project.start_year:
        v.append("vintage_year predates project start_year")
    age = current_year - vintage_year
    if age < 0:
        v.append("vintage_year is in the future")
    if age > MAX_VINTAGE_AGE_YEARS:
        v.append(f"vintage is {age} years old (max {MAX_VINTAGE_AGE_YEARS})")
    elif age > 5:
        w.append(f"vintage is {age} years old; buyers may discount older vintages")
    base = check_project(project); v += base.violations; w += base.warnings
    return ComplianceReport(record.record_id, not v, v, w)

def check_retirement(batch: CreditBatch, credits: Decimal) -> ComplianceReport:
    v = []
    if credits <= 0: v.append("retirement amount must be > 0")
    if credits > batch.outstanding_credits:
        v.append(f"cannot retire {credits} credits; only {batch.outstanding_credits} outstanding "
                 "(double-retirement guard)")
    return ComplianceReport(batch.batch_id, not v, v, [])
