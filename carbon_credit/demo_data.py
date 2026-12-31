"""DEMO DATA ONLY — illustrative projects, not real credits or registries."""
from .registry import CarbonRegistry

def seed_demo(registry: CarbonRegistry | None = None) -> CarbonRegistry:
    r = registry or CarbonRegistry()
    r.register_project("proj-western-ghats", "Western Ghats Reforestation (demo)", "greenworks-demo",
                       "reforestation", "IN", "VM0047-demo", 2023, "15", "0.85")
    r.submit_mrv("mrv-2025", "proj-western-ghats", "2025-01-01", "2025-12-31", "12000")
    r.verify_mrv("mrv-2025", "independent-verifier-demo")
    r.issue_credits("batch-2025", "mrv-2025", 2025, "1000", current_year=2026)
    r.transfer_tokens("batch-2025", "greenworks-demo", "buyer-demo", "250000")  # 250 credits
    r.create_pool("pool-2025", "batch-2025", "1000000", "18000", 30)  # demo quote currency
    r.retire("batch-2025", "buyer-demo", "50000", "Acme Demo Ltd", "demo offset")
    return r
