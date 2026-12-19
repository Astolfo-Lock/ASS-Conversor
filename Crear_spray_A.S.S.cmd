@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
python -c "from PyQt6.QtWidgets import QApplication; from PyQt6.QtMultimedia import QMediaPlayer; import PIL" >nul 2>&1
if errorlevel 1 (
    echo Python + PyQt6 + Pillow required / Se necesita Python + PyQt6 + Pillow.
    echo Install / Instalar: python -m pip install PyQt6 Pillow
    pause
    exit /b 1
)
start "" pythonw.exe "%~dp0spray_converter_ui.py" "%~1"
