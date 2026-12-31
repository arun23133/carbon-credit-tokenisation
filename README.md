# Carbon Credit Tokenisation

A carbon-credit **registry + fractional tokenisation platform**: project
registration, MRV (measurement / reporting / verification) tracking, credit
issuance by vintage with a permanence buffer, fractional tokens, retirement
certificates, a constant-product AMM marketplace, compliance checks and a
hash-chained audit trail — as a tested Python application (stdlib only),
a REST API with a web demo UI, a CLI, and dependency-free Solidity contracts.

> ⚠️ **Unaudited, testnet / educational use only.** The Solidity contracts
> have not been security-audited and must not custody real credits or funds.
> This is not a certified registry (not Verra / Gold Standard) and the
> compliance rules are a demo rule-set. All example data is labelled demo
> data; no real projects, credits, users or volumes are claimed.

## Why this exists

Voluntary carbon markets struggle with three integrity problems: credits
issued twice for the same reduction, credits retired twice (or resold after
retirement), and opaque MRV. This project encodes the defences as executable
rules instead of prose:

- **Double-issuance guard** — one issuance per verified MRV record, ever;
  overlapping verified monitoring periods are rejected.
- **Independent verification** — a project owner cannot verify their own MRV.
- **Permanence buffer** — a configurable % of measured tonnes is withheld at
  issuance (≥10% enforced for reforestation / soil-carbon).
- **Retirement = burn + certificate** — retired credits leave circulation
  permanently and produce an auditable certificate record.
- **Tamper-evident audit trail** — every mutation is hash-chained; editing
  history breaks verification.
- **Fractional ownership** — 1 credit = 1 tCO₂e; batches mint
  `tokens_per_credit` tokens per credit (default 1,000), so a buyer can own
  and retire 0.25 credits. All maths is `Decimal`-exact with dust reconciled.

## Features

**Python (stdlib only, Python 3.10+)**
- `carbon_credit/registry.py` — thread-safe application service: projects,
  MRV lifecycle, issuance, transfers, retirement, AMM pools, portfolios, stats.
- `carbon_credit/tokenisation.py` — fractional conversion, fees (bps),
  pro-rata splits that sum exactly, buffer maths, retirement costing.
- `carbon_credit/marketplace.py` — constant-product AMM (x·y=k) with fees,
  price-impact quotes, slippage guards, liquidity-ratio checks; limit-order helper.
- `carbon_credit/compliance.py` — additionality threshold, buffer rules,
  vintage-age limits, double-counting and double-retirement checks; reports
  *every* violation, not just the first.
- `carbon_credit/audit.py` — append-only SHA-256 hash-chained audit trail.
- `carbon_credit/server.py` — REST API (`http.server`) + web demo UI, typed
  JSON errors mapped to HTTP status codes.
- `carbon_credit/cli.py` — `demo`, `quote`, `retire-cost`, `serve`.

**Solidity (`^0.8.20`, no external dependencies)**
- `contracts/CarbonCreditToken.sol` — fractional credit token per batch/vintage:
  mint, ERC-20-style transfers/allowances, `retire()` burn with certificate
  event, freeze, pause, two-step ownership, credits-per-holder views.
- `contracts/CarbonRegistry.sol` — project registration, MRV submission and
  independent verification (owner-approved verifier role via `setVerifier`,
  never the project owner; overlapping verified periods rejected),
  buffer-withholding issuance (buffer rounded up) with the
  double-issuance guard, suspension, pause, two-step ownership.

## Architecture

```
web/index.html ──► server.py (REST, validation, error mapping)
cli.py ──────────► registry.py (application service, locks, audit writes)
                        ├── models.py       domain types + invariants
                        ├── compliance.py   integrity rules (pure)
                        ├── tokenisation.py fractional maths (pure, Decimal)
                        ├── marketplace.py  AMM pricing (pure-ish)
                        └── audit.py        hash-chained trail
contracts/*.sol — on-chain mirror of issuance/retirement semantics
```

Design choices: pure maths/compliance modules are independently testable;
state sits behind the registry service so in-memory dicts can be swapped for
Postgres without touching domain logic; typed errors (`errors.py`) carry
HTTP status so the API layer stays thin. See `docs/ARCHITECTURE.md`.

## Quickstart

```bash
git clone https://github.com/arun23133/carbon-credit-tokenisation.git
cd carbon-credit-tokenisation
python3 -m carbon_credit.cli demo
python3 -m carbon_credit.cli quote --side buy --amount 180
python3 -m carbon_credit.cli retire-cost --tokens 500 --price-per-credit 18
python3 examples/demo.py
python3 -m unittest discover -s tests -v
python3 -m carbon_credit.cli serve        # API + UI on http://127.0.0.1:8765
# or: docker build -t carbon-credit . && docker run -p 8765:8765 carbon-credit
```

Real output (demo data):

```json
$ python3 -m carbon_credit.cli quote --side buy --amount 180
{
  "amount_in": "180",
  "amount_out": "9871.580343970612988504609048",
  "fee": "0.54000000",
  "spot_price": "55.55555555555555555555555556",
  "effective_price": "54.84211302205896104724782804",
  "price_impact_percent": "1.284196560293870114953909540"
}
$ python3 -m carbon_credit.cli retire-cost --tokens 500 --price-per-credit 18
{"tokens": "500", "cost": "9.0"}
```

The demo scenario registers a reforestation project (demo), verifies
12,000 tCO₂e of MRV, withholds a 15% buffer, issues 10,200 credits as
10,200,000 tokens, seeds an AMM pool and retires 50 credits with a certificate.

## API sketch

`GET /api/health|stats|projects|batches|pools|audit` ·
`POST /api/projects`, `POST /api/projects/{id}/mrv`, `POST /api/mrv/{id}/verify`,
`POST /api/batches`, `POST /api/transfer`, `POST /api/retire`, `POST /api/pools` ·
`GET /api/pools/{id}/quote?side=buy&amount=100` · `GET /api/portfolio/{holder}`

## Honest positioning & limitations

Built to production *engineering* standards (typed errors, Decimal money,
concurrency locks, audit chain, 52 tests, CI, Docker) — but it is a
reference implementation, not a live registry: state is in-memory, there is
no authn/z, no persistence, no real verifier integration, and the contracts
are unaudited. Production would need: a database + migrations, authenticated
roles (owner/verifier/registry-admin), external anchoring of the audit head
hash, contract audit + supply caps tied to verified issuance, and legal/
methodology certification. Those are roadmap items, not hidden gaps.

## Roadmap

- Postgres persistence + Alembic-style migrations; JWT auth with role scopes
- Order-book market alongside the AMM; vintage/project quality pricing
- Merkle-proof retirement certificates; audit-head anchoring on-chain
- Foundry test suite for contracts; third-party audit before any mainnet use

## Tests

52 tests (`tests/`): registry lifecycle and guards, tokenisation maths,
AMM behaviour, compliance, audit tamper-detection, REST API and CLI.

Contracts compile cleanly with solc 0.8.26 (optimizer enabled); that is
not an audit — see the warning at the top.

## License

MIT — see `LICENSE`. Contributions welcome, see `CONTRIBUTING.md`.
