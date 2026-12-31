"""Marketplace pricing: constant-product AMM + limit-order helper maths.

The AMM pool holds credit-tokens (x) against a quote asset (y), x*y=k.
Quotes include the pool fee and price impact; ``min_out`` slippage guards
are enforced by the caller-facing ``swap_*`` methods, mirroring how an
on-chain router would protect a trader.
"""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from .errors import ValidationError, InsufficientBalanceError
from .models import require_positive, require_non_negative
from .tokenisation import apply_fee

@dataclass
class SwapQuote:
    amount_in: Decimal; amount_out: Decimal; fee: Decimal
    spot_price: Decimal; effective_price: Decimal; price_impact_percent: Decimal
    def to_dict(self): return {k: str(v) for k, v in vars(self).items()}

class AMMPool:
    def __init__(self, pool_id: str, batch_id: str, reserve_tokens, reserve_quote, fee_bps=30):
        self.pool_id, self.batch_id = pool_id, batch_id
        self.reserve_tokens = require_positive(reserve_tokens, "reserve_tokens")
        self.reserve_quote = require_positive(reserve_quote, "reserve_quote")
        if isinstance(fee_bps, bool) or int(fee_bps) != fee_bps or not (0 <= int(fee_bps) <= 1000):
            raise ValidationError("fee_bps must be a whole number 0..1000")
        self.fee_bps = int(fee_bps)
    @property
    def k(self) -> Decimal: return self.reserve_tokens * self.reserve_quote
    @property
    def spot_price(self) -> Decimal:
        """Quote currency per token."""
        return self.reserve_quote / self.reserve_tokens
    def price_per_credit(self, tokens_per_credit) -> Decimal:
        return self.spot_price * require_positive(tokens_per_credit, "tokens_per_credit")

    def _quote(self, amount_in, reserve_in, reserve_out) -> SwapQuote:
        amount_in = require_positive(amount_in, "amount_in")
        net_in, fee = apply_fee(amount_in, self.fee_bps)
        amount_out = reserve_out * net_in / (reserve_in + net_in)
        if amount_out >= reserve_out:
            raise InsufficientBalanceError("swap would drain the pool")
        spot = reserve_out / reserve_in
        effective = amount_out / amount_in
        impact = (Decimal(1) - effective / spot) * Decimal(100) if spot else Decimal(0)
        return SwapQuote(amount_in, amount_out, fee, spot, effective, impact)

    def quote_buy_tokens(self, quote_in) -> SwapQuote:
        """Spend quote currency, receive credit-tokens."""
        return self._quote(quote_in, self.reserve_quote, self.reserve_tokens)
    def quote_sell_tokens(self, tokens_in) -> SwapQuote:
        return self._quote(tokens_in, self.reserve_tokens, self.reserve_quote)

    def swap_buy_tokens(self, quote_in, min_tokens_out=Decimal(0)) -> SwapQuote:
        q = self.quote_buy_tokens(quote_in)
        if q.amount_out < require_non_negative(min_tokens_out, "min_tokens_out"):
            raise ValidationError(f"slippage guard: out {q.amount_out} < min {min_tokens_out}")
        self.reserve_quote += q.amount_in; self.reserve_tokens -= q.amount_out
        return q
    def swap_sell_tokens(self, tokens_in, min_quote_out=Decimal(0)) -> SwapQuote:
        q = self.quote_sell_tokens(tokens_in)
        if q.amount_out < require_non_negative(min_quote_out, "min_quote_out"):
            raise ValidationError(f"slippage guard: out {q.amount_out} < min {min_quote_out}")
        self.reserve_tokens += q.amount_in; self.reserve_quote -= q.amount_out
        return q
    def add_liquidity(self, tokens, quote) -> Decimal:
        """Add liquidity keeping the pool ratio; returns LP share minted (sqrt model)."""
        tokens, quote = require_positive(tokens, "tokens"), require_positive(quote, "quote")
        ratio = self.reserve_quote / self.reserve_tokens
        if abs(quote / tokens - ratio) / ratio > Decimal("0.01"):
            raise ValidationError("liquidity must be added near the current pool ratio (±1%)")
        lp = (tokens * quote).sqrt()
        self.reserve_tokens += tokens; self.reserve_quote += quote
        return lp
    def to_dict(self):
        return {"pool_id": self.pool_id, "batch_id": self.batch_id,
                "reserve_tokens": str(self.reserve_tokens), "reserve_quote": str(self.reserve_quote),
                "fee_bps": self.fee_bps, "spot_price_per_token": str(self.spot_price)}

def limit_order_fill(order_qty, order_price, market_price) -> dict:
    """Would a buy limit order fill, and at what notional? Pure helper."""
    qty, price, market = (require_positive(order_qty, "order_qty"),
                          require_positive(order_price, "order_price"),
                          require_positive(market_price, "market_price"))
    fills = market <= price
    return {"fills": fills, "fill_price": str(market if fills else price),
            "notional": str(qty * (market if fills else price))}
