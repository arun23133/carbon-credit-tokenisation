"""End-to-end demo with DEMO DATA ONLY (not real carbon credits).
Run from repo root:  python3 examples/demo.py
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from carbon_credit.demo_data import seed_demo

if __name__ == "__main__":
    registry = seed_demo()
    print("DEMO DATA — illustrative only")
    print(json.dumps(registry.stats(), indent=2))
    pool = registry.get_pool("pool-2025")
    print("Buy tokens with 180 quote units:", pool.quote_buy_tokens("180").to_dict())
    print("Buyer portfolio:", json.dumps(registry.holder_portfolio("buyer-demo"), indent=2))
