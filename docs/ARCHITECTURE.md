# Architecture & QA notes

## Layers
1. **Pure domain** (`models`, `compliance`, `tokenisation`, `marketplace` maths):
   no I/O, Decimal only, unit-tested directly. Invariants live in model
   `__post_init__` so invalid objects cannot be constructed.
2. **Application service** (`registry.CarbonRegistry`): owns state, locks
   (`threading.RLock` around every mutation), audit writes and cross-entity
   guards (double issuance, overlapping MRV periods, balance checks).
3. **Adapters** (`server`, `cli`, `web`): parse/validate transport input,
   map typed errors to HTTP status / exit codes, never leak stack traces.
4. **Contracts**: mirror issuance/retirement semantics on-chain; the Python
   service is the reference for business rules until contracts are audited.

## Key decisions
- **Decimal everywhere** for tonnes/tokens/money; token quantum 1e-8 with
  dust assigned deterministically (largest holder) so splits sum exactly.
- **Buffer withheld, not minted**: buffer credits never enter token supply.
- **Retirement is a burn**, not a flag — supply itself shrinks.
- **Audit hash chain** gives tamper-evidence locally; production should
  anchor the head hash externally (on-chain / transparency log).
- **In-memory state** behind the service interface is a deliberate scope
  line for a reference implementation; persistence is the first roadmap item.

## QA
- 52 unittest cases: lifecycle, every guard, AMM invariants (k non-decreasing
  with fees, round-trip loss), audit tamper detection, live HTTP API on an
  ephemeral port, CLI output.
- CI runs the suite on Python 3.10–3.12 plus a CLI smoke test.
- Solidity: all contracts compile cleanly with solc 0.8.26 (optimizer on,
  no errors/warnings). Compilation is not an audit and not a test suite —
  add Foundry tests and a third-party audit before any deployment.
