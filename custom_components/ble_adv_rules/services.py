"""The ``ble_adv_rules.capture`` action."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from homeassistant.components import bluetooth
from homeassistant.components.bluetooth import MONOTONIC_TIME, BluetoothServiceInfoBleak
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .compat import vol
from .const import DOMAIN
from .engine.ad import normalize_address
from .engine.capture import CaptureCollector
from .runtime import advert_from_service_info, async_get_dispatcher, async_merge_cached_adverts

_LOGGER = logging.getLogger(__name__)

SERVICE_CAPTURE = "capture"

ATTR_DURATION = "duration"
ATTR_ADDRESS = "address"
ATTR_MIN_RSSI = "min_rssi"
ATTR_CHANGED_ONLY = "changed_only"
ATTR_MAX_DEVICES = "max_devices"
ATTR_MAX_PAYLOADS = "max_payloads"

CAPTURE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DURATION, default=10): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=120)
        ),
        vol.Optional(ATTR_ADDRESS): cv.string,
        vol.Optional(ATTR_MIN_RSSI): vol.Coerce(int),
        vol.Optional(ATTR_CHANGED_ONLY, default=False): cv.boolean,
        vol.Optional(ATTR_MAX_DEVICES, default=20): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=100)
        ),
        vol.Optional(ATTR_MAX_PAYLOADS, default=10): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=50)
        ),
    }
)


async def _async_capture(call: ServiceCall) -> ServiceResponse:
    """Listen for ``duration`` seconds and report what was heard."""
    hass = call.hass
    data = call.data
    address: str | None = None
    if data.get(ATTR_ADDRESS):
        try:
            address = normalize_address(data[ATTR_ADDRESS])
        except ValueError as err:
            raise ServiceValidationError(
                f"Invalid Bluetooth address {data[ATTR_ADDRESS]!r}; use the form AA:BB:CC:DD:EE:FF"
            ) from err

    started = MONOTONIC_TIME()
    collector = CaptureCollector(
        started,
        address=address,
        min_rssi=data.get(ATTR_MIN_RSSI),
        max_payloads=data[ATTR_MAX_PAYLOADS],
    )

    unsubscribe: Callable[[], None]
    register_per_packet = getattr(bluetooth, "async_register_advertisement_callback", None)
    if address is not None and register_per_packet is not None:
        # Fires per packet, so repeated identical payloads are counted.
        @callback
        def _on_info(info: BluetoothServiceInfoBleak) -> None:
            if info.time < started:
                return
            try:
                collector.add(advert_from_service_info(info))
            except Exception:  # noqa: BLE001 - never raise into the Bluetooth callback
                _LOGGER.debug("Capture could not decode %s", info.address, exc_info=True)

        unsubscribe = register_per_packet(hass, _on_info, address)
    else:
        unsubscribe = async_get_dispatcher(hass).subscribe(collector.add)

    try:
        await asyncio.sleep(data[ATTR_DURATION])
    finally:
        unsubscribe()
    # Devices repeating identical bytes are not dispatched; pick them up from the cache.
    async_merge_cached_adverts(hass, collector)

    return collector.report(
        changed_only=data[ATTR_CHANGED_ONLY],
        max_devices=data[ATTR_MAX_DEVICES],
        now=MONOTONIC_TIME(),
    )


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the integration's actions."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_CAPTURE,
        _async_capture,
        schema=CAPTURE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
