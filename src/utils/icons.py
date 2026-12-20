from pathlib import Path

ICONS_ROOT = ROOT = Path(__file__).parent.parent.parent / "resources" / "icons"


LOCK_CLOCK = str(ICONS_ROOT / "lock_clock.svg")
ERROR = str(ICONS_ROOT / "error.svg")
BLOCK = str(ICONS_ROOT / "block.svg")
ARCHIVE = str(ICONS_ROOT / "archive.svg")
VERIFIED = str(ICONS_ROOT / "verified.svg")
SCIENCE = str(ICONS_ROOT / "science.svg")
GLOBE_BOOK = str(ICONS_ROOT / "globe_block.svg")


__all__ = [
    "LOCK_CLOCK",
    "ERROR",
    "BLOCK",
    "ARCHIVE",
    "VERIFIED",
    "SCIENCE",
    "GLOBE_BOOK",
]