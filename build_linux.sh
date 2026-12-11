#!/usr/bin/env bash
# Builds the Linux AppImage: dist/KitsunePixel-<version>-x86_64.AppImage (and the PyInstaller folder in
# build/linux-dist). Needs python3 3.12 or newer with venv, curl and an x86_64 machine; the AppImage works on systems
# with the same or a newer glibc than the one it was built on.
#   ./build_linux.sh            build
#   ./build_linux.sh --install  also copy it to ~/Applications and add a menu entry
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

PYTHON=${PYTHON:-python3}
VENV=.venv-linux
TOOLS=build/tools
APPIMAGETOOL_URL=https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage
APPIMAGETOOL_SHA256=ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0
RUNTIME_URL=https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64
RUNTIME_SHA256=2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d

fetch() {  # url sha256 destination: downloaded once, then checked against its hash every build
    if [ ! -f "$3" ]; then
        curl -fsSL -o "$3.part" "$1"
        mv "$3.part" "$3"
    fi
    if ! echo "$2  $3" | sha256sum -c --quiet -; then
        rm -f "$3"
        echo "$3 does not match its hash" >&2
        exit 1
    fi
}

[ -x "$VENV/bin/python" ] || "$PYTHON" -m venv "$VENV"
"$VENV/bin/python" -m pip install -q --upgrade pip
"$VENV/bin/python" -m pip install -q -r requirements.txt pyinstaller

version=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' app/paths.py | tr -d '\r')
mkdir -p build "$TOOLS" dist
"$VENV/bin/python" -c "from app.samples import fox_frame; fox_frame(transparent=True).resize((256, 256), 0).save('build/kitsune-pixel.png')"

"$VENV/bin/python" -m PyInstaller --noconfirm --clean --windowed \
    --name kitsune-pixel \
    --add-data "$PWD/app/ui:app/ui" \
    --collect-all bleak \
    --collect-all dbus_fast \
    --collect-all idotmatrix \
    --hidden-import qtpy \
    --distpath build/linux-dist --workpath build/pyinstaller-linux \
    run.py

appdir=build/AppDir
rm -rf "$appdir"
mkdir -p "$appdir/usr/lib"
cp -a build/linux-dist/kitsune-pixel "$appdir/usr/lib/kitsune-pixel"
cp packaging/linux/AppRun "$appdir/AppRun"
chmod +x "$appdir/AppRun"
cp packaging/linux/kitsune-pixel.desktop "$appdir/kitsune-pixel.desktop"
cp build/kitsune-pixel.png "$appdir/kitsune-pixel.png"
ln -s kitsune-pixel.png "$appdir/.DirIcon"
cp LICENSE "$appdir/usr/lib/kitsune-pixel/LICENSE"

fetch "$APPIMAGETOOL_URL" "$APPIMAGETOOL_SHA256" "$TOOLS/appimagetool"
fetch "$RUNTIME_URL" "$RUNTIME_SHA256" "$TOOLS/runtime-x86_64"
chmod +x "$TOOLS/appimagetool"
out="dist/KitsunePixel-$version-x86_64.AppImage"
rm -f "$out"
# extract-and-run: no FUSE needed to build (CI containers lack it)
ARCH=x86_64 "$TOOLS/appimagetool" --appimage-extract-and-run --no-appstream \
    --runtime-file "$TOOLS/runtime-x86_64" "$appdir" "$out"
echo "Built $out ($(du -h "$out" | cut -f1))"

if [ "${1:-}" = "--install" ]; then
    target="$HOME/Applications/KitsunePixel.AppImage"
    mkdir -p "$HOME/Applications" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/256x256/apps"
    cp "$out" "$target"
    chmod +x "$target"
    cp build/kitsune-pixel.png "$HOME/.local/share/icons/hicolor/256x256/apps/kitsune-pixel.png"
    sed "s|^Exec=.*|Exec=\"$target\"|" packaging/linux/kitsune-pixel.desktop \
        > "$HOME/.local/share/applications/kitsune-pixel.desktop"
    update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
    echo "Installed to $target"
fi
