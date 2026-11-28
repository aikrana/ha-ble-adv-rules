"""Pick the schema-validation library Home Assistant itself uses.

Home Assistant core switched from ``voluptuous`` to ``probatio`` (a drop-in
replacement) in 2026.10. Every module that builds schemas imports ``vol`` from
here so the two libraries are never mixed.
"""
from __future__ import annotations

from homeassistant.const import MAJOR_VERSION, MINOR_VERSION

if (MAJOR_VERSION, MINOR_VERSION) >= (2026, 10):
    import probatio as vol
else:
    import voluptuous as vol

__all__ = ["vol"]
