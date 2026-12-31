import unittest
from carbon_credit.errors import ValidationError, ComplianceError
from carbon_credit.models import require_non_negative
from carbon_credit.registry import CarbonRegistry
from carbon_credit.tokenisation import apply_fee

class TestQARegressions(unittest.TestCase):
    def test_require_non_negative_invalid_is_typed(self):
        with self.assertRaises(ValidationError):
            require_non_negative("not-a-number", "x")
    def test_apply_fee_nan_rejected(self):
        with self.assertRaises(ValidationError):
            apply_fee("100", "nan")
    def test_mrv_bad_date_rejected(self):
        r = CarbonRegistry()
        r.register_project("p1", "Demo", "owner1", "other", "IN", "VM0001", 2023)
        with self.assertRaises(ValidationError):
            r.submit_mrv("m1", "p1", "not-a-date", "2025-12-31", "100")
    def test_suspended_project_blocks_mrv(self):
        r = CarbonRegistry()
        r.register_project("p1", "Demo", "owner1", "other", "IN", "VM0001", 2023)
        r.suspend_project("p1")
        with self.assertRaises(ComplianceError):
            r.submit_mrv("m1", "p1", "2025-01-01", "2025-12-31", "100")
    def test_future_vintage_rejected(self):
        r = CarbonRegistry()
        r.register_project("p1", "Demo", "owner1", "other", "IN", "VM0001", 2023)
        r.submit_mrv("m1", "p1", "2025-01-01", "2025-12-31", "100")
        r.verify_mrv("m1", "verifier1")
        with self.assertRaises(ComplianceError):
            r.issue_credits("b1", "m1", 2099, current_year=2026)
if __name__ == "__main__":
    unittest.main()
