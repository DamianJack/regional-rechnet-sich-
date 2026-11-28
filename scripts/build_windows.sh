#!/bin/bash
# Builds the Windows app (64-bit Windows 10/11) on macOS, without a Windows PC:
#   dist/WoodMiles-windows.zip  ->  unzip, double-click WoodMiles.exe
# Contains the official Windows embeddable Python, all libraries as Windows wheels, the app,
# and WoodMiles.exe (a small launcher compiled here with zig). Nothing needs installing.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
PYVER=3.12.10
PYMD5=fe8ef205f2e9c3ba44d0cf9954e1abd3          # python.org checksum of python-$PYVER-embed-amd64.zip
WORK="$ROOT/build/windows"
PKG="$WORK/WoodMiles"
VPY="$ROOT/.venv-desktop/bin/python"
[ -x "$VPY" ] || python3.12 -m venv .venv-desktop
"$VPY" -m pip install -q uv ziglang
rm -rf "$WORK" && mkdir -p "$PKG/runtime" "$PKG/app" "$ROOT/dist"

echo "1/6 Windows embeddable Python $PYVER"
curl -sfL -o "$WORK/py-embed.zip" "https://www.python.org/ftp/python/$PYVER/python-$PYVER-embed-amd64.zip"
GOT=$("$VPY" -c "import hashlib,sys; print(hashlib.md5(open(sys.argv[1],'rb').read()).hexdigest())" "$WORK/py-embed.zip")
[ "$GOT" = "$PYMD5" ] || { echo "Checksum mismatch for the Python download ($GOT)"; exit 1; }
"$VPY" -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$WORK/py-embed.zip" "$PKG/runtime"
printf 'python312.zip\r\n.\r\nLib\\site-packages\r\n..\\app\r\nimport site\r\n' > "$PKG/runtime/python312._pth"

echo "2/6 Resolving libraries for Windows"
"$VPY" -m uv pip compile -q --python-platform x86_64-pc-windows-msvc --python-version 3.12 \
  requirements-desktop.txt -o "$WORK/win-lock.txt"

echo "3/6 Installing Windows wheels"
"$VPY" -m uv pip install -q --target "$PKG/runtime/Lib/site-packages" \
  --python-platform x86_64-pc-windows-msvc --python-version 3.12 --no-deps -r "$WORK/win-lock.txt"
if find "$PKG/runtime/Lib/site-packages" \( -name '*.so' -o -name '*.dylib' \) | grep -q .; then
  echo "Found non-Windows binaries in the package"; exit 1
fi

echo "4/6 App code and data"
"$VPY" scripts/write_defaults.py
rsync -a --exclude __pycache__ --exclude '*.pyc' woodmiles_desktop.py woodmiles ui assets "$PKG/app/"
mkdir -p "$PKG/app/data"
rsync -a data/reference data/inputs data/cache "$PKG/app/data/"
cp build/defaults.json "$PKG/app/"

echo "5/6 WoodMiles.exe launcher"
cp scripts/windows/launcher.c scripts/windows/launcher.rc assets/icon.ico "$WORK/"
(cd "$WORK" && "$VPY" -m ziglang cc -target x86_64-windows-gnu -municode -Wl,--subsystem,windows -Os -s \
  launcher.c launcher.rc -o "$PKG/WoodMiles.exe")
cp "scripts/windows/README - Windows.txt" "scripts/windows/WoodMiles (show errors).bat" "$PKG/"

echo "6/6 Zipping"
rm -f "$ROOT/dist/WoodMiles-windows.zip"
"$VPY" - "$WORK" "$ROOT/dist/WoodMiles-windows.zip" <<'PY'
import os, sys, zipfile
work, out = sys.argv[1], sys.argv[2]
base = os.path.join(work, "WoodMiles")
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for root, _, files in os.walk(base):
        for f in files:
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, work))
PY
ls -la "$ROOT/dist/WoodMiles-windows.zip"
echo "Done: dist/WoodMiles-windows.zip  (unzip on Windows, double-click WoodMiles.exe)"
