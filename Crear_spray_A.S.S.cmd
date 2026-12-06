@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
python -c "from PyQt6.QtWidgets import QApplication; from PyQt6.QtMultimedia import QMediaPlayer; import PIL" >nul 2>&1
if errorlevel 1 (
    echo Se necesita Python con PyQt6 y Pillow para abrir el conversor.
    echo Puedes instalar esas dependencias con: python -m pip install PyQt6 Pillow
    pause
    exit /b 1
)
start "" pythonw.exe "%~dp0spray_converter_ui.py" "%~1"
