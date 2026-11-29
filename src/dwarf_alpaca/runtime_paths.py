"""Platform-aware locations for writable application data and bundled resources.

The Windows release is a single executable that keeps its settings, ``.env`` and
``var`` state folder beside itself. A macOS ``.app`` bundle cannot do that: the
bundle is code-signed, usually lives in the read-only ``/Applications`` folder,
and may run from a translocated read-only path. On macOS the packaged app
therefore keeps its files in ``~/Library/Application Support/dwarfAlp``.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DATA_DIR_NAME = "dwarfAlp"
DATA_DIR_ENV = "DWARF_ALPACA_DATA_DIR"

_SOURCE_ROOT = Path(__file__).resolve().parents[2]


def is_frozen() -> bool:
    """Return True inside a PyInstaller build (Windows .exe or macOS .app)."""

    return bool(getattr(sys, "frozen", False))


def is_macos() -> bool:
    return sys.platform == "darwin"


def app_data_directory() -> Path:
    """Folder holding the settings profile, ``.env`` and the ``var`` state folder.

    - ``DWARF_ALPACA_DATA_DIR`` overrides everything when set.
    - Running from source: the current working folder (all platforms).
    - Packaged Windows build: the folder containing the executable.
    - Packaged macOS build: ``~/Library/Application Support/dwarfAlp``.
    """

    override = os.environ.get(DATA_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if not is_frozen():
        return Path.cwd()
    if is_macos():
        return Path.home() / "Library" / "Application Support" / APP_DATA_DIR_NAME
    return Path(sys.executable).resolve().parent


def ensure_app_data_directory() -> Path:
    """Create the data folder if needed and return it."""

    path = app_data_directory()
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_path(*parts: str) -> Path:
    """Locate a read-only file shipped with the program, such as ``images/...``.

    PyInstaller unpacks ``--add-data`` files below ``sys._MEIPASS`` (inside
    ``Contents/Resources`` or ``Contents/Frameworks`` for a macOS bundle); a
    source checkout keeps them in the repository root.
    """

    candidates: list[Path] = []
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        candidates.append(Path(bundle_root))
    if is_frozen():
        executable_dir = Path(sys.executable).resolve().parent
        candidates.append(executable_dir)
        if is_macos():
            candidates.append(executable_dir.parent / "Resources")
    candidates.append(_SOURCE_ROOT)
    candidates.append(Path.cwd())

    for root in candidates:
        candidate = root.joinpath(*parts)
        if candidate.exists():
            return candidate
    return candidates[0].joinpath(*parts)
