"""CLI: demo | quote | retire-cost | serve.  Run: python3 -m carbon_credit.cli demo"""
from __future__ import annotations
import argparse, json, sys
from decimal import Decimal
from .demo_data import seed_demo
from .errors import CarbonError
from .tokenisation import retirement_cost

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="carbon-credit", description="Carbon credit registry + tokenisation (demo)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="run the labelled demo scenario end-to-end")
    q = sub.add_parser("quote", help="AMM quote on the demo pool")
    q.add_argument("--side", choices=["buy", "sell"], default="buy"); q.add_argument("--amount", default="100")
    rc = sub.add_parser("retire-cost", help="fiat cost of retiring fractional credits")
    rc.add_argument("--tokens", required=True); rc.add_argument("--price-per-credit", required=True)
    rc.add_argument("--tokens-per-credit", default="1000")
    s = sub.add_parser("serve", help="start the REST API + web demo")
    s.add_argument("--host", default="127.0.0.1"); s.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "demo":
            r = seed_demo()
            print("DEMO DATA — illustrative only, not real carbon credits")
            print(json.dumps({"stats": r.stats(),
                              "buyer_portfolio": r.holder_portfolio("buyer-demo"),
                              "pool": r.get_pool("pool-2025").to_dict(),
                              "certificates": [c.to_dict() for c in r.certificates.values()]}, indent=2))
        elif args.cmd == "quote":
            pool = seed_demo().get_pool("pool-2025")
            quote = pool.quote_buy_tokens(args.amount) if args.side == "buy" else pool.quote_sell_tokens(args.amount)
            print(json.dumps(quote.to_dict(), indent=2))
        elif args.cmd == "retire-cost":
            cost = retirement_cost(args.tokens, args.price_per_credit, args.tokens_per_credit)
            print(json.dumps({"tokens": args.tokens, "cost": str(cost)}))
        elif args.cmd == "serve":
            from .server import serve; serve(args.host, args.port)
    except CarbonError as exc:
        print(f"error [{exc.code}]: {exc}", file=sys.stderr); return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
