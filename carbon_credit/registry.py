"""CarbonRegistry — the application service tying the domain together.

State is in-memory (dicts + locks) behind a small interface so a real
deployment can swap in Postgres without touching domain logic. Every
mutating operation writes to the hash-chained audit trail and logs.
Token balances are per (batch, holder); retiring burns tokens and issues
a certificate — retired credits can never re-enter circulation.
"""
from __future__ import annotations
import logging, threading
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from . import compliance
from .audit import AuditTrail
from .errors import ConflictError, ComplianceError, InsufficientBalanceError, NotFoundError, ValidationError
from .marketplace import AMMPool
from .models import (BatchStatus, CreditBatch, MRVRecord, MRVStatus, Project, require_non_negative,
                     ProjectStatus, ProjectType, RetirementCertificate, require_id, require_positive)
from .tokenisation import credits_to_tokens, issuance_after_buffer, tokens_to_credits

log = logging.getLogger("carbon_credit.registry")

class CarbonRegistry:
    def __init__(self):
        self.projects: dict[str, Project] = {}
        self.mrv_records: dict[str, MRVRecord] = {}
        self.batches: dict[str, CreditBatch] = {}
        self.balances: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
        self.certificates: dict[str, RetirementCertificate] = {}
        self.pools: dict[str, AMMPool] = {}
        self.audit = AuditTrail()
        self._lock = threading.RLock(); self._seq = 0

    def _next_id(self, prefix: str) -> str:
        self._seq += 1; return f"{prefix}-{self._seq:06d}"

    # ---- projects -------------------------------------------------------
    def register_project(self, project_id, name, owner, project_type, country,
                         methodology, start_year, buffer_percent="10",
                         additionality_score="0.8") -> Project:
        with self._lock:
            if project_id in self.projects:
                raise ConflictError(f"project {project_id!r} already exists")
            try: ptype = ProjectType(project_type)
            except ValueError as exc:
                raise ValidationError(f"unknown project_type {project_type!r}; "
                                      f"choose from {[t.value for t in ProjectType]}") from exc
            if isinstance(start_year, bool):
                raise ValidationError("start_year must be a whole year")
            try:
                year = int(start_year)
            except (TypeError, ValueError) as exc:
                raise ValidationError("start_year must be a whole year") from exc
            if str(start_year).strip() not in (str(year), f"+{year}") and not isinstance(start_year, int):
                raise ValidationError("start_year must be a whole year")
            project = Project(project_id, name, owner, ptype, country, methodology,
                              year, buffer_percent=require_non_negative(buffer_percent, "buffer_percent"),
                              additionality_score=require_non_negative(additionality_score, "additionality_score"))
            report = compliance.check_project(project)
            if not report.ok:
                raise ComplianceError("; ".join(report.violations))
            self.projects[project_id] = project
            self.audit.append(owner, "project.registered", project_id, name)
            log.info("project registered %s", project_id); return project

    def get_project(self, project_id) -> Project:
        try: return self.projects[project_id]
        except KeyError as exc: raise NotFoundError(f"project {project_id!r} not found") from exc

    def suspend_project(self, project_id, actor="registry-admin") -> Project:
        with self._lock:
            p = self.get_project(project_id); p.status = ProjectStatus.SUSPENDED
            self.audit.append(actor, "project.suspended", project_id); return p

    # ---- MRV ------------------------------------------------------------
    def submit_mrv(self, record_id, project_id, period_start, period_end, measured_tonnes) -> MRVRecord:
        with self._lock:
            project = self.get_project(project_id)
            if project.status != ProjectStatus.REGISTERED:
                raise ComplianceError(f"project is {project.status.value}; MRV submission blocked")
            if record_id in self.mrv_records:
                raise ConflictError(f"MRV record {record_id!r} already exists")
            record = MRVRecord(record_id, project_id, period_start, period_end, require_positive(measured_tonnes, "measured_tonnes"))
            verified = [(r.period_start, r.period_end) for r in self.mrv_records.values()
                        if r.project_id == project_id and r.status == MRVStatus.VERIFIED]
            report = compliance.check_mrv(project, record, verified)
            if not report.ok: raise ComplianceError("; ".join(report.violations))
            self.mrv_records[record_id] = record
            self.audit.append(project.owner, "mrv.submitted", record_id,
                              f"{measured_tonnes}t {period_start}..{period_end}")
            return record

    def verify_mrv(self, record_id, verifier, approve=True) -> MRVRecord:
        with self._lock:
            record = self.mrv_records.get(record_id)
            if record is None: raise NotFoundError(f"MRV record {record_id!r} not found")
            if record.status != MRVStatus.SUBMITTED:
                raise ConflictError(f"MRV record is {record.status.value}, not submitted")
            project = self.get_project(record.project_id)
            if approve and project.status != ProjectStatus.REGISTERED:
                raise ComplianceError(f"project is {project.status.value}; verification blocked")
            if approve:
                if not verifier or verifier == project.owner:
                    raise ComplianceError("verifier must be named and independent of the project owner")
                verified = [(r.period_start, r.period_end) for r in self.mrv_records.values()
                            if r.project_id == record.project_id and r.status == MRVStatus.VERIFIED]
                probe = MRVRecord(record.record_id, record.project_id, record.period_start,
                                  record.period_end, record.measured_tonnes, verifier, MRVStatus.VERIFIED)
                report = compliance.check_mrv(project, probe, verified)
                if not report.ok: raise ComplianceError("; ".join(report.violations))
                record.verifier, record.status = verifier, MRVStatus.VERIFIED
            else:
                record.verifier, record.status = verifier, MRVStatus.REJECTED
            self.audit.append(verifier or "verifier", f"mrv.{record.status.value}", record_id)
            return record

    # ---- issuance & tokenisation ---------------------------------------
    def issue_credits(self, batch_id, mrv_record_id, vintage_year, tokens_per_credit="1000",
                      current_year=None) -> CreditBatch:
        with self._lock:
            if batch_id in self.batches: raise ConflictError(f"batch {batch_id!r} already exists")
            record = self.mrv_records.get(mrv_record_id)
            if record is None: raise NotFoundError(f"MRV record {mrv_record_id!r} not found")
            if any(b.mrv_record_id == mrv_record_id for b in self.batches.values()):
                raise ConflictError("credits already issued for this MRV record (double-issuance guard)")
            project = self.get_project(record.project_id)
            year = current_year or datetime.now(timezone.utc).year
            report = compliance.check_issuance(project, record, int(vintage_year), int(year))
            if not report.ok: raise ComplianceError("; ".join(report.violations))
            issuable, buffer = issuance_after_buffer(record.measured_tonnes, project.buffer_percent)
            batch = CreditBatch(batch_id, project.project_id, mrv_record_id, int(vintage_year),
                                issuable, buffer, require_positive(tokens_per_credit, "tokens_per_credit"),
                                status=BatchStatus.TOKENISED)
            self.batches[batch_id] = batch
            # Whole token supply starts with the project owner.
            self.balances[batch_id][project.owner] += batch.total_tokens
            self.audit.append(project.owner, "credits.issued", batch_id,
                              f"{issuable} credits, buffer {buffer}, vintage {vintage_year}")
            log.info("issued %s credits batch %s", issuable, batch_id); return batch

    def get_batch(self, batch_id) -> CreditBatch:
        try: return self.batches[batch_id]
        except KeyError as exc: raise NotFoundError(f"batch {batch_id!r} not found") from exc

    def balance_of(self, batch_id, holder) -> Decimal:
        self.get_batch(batch_id); return self.balances[batch_id][holder]

    def transfer_tokens(self, batch_id, sender, recipient, tokens) -> dict:
        with self._lock:
            batch = self.get_batch(batch_id)
            require_id(sender, "sender"); require_id(recipient, "recipient")
            amount = require_positive(tokens, "tokens")
            if sender == recipient: raise ValidationError("sender and recipient must differ")
            if self.balances[batch_id][sender] < amount:
                raise InsufficientBalanceError(
                    f"{sender} holds {self.balances[batch_id][sender]} tokens, cannot send {amount}")
            self.balances[batch_id][sender] -= amount
            self.balances[batch_id][recipient] += amount
            self.audit.append(sender, "tokens.transferred", batch_id, f"{amount} -> {recipient}")
            return {"batch_id": batch_id, "from": sender, "to": recipient, "tokens": str(amount),
                    "credits": str(tokens_to_credits(amount, batch.tokens_per_credit))}

    def retire(self, batch_id, holder, tokens, beneficiary, reason="offset") -> RetirementCertificate:
        """Burn tokens and issue a retirement certificate. Irreversible."""
        with self._lock:
            batch = self.get_batch(batch_id)
            amount = require_positive(tokens, "tokens")
            credits = tokens_to_credits(amount, batch.tokens_per_credit)
            report = compliance.check_retirement(batch, credits)
            if not report.ok: raise ComplianceError("; ".join(report.violations))
            if self.balances[batch_id][holder] < amount:
                raise InsufficientBalanceError(f"{holder} does not hold {amount} tokens")
            require_id(holder, "holder")
            if not isinstance(beneficiary, str) or not beneficiary.strip():
                raise ValidationError("beneficiary is required for a certificate")
            self.balances[batch_id][holder] -= amount
            batch.retired_credits += credits
            if batch.outstanding_credits == 0: batch.status = BatchStatus.FULLY_RETIRED
            cert = RetirementCertificate(self._next_id("CERT"), batch_id, holder, credits,
                                         beneficiary, reason,
                                         datetime.now(timezone.utc).isoformat())
            self.certificates[cert.certificate_id] = cert
            self.audit.append(holder, "credits.retired", batch_id,
                              f"{credits} credits for {beneficiary} cert {cert.certificate_id}")
            return cert

    # ---- marketplace ----------------------------------------------------
    def create_pool(self, pool_id, batch_id, reserve_tokens, reserve_quote, fee_bps=30,
                    provider=None) -> AMMPool:
        with self._lock:
            batch = self.get_batch(batch_id)
            if pool_id in self.pools: raise ConflictError(f"pool {pool_id!r} already exists")
            provider = provider or self.get_project(batch.project_id).owner
            tokens = require_positive(reserve_tokens, "reserve_tokens")
            if self.balances[batch_id][provider] < tokens:
                raise InsufficientBalanceError("liquidity provider lacks the tokens to seed the pool")
            pool = AMMPool(pool_id, batch_id, tokens, reserve_quote, fee_bps)
            self.balances[batch_id][provider] -= tokens
            self.balances[batch_id][f"pool:{pool_id}"] += tokens
            self.pools[pool_id] = pool
            self.audit.append(provider, "pool.created", pool_id, f"batch {batch_id}")
            return pool

    def get_pool(self, pool_id) -> AMMPool:
        try: return self.pools[pool_id]
        except KeyError as exc: raise NotFoundError(f"pool {pool_id!r} not found") from exc

    # ---- reporting ------------------------------------------------------
    def stats(self) -> dict:
        issued = sum((b.issued_credits for b in self.batches.values()), Decimal(0))
        retired = sum((b.retired_credits for b in self.batches.values()), Decimal(0))
        buffer = sum((b.buffer_credits for b in self.batches.values()), Decimal(0))
        return {"projects": len(self.projects), "mrv_records": len(self.mrv_records),
                "batches": len(self.batches), "pools": len(self.pools),
                "credits_issued": str(issued), "credits_retired": str(retired),
                "credits_outstanding": str(issued - retired), "buffer_credits": str(buffer),
                "certificates": len(self.certificates),
                "audit_entries": len(self.audit.entries), "audit_head": self.audit.head_hash,
                "audit_valid": self.audit.verify()}

    def holder_portfolio(self, holder) -> dict:
        rows, total_credits = [], Decimal(0)
        for batch_id, holders in self.balances.items():
            tokens = holders.get(holder, Decimal(0))
            if tokens:
                batch = self.batches[batch_id]
                credits = tokens_to_credits(tokens, batch.tokens_per_credit)
                total_credits += credits
                rows.append({"batch_id": batch_id, "project_id": batch.project_id,
                             "vintage_year": batch.vintage_year, "tokens": str(tokens),
                             "credits_tonnes_co2e": str(credits)})
        return {"holder": holder, "holdings": rows, "total_credits_tonnes_co2e": str(total_credits)}
