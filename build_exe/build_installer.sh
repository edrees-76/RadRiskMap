#!/usr/bin/env bash
# Build the Windows installer installer/Output/RadRiskMap_Setup_<version>.exe
#
#   bash build_exe/build_installer.sh            # full build (PyInstaller one-folder + Inno Setup)
#   bash build_exe/build_installer.sh --iss-only # only recompile the installer from the existing build
#
# Steps: wizard images -> PyInstaller ONE-FOLDER build (faster start-up than one-file; the LGPL Qt
# DLLs stay replaceable files in _internal\) -> third-party license texts -> Inno Setup 6 (ISCC).
# The portable one-file build is separate: bash build_exe/build.sh
set -euo pipefail
cd "$(dirname "$0")/.."

ISCC="${ISCC:-/c/Program Files (x86)/Inno Setup 6/ISCC.exe}"
ROOT="$(pwd -W)"
DIST=build_exe/dist_onedir

if [[ "${1:-}" != "--iss-only" ]]; then
    python scripts/check_build_lock.py
    if python -c "import PIL" 2>/dev/null; then
        python installer/make_wizard_images.py
    else  # Pillow is not a build dependency; the images are in the repository
        echo "Pillow not installed: using the wizard images already in installer/images"
    fi
    python -m PyInstaller --paths . --windowed --onedir --noupx --clean -y --name RadRiskMap \
        --icon "$ROOT/radriskmap/gui/assets/radriskmap.ico" \
        --version-file "$ROOT/build_exe/version_gui.txt" \
        --add-data "$ROOT/radriskmap/gui/assets;radriskmap/gui/assets" \
        --add-data "$ROOT/radriskmap/geo/data;radriskmap/geo/data" \
        --add-data "$ROOT/radriskmap/core/data;radriskmap/core/data" \
        --exclude-module matplotlib --exclude-module tkinter --exclude-module scipy --exclude-module tifffile --exclude-module imagecodecs \
        --exclude-module PIL --exclude-module lxml --exclude-module yaml --exclude-module charset_normalizer \
        --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets \
        --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml \
        --distpath "$DIST" --workpath build_exe/work_onedir --specpath build_exe/onedir_spec \
        build_exe/gui_entry.py
    python installer/collect_licenses.py "$DIST/RadRiskMap"
    bash build_exe/sign.sh "$DIST/RadRiskMap/RadRiskMap.exe"
fi

# IAEA references: copied from a local folder (never from the repository), checked, then bundled
# as the optional "IAEA references" component. Override the folder with RADRISKMAP_REFERENCES.
REFS_SRC="${RADRISKMAP_REFERENCES:-${APPDATA:-}/RadRiskMap/RadRiskMap/References}"
REFS_STAGE=build_exe/references
ISCC_DEFS=()
rm -rf "$REFS_STAGE" && mkdir -p "$REFS_STAGE"
missing=0
for f in $(python -c "from radriskmap.gui.help_dialogs import REFERENCES; print(' '.join(r.file for r in REFERENCES))"); do
    if [[ -f "$REFS_SRC/$f" ]] && head -c 4 "$REFS_SRC/$f" | grep -q '%PDF'; then
        cp "$REFS_SRC/$f" "$REFS_STAGE/"
    else
        echo "WARNING: IAEA reference missing or not a PDF: $REFS_SRC/$f" >&2
        missing=1
    fi
done
if [[ $missing == 0 ]]; then
    ISCC_DEFS+=(/DWithReferences)
    echo "IAEA references bundled from $REFS_SRC"
else
    echo "WARNING: building the installer WITHOUT the IAEA references component" >&2
fi

# MSYS2_ARG_CONV_EXCL: stop Git Bash from turning /Qp into a path
MSYS2_ARG_CONV_EXCL="*" "$ISCC" /Qp "${ISCC_DEFS[@]}" installer/RadRiskMap.iss
bash build_exe/sign.sh "installer/Output/RadRiskMap_Setup_$(python -c "import radriskmap; print(radriskmap.__version__)").exe"
ls -la installer/Output
