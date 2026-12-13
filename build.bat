@echo off
rem Needs Python 3.11+ with "pip install pyinstaller pillow truststore pytest" and Inno Setup 6.
cd /d "%~dp0"
if "%VERSION%"=="" set VERSION=0.0
python -m pytest || exit /b 1
python -m PyInstaller --noconfirm --clean --windowed --specpath build --add-data "%CD%\CHANGELOG.md;." --name "MTGA Sidekick" overlay.py || exit /b 1
set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
"%ISCC%" /Q /DVersion=%VERSION% installer.iss || exit /b 1
echo Done: dist\MTGA-Sidekick-Setup.exe
