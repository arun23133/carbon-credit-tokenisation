import unittest
from decimal import Decimal
from carbon_credit.registry import CarbonRegistry
from carbon_credit.demo_data import seed_demo
from carbon_credit.errors import *

def make():
    r = CarbonRegistry()
    r.register_project("p1", "Demo Forest", "owner1", "reforestation", "IN", "VM0047", 2023, "10", "0.9")
    return r

def issued():
    r = make(); r.submit_mrv("m1", "p1", "2025-01-01", "2025-12-31", "1000")
    r.verify_mrv("m1", "verifier1"); r.issue_credits("b1", "m1", 2025, "1000", current_year=2026)
    return r

class TestRegistry(unittest.TestCase):
    def test_register_and_get(self): self.assertEqual(make().get_project("p1").name, "Demo Forest")
    def test_duplicate_project_conflict(self):
        r = make()
        with self.assertRaises(ConflictError):
            r.register_project("p1", "X", "o2", "other", "IN", "M1", 2024)
    def test_bad_project_type(self):
        with self.assertRaises(ValidationError):
            CarbonRegistry().register_project("p9", "X", "o1", "nope", "IN", "M1", 2024)
    def test_low_additionality_rejected(self):
        with self.assertRaises(ComplianceError):
            CarbonRegistry().register_project("p9", "X", "o1", "other", "IN", "M1", 2024, "10", "0.2")
    def test_permanence_buffer_rule(self):
        with self.assertRaises(ComplianceError):
            CarbonRegistry().register_project("p9", "X", "o1", "reforestation", "IN", "M1", 2024, "5", "0.9")
    def test_mrv_flow_and_buffer(self):
        b = issued().get_batch("b1")
        self.assertEqual(b.issued_credits, Decimal("900")); self.assertEqual(b.buffer_credits, Decimal("100"))
        self.assertEqual(b.total_tokens, Decimal("900000"))
    def test_owner_cannot_verify_own_mrv(self):
        r = make(); r.submit_mrv("m1", "p1", "2025-01-01", "2025-12-31", "10")
        with self.assertRaises(ComplianceError): r.verify_mrv("m1", "owner1")
    def test_rejected_mrv_cannot_issue(self):
        r = make(); r.submit_mrv("m1", "p1", "2025-01-01", "2025-12-31", "10")
        r.verify_mrv("m1", "verifier1", approve=False)
        with self.assertRaises(ComplianceError): r.issue_credits("b1", "m1", 2025, current_year=2026)
    def test_double_issuance_guard(self):
        r = issued()
        with self.assertRaises(ConflictError): r.issue_credits("b2", "m1", 2025, current_year=2026)
    def test_overlapping_verified_period_rejected(self):
        r = issued()
        with self.assertRaises(ComplianceError):
            r.submit_mrv("m2", "p1", "2025-06-01", "2026-05-31", "10")
    def test_transfer_fractional(self):
        r = issued(); out = r.transfer_tokens("b1", "owner1", "buyer1", "250")  # 0.25 credit
        self.assertEqual(out["credits"], "0.25"); self.assertEqual(r.balance_of("b1", "buyer1"), Decimal("250"))
    def test_transfer_insufficient(self):
        with self.assertRaises(InsufficientBalanceError):
            issued().transfer_tokens("b1", "buyer1", "x1", "1")
    def test_transfer_to_self_rejected(self):
        with self.assertRaises(ValidationError): issued().transfer_tokens("b1", "owner1", "owner1", "1")
    def test_retire_issues_certificate_and_burns(self):
        r = issued(); cert = r.retire("b1", "owner1", "1500", "Acme", "offset")
        self.assertEqual(cert.credits, Decimal("1.5"))
        self.assertEqual(r.get_batch("b1").outstanding_credits, Decimal("898.5"))
    def test_retire_more_than_outstanding(self):
        with self.assertRaises(ComplianceError): issued().retire("b1", "owner1", "999999999", "Acme")
    def test_retire_requires_beneficiary(self):
        with self.assertRaises(ValidationError): issued().retire("b1", "owner1", "10", "  ")
    def test_suspended_project_cannot_issue(self):
        r = make(); r.submit_mrv("m1", "p1", "2025-01-01", "2025-12-31", "10")
        r.verify_mrv("m1", "verifier1"); r.suspend_project("p1")
        with self.assertRaises(ComplianceError): r.issue_credits("b1", "m1", 2025, current_year=2026)
    def test_old_vintage_rejected(self):
        r = make(); r.submit_mrv("m1", "p1", "2025-01-01", "2025-12-31", "10"); r.verify_mrv("m1", "v1")
        with self.assertRaises(ComplianceError): r.issue_credits("b1", "m1", 2025, current_year=2040)
    def test_not_found(self):
        with self.assertRaises(NotFoundError): make().get_project("nope")
    def test_demo_seed_stats_and_audit(self):
        r = seed_demo(); s = r.stats()
        self.assertEqual(s["credits_issued"], "10200.00000000"); self.assertTrue(s["audit_valid"])
        self.assertEqual(r.holder_portfolio("buyer-demo")["total_credits_tonnes_co2e"], "200")
if __name__ == "__main__": unittest.main()
