#!/bin/sh
# Build dist/M19.app (and dist/M19-macOS.zip) with PyInstaller.
#
# Run on a Mac, from anywhere:  sh macos/build_app.sh
# Needs a Python 3 with Tk (the python.org installer, or Homebrew's
# python-tk). The script installs PyInstaller into a throwaway venv.
#
# The app bundles roms/, disks/ and third_party/ next to the m19 package, so
# m19's default ROM and disk paths resolve inside the bundle unchanged.
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

PYTHON=${PYTHON:-python3}
VERSION=${M19_VERSION:-$(git describe --tags --abbrev=0 2>/dev/null | sed "s/^v//" || true)}
VERSION=${VERSION:-1.0}

"$PYTHON" -c "import tkinter; tkinter.Tcl()" 2>/dev/null || {
    echo "error: $PYTHON has no working tkinter; the app window needs it." >&2
    echo "Install Python from python.org, or: brew install python-tk" >&2
    exit 1
}

VENV="$ROOT/build/venv"
if [ ! -x "$VENV/bin/python" ]; then
    "$PYTHON" -m venv "$VENV"
fi
"$VENV/bin/python" -m pip install --quiet --upgrade pip "pyinstaller>=6,<7"

rm -rf build/M19 dist/M19.app dist/M19 dist/M19-macOS.zip
"$VENV/bin/pyinstaller" \
    --noconfirm --clean --windowed \
    --name M19 \
    --osx-bundle-identifier io.github.telperion2025.olivetti-m19 \
    --paths "$ROOT" \
    --collect-submodules m19 \
    --hidden-import tkinter \
    --add-data "$ROOT/roms:roms" \
    --add-data "$ROOT/disks:disks" \
    --add-data "$ROOT/third_party:third_party" \
    --add-data "$ROOT/ASSETS.md:." \
    --add-data "$ROOT/LICENSE:." \
    --workpath build \
    --distpath dist \
    --specpath build \
    "$ROOT/macos/m19_app.py"

PLIST=dist/M19.app/Contents/Info.plist
/usr/libexec/PlistBuddy -c "Set :CFBundleDisplayName Olivetti M19" "$PLIST" 2>/dev/null \
    || /usr/libexec/PlistBuddy -c "Add :CFBundleDisplayName string Olivetti M19" "$PLIST"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" "$PLIST"
/usr/libexec/PlistBuddy -c "Add :NSHumanReadableCopyright string MIT-licensed emulator; bundled Olivetti/Microsoft software belongs to its owners, see ASSETS.md" "$PLIST" 2>/dev/null || true

# Ad-hoc signature so Apple Silicon will run it; not notarised.
codesign --force --deep --sign - dist/M19.app

ditto -c -k --keepParent dist/M19.app dist/M19-macOS.zip
echo "Built dist/M19.app and dist/M19-macOS.zip ($VERSION)"
