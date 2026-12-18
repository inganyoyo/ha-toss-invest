"""DeviceInfo compatibility: TypedDict (older HA) and dataclass with as_dict() (2026.12+)."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from custom_components.toss_invest.entity import _info_dict


@dataclass
class _DataclassInfo:
    identifiers: set[tuple[str, str]]
    name: str

    def as_dict(self) -> dict[str, object]:
        return asdict(self)

    def keys(self) -> list[str]:  # pragma: no cover - must never be called
        raise AssertionError("DeviceInfo must not be unpacked directly")


def test_info_dict_accepts_typed_dict() -> None:
    info = {"identifiers": {("toss_invest", "x")}, "name": "Portfolio"}
    assert _info_dict(info) == info


def test_info_dict_uses_as_dict_for_dataclass() -> None:
    info = _DataclassInfo(identifiers={("toss_invest", "x")}, name="Portfolio")
    assert _info_dict(info) == {"identifiers": {("toss_invest", "x")}, "name": "Portfolio"}
