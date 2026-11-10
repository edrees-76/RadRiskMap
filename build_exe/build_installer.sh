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
    python installer/make_wizard_images.py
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

# MSYS2_ARG_CONV_EXCL: stop Git Bash from turning /Qp into a path
MSYS2_ARG_CONV_EXCL="*" "$ISCC" /Qp installer/RadRiskMap.iss
bash build_exe/sign.sh "installer/Output/RadRiskMap_Setup_$(python -c "import radriskmap; print(radriskmap.__version__)").exe"
ls -la installer/Output
