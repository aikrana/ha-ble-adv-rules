"""Put the integration package directory on sys.path so tests can import `engine`."""
import sys
from pathlib import Path

_PKG_DIR = str(Path(__file__).resolve().parent.parent / "custom_components" / "ble_adv_rules")
if _PKG_DIR not in sys.path:
    sys.path.insert(0, _PKG_DIR)
