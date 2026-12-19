@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH="
set "VENV_PYTHON=%~dp0.venv\Scripts\python.exe"
set "VENV_PYTHONW=%~dp0.venv\Scripts\pythonw.exe"

if exist "%VENV_PYTHON%" (
    "%VENV_PYTHON%" -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
    if not errorlevel 1 goto dependencies
)

echo Preparing local Python environment / Preparando entorno Python local...
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 (
    python -m venv "%~dp0.venv"
) else (
    py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
    if errorlevel 1 goto python_missing
    py -3 -m venv "%~dp0.venv"
)
if errorlevel 1 goto failed

:dependencies
"%VENV_PYTHON%" -c "from PyQt6.QtWidgets import QApplication; from PyQt6.QtMultimedia import QMediaPlayer; import PIL" >nul 2>&1
if not errorlevel 1 goto launch

echo Downloading local dependencies / Descargando dependencias locales...
set "PIP_REQUIRE_VIRTUALENV=true"
set "PIP_CONFIG_FILE=NUL"
"%VENV_PYTHON%" -m pip --version >nul 2>&1
if errorlevel 1 (
    "%VENV_PYTHON%" -m ensurepip --upgrade
    if errorlevel 1 goto failed
)
"%VENV_PYTHON%" -m pip --isolated install --no-cache-dir -r "%~dp0requirements.txt"
if errorlevel 1 goto failed
"%VENV_PYTHON%" -c "from PyQt6.QtWidgets import QApplication; from PyQt6.QtMultimedia import QMediaPlayer; import PIL" >nul 2>&1
if errorlevel 1 goto failed

:launch
start "" "%VENV_PYTHONW%" "%~dp0spray_converter_ui.py" "%~1"
if errorlevel 1 goto failed
exit /b 0

:python_missing
echo Python 3.10 or newer is required / Se requiere Python 3.10 o posterior.
echo https://www.python.org/downloads/
pause
exit /b 1

:failed
echo Setup failed. Check the error above and retry / Error de preparacion. Revisa el error anterior y vuelve a intentar.
pause
exit /b 1
