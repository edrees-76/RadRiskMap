#!/usr/bin/env bash
# Build the portable one-file RadRiskMap.exe into build_exe/dist.
# Run from the project root:  bash build_exe/build.sh
set -euo pipefail
cd "$(dirname "$0")/.."

ROOT="$(pwd -W)"
python scripts/check_build_lock.py
python -m PyInstaller --paths . --windowed --onefile --name RadRiskMap -y \
    --icon "$ROOT/radriskmap/gui/assets/radriskmap.ico" \
    --version-file "$ROOT/build_exe/version_gui.txt" \
    --add-data "$ROOT/radriskmap/gui/assets;radriskmap/gui/assets" \
    --add-data "$ROOT/radriskmap/geo/data;radriskmap/geo/data" \
    --add-data "$ROOT/radriskmap/core/data;radriskmap/core/data" \
    --add-data "$ROOT/docs/RadRiskMap_User_Manual_AR.pdf;docs" \
    --add-data "$ROOT/docs/RadRiskMap_User_Manual_EN.pdf;docs" \
    --exclude-module matplotlib --exclude-module tkinter --exclude-module scipy --exclude-module charset_normalizer --exclude-module tifffile --exclude-module imagecodecs \
    --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets \
    --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml \
    --distpath build_exe/dist --workpath build_exe/work --specpath build_exe \
    build_exe/gui_entry.py

bash build_exe/sign.sh build_exe/dist/RadRiskMap.exe
ls -la build_exe/dist
