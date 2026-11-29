# Releases and generated documentation

## Windows executable

`pyproject.toml` is the single declared project-version source. The package reads that
installed metadata at runtime, and the Control Center displays it in its title and
**Help > About dwarfAlp** dialog.

`.github/workflows/release-windows.yml` runs on manual dispatch or a matching `v*`
tag. It reads `[project].version`, derives the release tag (`0.1.0` becomes `v0.1.0`),
installs locked dependencies, runs Ruff and pytest, builds the one-file GUI, uploads a
versioned workflow artifact, and creates the matching GitHub release with generated
release notes and a SHA-256 file. Manual runs no longer ask for a separate version.

To prepare the next release, update `version` in `pyproject.toml`, refresh `uv.lock`,
commit and push the change, and manually run **Build and release Windows executable**.
If the workflow is started by pushing a tag, that tag must exactly match the derived
project tag or the job fails.

Reproduce its build on Windows:

```powershell
New-Item -ItemType Directory -Path var -Force | Out-Null
uv run pyinstaller `
  --noconfirm `
  --clean `
  --onefile `
  --windowed `
  --name DwarfAlpacaGUI `
  --icon "images\dwarfalplogo.ico" `
  --splash "images\splash.png" `
  --add-data "images;images" `
  --add-data "var;var" `
  --collect-data "tzdata" `
  --copy-metadata "dwarf-alpaca" `
  --paths "src" `
  "run_gui.py"
```

The result is `dist/DwarfAlpacaGUI.exe`. `--splash` shows `images/splash.png` while
the one-file executable unpacks (it needs Tcl/Tk, which the Windows Python builds
include); the program closes it once the window is up. A second start while the
program is running only shows "already running" (lock file in `var/`).

`run_gui.py` and `images/` stay in their current locations because both the workflow and frozen-runtime asset resolution use
them. The local `DwarfAlpacaGUI.spec` is generated/ignored and is not a clean-checkout
build input.

## macOS application

`.github/workflows/release-macos.yml` runs on the same triggers and builds one disk
image per architecture (`macos-latest` for Apple silicon, `macos-15-intel` for Intel),
because the bundled binary wheels are not universal. Each job runs
`scripts/build_macos.sh --test`, which installs the locked dependencies, runs Ruff
and pytest, builds `dist/dwarfAlp.app` from `packaging/macos/dwarfalp-macos.spec`,
signs it ad hoc, and wraps it in `dwarfAlp-<version>-macos-<arch>.dmg` with a
checksum file. The images are attached to the same GitHub release as the Windows
executable.

Reproduce the build on a Mac:

```bash
scripts/build_macos.sh
```

Differences from the Windows build, all contained in the spec and
`src/dwarf_alpaca/runtime_paths.py`:

- A one-folder `.app` bundle instead of a one-file executable, with
  `images/dwarfalplogo.icns` (regenerate with `packaging/macos/make_icns.py`).
- `Info.plist` carries the Bluetooth and local-network usage descriptions; without
  them macOS terminates the app on first BLE use.
- PyInstaller has no bootloader splash on macOS, so the app shows its Qt splash.
- Settings, `.env`, and `var` live in `~/Library/Application Support/dwarfAlp`
  because a bundle is read-only.
- The discovery responder binds to `0.0.0.0`; macOS does not deliver broadcasts to a
  socket bound to one adapter address.

The builds are not notarized. To distribute a notarized build, set
`CODESIGN_IDENTITY` and submit the resulting `.dmg` with `xcrun notarytool`.

## GitHub Pages

`.github/workflows/docs-pages.yml` regenerates and publishes `docs/site/` after
relevant changes on `main`. Generate locally with:

```powershell
uv run python scripts/generate_api_site.py
uv run python -m http.server 8000 --directory docs/site
```

Then open <http://127.0.0.1:8000>. The generated JSON files are API/inventory output;
`index.html`, `swagger.html`, CSS, and JavaScript are the authored presentation shell.
Do not manually patch generated JSON—change its source or generator instead.

The APK inventory and WebSocket registry have a separate regeneration step documented
in [APK analysis](../apk-analysis/README.md).
