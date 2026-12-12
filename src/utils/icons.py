from pathlib import Path

ICONS_ROOT = ROOT = Path(__file__).parent.parent.parent / "resources" / "icons"


LOCK_CLOCK = str(ICONS_ROOT / "lock_clock.svg")


__all__ = [
    "LOCK_CLOCK",
]