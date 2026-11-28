#!/bin/bash
# Builds dist/WoodMiles.app and dist/WoodMiles-mac.dmg.   Run on a Mac:  ./scripts/build_mac.sh
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3.12}
[ -x .venv-desktop/bin/python ] || $PY -m venv .venv-desktop
.venv-desktop/bin/pip install -q -r requirements-desktop.txt "pyinstaller>=6.10"
.venv-desktop/bin/python scripts/write_defaults.py
.venv-desktop/bin/pyinstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller woodmiles.spec
rm -rf dist/WoodMiles   # the .app is the product; the plain folder is a PyInstaller by-product
echo "Self-test of the built app:"
WOODMILES_HOME="$PWD/build/selftest-home" dist/WoodMiles.app/Contents/MacOS/WoodMiles --selftest
rm -f dist/WoodMiles-mac.dmg
hdiutil create -quiet -volname "WoodMiles" -srcfolder dist/WoodMiles.app -ov -format UDZO dist/WoodMiles-mac.dmg
ls -la dist
echo "Done: dist/WoodMiles.app and dist/WoodMiles-mac.dmg"
