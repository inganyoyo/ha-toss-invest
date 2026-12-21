"""Holding entities with a non-ASCII name get an English entity id from the symbol."""

from __future__ import annotations

from dataclasses import replace

from custom_components.toss_invest.entity import holding_object_id
from custom_components.toss_invest.models import Holding


def _holding(name: str, symbol: str) -> Holding:
    base = Holding.__new__(Holding)
    for f in Holding.__dataclass_fields__:
        object.__setattr__(base, f, None)
    return replace(base, name=name, symbol=symbol)


def test_korean_name_uses_symbol() -> None:
    assert (
        holding_object_id(_holding("스페이스X", "US20261210001"), "market_value")
        == "toss_us20261210001_market_value"
    )


def test_ascii_name_keeps_default() -> None:
    assert holding_object_id(_holding("Apple", "AAPL"), "market_value") is None
