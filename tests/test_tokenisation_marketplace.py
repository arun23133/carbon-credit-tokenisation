import unittest
from decimal import Decimal
from carbon_credit.tokenisation import *
from carbon_credit.marketplace import AMMPool, limit_order_fill
from carbon_credit.audit import AuditTrail
from carbon_credit.compliance import check_retirement
from carbon_credit.models import CreditBatch
from carbon_credit.errors import ValidationError

class TestTokenisation(unittest.TestCase):
    def test_credits_tokens_roundtrip(self):
        self.assertEqual(credits_to_tokens("2.5", "1000"), Decimal("2500.0"))
        self.assertEqual(tokens_to_credits("2500", "1000"), Decimal("2.5"))
    def test_fee(self):
        net, fee = apply_fee("1000", 30); self.assertEqual((net, fee), (Decimal("997.00000000"), Decimal("3.00000000")))
    def test_fee_bounds(self):
        with self.assertRaises(ValidationError): apply_fee("100", 10001)
    def test_split_sums_exactly_with_dust(self):
        parts = split_pro_rata("100", {"a": Decimal(1), "b": Decimal(1), "c": Decimal(1)})
        self.assertEqual(sum(parts.values()), Decimal("100"))
    def test_split_weighted(self):
        parts = split_pro_rata("1000", {"a": Decimal(3), "b": Decimal(1)})
        self.assertEqual(parts["a"], Decimal("750.00000000"))
    def test_issuance_after_buffer(self):
        self.assertEqual(issuance_after_buffer("12000", "15"),
                         (Decimal("10200.00000000"), Decimal("1800.00000000")))
    def test_retirement_cost(self):
        self.assertEqual(retirement_cost("500", "18", "1000"), Decimal("9.0"))
    def test_footprint_across_batches(self):
        total = portfolio_footprint_covered({"b1": Decimal(500), "b2": Decimal(200)},
                                            {"b1": Decimal(1000), "b2": Decimal(100)})
        self.assertEqual(total, Decimal("2.5"))

class TestAMM(unittest.TestCase):
    def pool(self): return AMMPool("pool1", "b1", "1000000", "18000", 30)
    def test_spot_and_credit_price(self):
        p = self.pool(); self.assertEqual(p.spot_price, Decimal("0.018"))
        self.assertEqual(p.price_per_credit("1000"), Decimal("18.000"))
    def test_buy_quote_has_impact_and_fee(self):
        q = self.pool().quote_buy_tokens("180")
        self.assertGreater(q.amount_out, Decimal(9000)); self.assertLess(q.amount_out, Decimal(10000))
        self.assertGreater(q.price_impact_percent, Decimal(0))
    def test_swap_updates_reserves_and_k_grows_with_fee(self):
        p = self.pool(); k0 = p.k; p.swap_buy_tokens("180")
        self.assertGreaterEqual(p.k, k0); self.assertEqual(p.reserve_quote, Decimal("18180"))
    def test_slippage_guard(self):
        with self.assertRaises(ValidationError): self.pool().swap_buy_tokens("180", min_tokens_out="999999")
    def test_sell_roundtrip_loses_to_fees_and_impact(self):
        p = self.pool(); bought = p.swap_buy_tokens("180").amount_out
        back = p.swap_sell_tokens(bought).amount_out
        self.assertLess(back, Decimal("180"))
    def test_add_liquidity_ratio_guard(self):
        p = self.pool()
        with self.assertRaises(ValidationError): p.add_liquidity("1000", "1000")
        self.assertGreater(p.add_liquidity("100000", "1800"), Decimal(0))
    def test_limit_order(self):
        self.assertTrue(limit_order_fill("10", "20", "18")["fills"])
        self.assertFalse(limit_order_fill("10", "20", "21")["fills"])

class TestAuditCompliance(unittest.TestCase):
    def test_hash_chain_verifies(self):
        a = AuditTrail(); a.append("alice", "x", "s1"); a.append("bob", "y", "s1")
        self.assertTrue(a.verify()); self.assertEqual(len(a.for_subject("s1")), 2)
    def test_tampering_detected(self):
        a = AuditTrail(); a.append("alice", "x", "s1"); a.append("bob", "y", "s1")
        object.__setattr__(a._entries[0], "details", "forged")
        self.assertFalse(a.verify())
    def test_retirement_compliance(self):
        batch = CreditBatch("b1", "p1", "m1", 2025, Decimal(10), Decimal(1))
        self.assertTrue(check_retirement(batch, Decimal(5)).ok)
        self.assertFalse(check_retirement(batch, Decimal(11)).ok)
if __name__ == "__main__": unittest.main()
