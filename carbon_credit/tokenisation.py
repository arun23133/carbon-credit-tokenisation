"""Fractional-tokenisation maths (pure functions, Decimal-exact).

A credit batch of ``C`` credits at ``T`` tokens/credit mints ``C*T`` tokens.
Fees are taken in tokens (never silently in credits) and every split is
reconciled so ``sum(parts) + fee + dust == total`` — dust is returned to the
caller instead of vanishing, which is where naive implementations leak value.
"""
from __future__ import annotations
from decimal import Decimal, ROUND_DOWN
from .errors import ValidationError
from .models import require_positive, require_non_negative

Q8 = Decimal("0.00000001")  # token quantum: 1e-8 token

def credits_to_tokens(credits, tokens_per_credit) -> Decimal:
    return require_non_negative(credits, "credits") * require_positive(tokens_per_credit, "tokens_per_credit")

def tokens_to_credits(tokens, tokens_per_credit) -> Decimal:
    return require_non_negative(tokens, "tokens") / require_positive(tokens_per_credit, "tokens_per_credit")

def apply_fee(amount, fee_bps) -> tuple[Decimal, Decimal]:
    """Return (net, fee). fee_bps: basis points, 0..10000."""
    amount = require_non_negative(amount, "amount")
    bps = require_non_negative(fee_bps, "fee_bps")
    if bps > Decimal(10000):
        raise ValidationError("fee_bps must be 0..10000")
    fee = (amount * bps / Decimal(10000)).quantize(Q8, rounding=ROUND_DOWN)
    return amount - fee, fee

def split_pro_rata(total, weights: dict[str, Decimal]) -> dict[str, Decimal]:
    """Split ``total`` by weights, quantised down; residual dust goes to the
    largest holder (deterministic tie-break by name) so the split sums exactly."""
    total = require_non_negative(total, "total")
    if not weights:
        raise ValidationError("weights must not be empty")
    clean = {k: require_non_negative(v, f"weight[{k}]") for k, v in weights.items()}
    weight_sum = sum(clean.values(), Decimal(0))
    if weight_sum <= 0:
        raise ValidationError("weights must sum to > 0")
    parts = {k: (total * v / weight_sum).quantize(Q8, rounding=ROUND_DOWN) for k, v in clean.items()}
    dust = total - sum(parts.values(), Decimal(0))
    if dust:
        largest = sorted(clean, key=lambda k: (-clean[k], k))[0]
        parts[largest] += dust
    return parts

def issuance_after_buffer(measured_tonnes, buffer_percent) -> tuple[Decimal, Decimal]:
    """Return (issuable_credits, buffer_credits). Buffer is withheld, not issued."""
    measured = require_positive(measured_tonnes, "measured_tonnes")
    pct = require_non_negative(buffer_percent, "buffer_percent")
    if pct > Decimal(90):
        raise ValidationError("buffer_percent must be 0..90")
    buffer = (measured * pct / Decimal(100)).quantize(Q8, rounding=ROUND_DOWN)
    return measured - buffer, buffer

def retirement_cost(tokens_needed, price_per_credit, tokens_per_credit) -> Decimal:
    """Fiat cost to retire the credits represented by ``tokens_needed``."""
    credits = tokens_to_credits(tokens_needed, tokens_per_credit)
    return credits * require_non_negative(price_per_credit, "price_per_credit")

def portfolio_footprint_covered(holdings_tokens: dict[str, Decimal],
                                tokens_per_credit_by_batch: dict[str, Decimal]) -> Decimal:
    """Total tonnes CO2e a set of token holdings represents, across batches."""
    total = Decimal(0)
    for batch_id, tokens in holdings_tokens.items():
        if batch_id not in tokens_per_credit_by_batch:
            raise ValidationError(f"unknown batch {batch_id!r}")
        total += tokens_to_credits(tokens, tokens_per_credit_by_batch[batch_id])
    return total
