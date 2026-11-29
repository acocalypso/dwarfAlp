# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the macOS application bundle (dwarfAlp.app).

Build with scripts/build_macos.sh, or directly:

    uv run pyinstaller --noconfirm --clean packaging/macos/dwarfalp-macos.spec

The Windows release keeps using the one-file command in
.github/workflows/release-windows.yml. The differences on macOS are:

- a one-folder ``.app`` bundle instead of a one-file executable (a one-file
  bundle would unpack itself on every start and cannot be code-signed properly);
- an ``.icns`` icon and an Info.plist with the Bluetooth and local-network
  usage descriptions macOS requires before it lets the app use BLE or the LAN;
- no bootloader splash (PyInstaller does not support it on macOS); the app
  shows its own Qt splash instead.
"""

import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve().parents[1]  # noqa: F821 - injected by PyInstaller
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
    "version"
]
APP_NAME = "dwarfAlp"
EXECUTABLE_NAME = "DwarfAlpacaGUI"
BUNDLE_ID = "io.github.acocalypso.dwarfalp"

datas = [
    (str(ROOT / "images" / "dwarfalplogo.png"), "images"),
    (str(ROOT / "images" / "splash.png"), "images"),
]
datas += copy_metadata("dwarf-alpaca")
datas += collect_data_files("tzdata")

hiddenimports = []
# bleak selects its backend at runtime; make sure the CoreBluetooth one is packed.
hiddenimports += collect_submodules("bleak.backends.corebluetooth")

a = Analysis(  # noqa: F821
    [str(ROOT / "run_gui.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=EXECUTABLE_NAME,
    debug=False,
    strip=False,
    upx=False,
    console=False,
    argv_emulation=False,
    target_arch=None,  # the architecture of the Python that runs the build
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=EXECUTABLE_NAME,
)
app = BUNDLE(  # noqa: F821
    coll,
    name=f"{APP_NAME}.app",
    icon=str(ROOT / "images" / "dwarfalplogo.icns"),
    bundle_identifier=BUNDLE_ID,
    version=VERSION,
    info_plist={
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": "13.0",
        "LSApplicationCategoryType": "public.app-category.utilities",
        "NSHighResolutionCapable": True,
        # The log and status colours are designed for a light background.
        "NSRequiresAquaSystemAppearance": True,
        "NSHumanReadableCopyright": "dwarfAlp contributors. GPL-3.0-only.",
        "NSBluetoothAlwaysUsageDescription": (
            "dwarfAlp uses Bluetooth to find your DWARF telescope and send it "
            "your Wi-Fi settings."
        ),
        "NSLocalNetworkUsageDescription": (
            "dwarfAlp connects to your DWARF telescope on the local network and "
            "lets astronomy software discover the Alpaca server."
        ),
    },
)
