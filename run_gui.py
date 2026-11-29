from __future__ import annotations

import os
import sys
from pathlib import Path

from dwarf_alpaca.gui.app import main
from dwarf_alpaca.runtime_paths import ensure_app_data_directory, is_frozen


def _set_working_directory() -> None:
    # Relative paths (.env, dwarf-alpaca.yaml, var/) resolve against this folder.
    # Packaged builds use the folder beside the .exe on Windows and
    # ~/Library/Application Support/dwarfAlp on macOS.
    if is_frozen() or "DWARF_ALPACA_DATA_DIR" in os.environ:
        base_dir = ensure_app_data_directory()
    else:
        base_dir = Path(__file__).resolve().parent
    os.chdir(base_dir)


if __name__ == "__main__":
    if sys.platform == "darwin" and is_frozen():
        # Finder passes a process serial number argument to some launches.
        sys.argv = [arg for arg in sys.argv if not arg.startswith("-psn_")]
    _set_working_directory()
    main()
