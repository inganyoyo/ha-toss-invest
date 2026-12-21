"""Shared entity support for Toss Invest account and holding devices."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import DOMAIN
from .coordinator import TossCoordinator, TossInvestRuntimeData
from .models import Holding

# Home Assistant 2026.8 added `via_device_id` to DeviceInfo and deprecated the
# identifier-based `via_device` (removed in 2027.8). Older cores only know the latter.
_SUPPORTS_VIA_DEVICE_ID = "via_device_id" in DeviceInfo.__annotations__


def _info_dict(info: Any) -> dict[str, Any]:
    """Return device info as a plain dict.

    Home Assistant 2026.12 turned DeviceInfo into a dataclass and deprecated
    unpacking it (`**info`); older versions use a TypedDict.
    """
    as_dict = getattr(info, "as_dict", None)
    return dict(as_dict()) if callable(as_dict) else dict(info)


def _portfolio_device_info(entry_id: str) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}:portfolio")},
        name="Toss Invest Portfolio",
        manufacturer="Toss Securities",
    )


def remove_registry_entries(
    hass: HomeAssistant,
    platform: Platform,
    unique_ids: Iterable[str],
) -> None:
    """Remove stale option-gated entities by non-secret registry identifiers."""
    registry = er.async_get(hass)
    for unique_id in unique_ids:
        entity_id = registry.async_get_entity_id(platform, DOMAIN, unique_id)
        if entity_id is not None:
            registry.async_remove(entity_id)


def holding_object_id(holding: Holding, key: str) -> str | None:
    """Return an English object id for a holding whose name is not ASCII.

    Home Assistant builds the entity id from the device name. A Korean stock name
    becomes a romanized slug (e.g. `seupeiseux`), which is hard to read. The
    symbol is ASCII and stable, so it is used instead. ASCII names keep the
    default id.
    """
    if holding.name.isascii():
        return None
    return f"toss_{slugify(holding.symbol)}_{key}"


class TossInvestEntity(CoordinatorEntity[TossCoordinator[Any]], Entity):
    """Base entity with non-secret registry identifiers and scoped dependencies."""

    _attr_has_entity_name = True
    dependency_groups: tuple[str, ...] = ("holdings",)
    # Domain used for the suggested entity id of holding entities.
    entity_domain: str = Platform.SENSOR

    def __init__(
        self,
        runtime: TossInvestRuntimeData,
        entry_id: str,
        holding: Holding | None = None,
    ) -> None:
        super().__init__(runtime.holdings)
        self.runtime = runtime
        self.symbol = holding.symbol if holding else None
        key = self.symbol or "portfolio"
        self._attr_unique_id = f"{entry_id}_{key}_{self.entity_description.key}"
        self._entry_id = entry_id
        if holding is None:
            self._attr_device_info = _portfolio_device_info(entry_id)
        else:
            # Only a suggestion: an entity already in the registry keeps its id.
            object_id = holding_object_id(holding, self.entity_description.key)
            if object_id is not None:
                self.entity_id = f"{self.entity_domain}.{object_id}"
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{entry_id}:{key}")},
                name=holding.name,
                manufacturer="Toss Securities",
                **(
                    {}
                    if _SUPPORTS_VIA_DEVICE_ID
                    else {"via_device": (DOMAIN, f"{entry_id}:portfolio")}  # type: ignore[typeddict-unknown-key, unused-ignore]
                ),
            )

    @property
    def device_info(self) -> DeviceInfo | None:
        """Link holding devices to the portfolio device by registry id."""
        info = self._attr_device_info
        if info is None or self.symbol is None or not _SUPPORTS_VIA_DEVICE_ID:
            return info  # type: ignore[return-value, unused-ignore]
        # Read when the platform registers the device, after `hass` is set. The
        # portfolio device may not exist yet, so get-or-create it (idempotent).
        portfolio = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=self._entry_id, **_info_dict(_portfolio_device_info(self._entry_id))
        )
        return DeviceInfo(**_info_dict(info), via_device_id=portfolio.id)  # type: ignore[typeddict-item,typeddict-unknown-key,unused-ignore]

    @property
    def holding(self) -> Holding | None:
        """Return the current holding object, including after a re-buy."""
        if self.symbol is None or self.runtime.holdings.data is None:
            return None
        return next(
            (item for item in self.runtime.holdings.data.items if item.symbol == self.symbol),
            None,
        )

    def _dependency(self, group: str) -> TossCoordinator[Any]:
        return getattr(self.runtime, group)

    def _dependency_has_data(self, group: str) -> bool:
        coordinator = self._dependency(group)
        if coordinator.data is None:
            return False
        if self.symbol is not None and group in {"prices", "candles", "warnings"}:
            return self.symbol in coordinator.data
        return True

    @property
    def available(self) -> bool:
        """Make only entities affected by a failed or missing group unavailable."""
        if self.symbol is not None and self.holding is None:
            return False
        return all(
            group not in self.runtime.stale_groups and self._dependency_has_data(group)
            for group in self.dependency_groups
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        for group in getattr(self, "listener_groups", self.dependency_groups):
            coordinator = self._dependency(group)
            if coordinator is not self.coordinator:
                self.async_on_remove(
                    coordinator.async_add_listener(self._handle_coordinator_update)
                )
