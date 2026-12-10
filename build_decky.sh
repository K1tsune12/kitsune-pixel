#!/usr/bin/env bash
# Builds the Decky plugin: dist/KitsunePixel-decky-<version>.zip, ready for Decky's "Install from zip" (developer
# mode) or its install API. Run it on the Deck (or any x86_64 Linux with the same or an older glibc than the
# machines that will run it): the core is a PyInstaller bundle of app/headless.py without Qt or a window.
# The panel (decky/dist/index.js) is built with pnpm when pnpm is there; otherwise build it elsewhere first
# (cd decky && pnpm install && pnpm run build) and copy decky/dist over.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

PYTHON=${PYTHON:-python3}
VENV=.venv-core

if command -v pnpm >/dev/null 2>&1; then
    (cd decky && pnpm install --frozen-lockfile && pnpm run build)
fi
[ -f decky/dist/index.js ] || { echo "decky/dist/index.js is missing: build the panel first" >&2; exit 1; }

[ -x "$VENV/bin/python" ] || "$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install -q --upgrade pip
# the app's requirements without the window (pywebview, Qt, tray)
mkdir -p build
grep -viE '^(pywebview|pystray|qtpy|pyqt6)' requirements.txt > build/requirements-core.txt
"$VENV/bin/python" -m pip install -q -r build/requirements-core.txt pyinstaller

version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' app/paths.py | tr -d '\r')
"$VENV/bin/python" -m PyInstaller --noconfirm --clean --console \
    --name kitsune-pixel-core \
    --add-data "$PWD/app/ui:app/ui" \
    --collect-all bleak \
    --collect-all dbus_fast \
    --collect-all idotmatrix \
    --exclude-module webview --exclude-module PyQt6 --exclude-module qtpy --exclude-module pystray \
    --exclude-module tkinter \
    --distpath build/core-dist --workpath build/pyinstaller-core \
    core.py

stage="build/decky/Kitsune Pixel"
rm -rf build/decky
mkdir -p "$stage/dist" "$stage/bin"
cp decky/plugin.json decky/main.py "$stage/"
sed "s/\"version\": \"[^\"]*\"/\"version\": \"$version\"/" decky/package.json > "$stage/package.json"
cp decky/dist/index.js "$stage/dist/"
cp -a build/core-dist/kitsune-pixel-core "$stage/bin/kitsune-pixel-core"
cp LICENSE "$stage/LICENSE"
mkdir -p dist
out="dist/KitsunePixel-decky-$version.zip"
rm -f "$out"
# zip keeps the core's executable bit (Decky also marks the plugin folder executable on install)
(cd build/decky && "$OLDPWD/$VENV/bin/python" - "$OLDPWD/$out" <<'EOF'
import os, sys, zipfile
out = sys.argv[1]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk("Kitsune Pixel"):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(root, name)
            if os.path.islink(path):
                path = os.path.realpath(path)
            info = zipfile.ZipInfo.from_file(path, os.path.join(root, name))
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(path, "rb") as f:
                z.writestr(info, f.read())
EOF
)
echo "Built $out ($(du -h "$out" | cut -f1))"
