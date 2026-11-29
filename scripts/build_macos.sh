#!/usr/bin/env bash
# Build dwarfAlp.app and a .dmg on macOS.
#
#   scripts/build_macos.sh            build dist/dwarfAlp.app and the .dmg
#   scripts/build_macos.sh --no-dmg   build only the .app
#   scripts/build_macos.sh --test     also run lint and tests first
#
# Optional environment:
#   CODESIGN_IDENTITY   "Developer ID Application: ..." to sign for distribution.
#                       Without it the app is ad-hoc signed, which is enough to
#                       run it on the Mac that built it.
#   PYTHON_VERSION      Python used for the build (default 3.12).
set -euo pipefail

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "This script builds the macOS app and must run on macOS." >&2
  exit 1
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

MAKE_DMG=1
RUN_TESTS=0
for argument in "$@"; do
  case "$argument" in
    --no-dmg) MAKE_DMG=0 ;;
    --test) RUN_TESTS=1 ;;
    *) echo "Unknown option: $argument" >&2; exit 2 ;;
  esac
done

PYTHON_VERSION="${PYTHON_VERSION:-3.12}"
APP_NAME="dwarfAlp"
APP_PATH="dist/${APP_NAME}.app"

# --- uv ----------------------------------------------------------------------
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v uv >/dev/null 2>&1; then
  echo "==> Installing uv (Python package manager) into ~/.local/bin"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

# A .venv that points at /usr/bin/python3 was made on another machine or from
# Apple's command-line-tools stub; uv cannot reuse it, so start clean.
if [[ -L .venv/bin/python && "$(readlink .venv/bin/python)" == /usr/bin/* ]]; then
  echo "==> Removing a .venv that was not created by this build"
  rm -rf .venv
fi

echo "==> Installing locked dependencies (Python ${PYTHON_VERSION})"
export UV_PYTHON_PREFERENCE=only-managed
uv sync --extra development --locked --python "${PYTHON_VERSION}"

VERSION="$(uv run python -c "import pathlib, tomllib; print(tomllib.loads(pathlib.Path('pyproject.toml').read_text(encoding='utf-8'))['project']['version'])")"
ARCH="$(uv run python -c "import platform; print(platform.machine())")"
DMG_PATH="dist/${APP_NAME}-${VERSION}-macos-${ARCH}.dmg"

if [[ "$RUN_TESTS" == "1" ]]; then
  echo "==> Running lint and tests"
  uv run ruff check src tests
  QT_QPA_PLATFORM=offscreen uv run pytest -q -p no:cacheprovider
fi

# --- build -------------------------------------------------------------------
echo "==> Building ${APP_NAME} ${VERSION} for ${ARCH}"
rm -rf "build/dwarfalp-macos" "dist/DwarfAlpacaGUI" "$APP_PATH"
uv run pyinstaller --noconfirm --clean packaging/macos/dwarfalp-macos.spec

if [[ ! -d "$APP_PATH" ]]; then
  echo "Build failed: $APP_PATH was not created." >&2
  exit 1
fi
rm -rf "dist/DwarfAlpacaGUI"

# --- sign --------------------------------------------------------------------
xattr -cr "$APP_PATH"
if [[ -n "${CODESIGN_IDENTITY:-}" ]]; then
  echo "==> Signing with ${CODESIGN_IDENTITY}"
  codesign --force --deep --options runtime --timestamp \
    --entitlements packaging/macos/entitlements.plist \
    --sign "$CODESIGN_IDENTITY" "$APP_PATH"
else
  echo "==> Ad-hoc signing"
  codesign --force --deep --sign - "$APP_PATH"
fi
codesign --verify --deep --strict "$APP_PATH"

# --- disk image --------------------------------------------------------------
if [[ "$MAKE_DMG" == "1" ]]; then
  echo "==> Creating ${DMG_PATH}"
  STAGING="$(mktemp -d)"
  trap 'rm -rf "$STAGING"' EXIT
  ditto "$APP_PATH" "$STAGING/${APP_NAME}.app"
  ln -s /Applications "$STAGING/Applications"
  rm -f "$DMG_PATH"
  hdiutil create -volname "${APP_NAME} ${VERSION}" -srcfolder "$STAGING" \
    -ov -format UDZO "$DMG_PATH" >/dev/null
  (cd dist && shasum -a 256 "$(basename "$DMG_PATH")" > SHA256SUMS-macos-${ARCH}.txt)
fi

echo
echo "Done."
echo "  App:  $ROOT/$APP_PATH"
[[ "$MAKE_DMG" == "1" ]] && echo "  DMG:  $ROOT/$DMG_PATH"
echo "Drag ${APP_NAME}.app to Applications, or open it straight from dist/."
