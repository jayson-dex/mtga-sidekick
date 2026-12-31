@echo off
rem Needs Python 3.11+ with "pip install -r requirements-dev.txt" and Inno Setup 6.
cd /d "%~dp0"
if "%VERSION%"=="" set VERSION=0.0
python -m pytest || exit /b 1
if not exist build mkdir build
python -c "from sidekick.tray import draw_icon; draw_icon().save('build/icon.ico')" || exit /b 1
rem PyInstaller would import multiprocessing, and with it _socket and select, before load_dlls() can retry them.
python -m PyInstaller --noconfirm --clean --windowed --exclude-module multiprocessing --specpath build --icon "%CD%\build\icon.ico" --add-data "%CD%\CHANGELOG.md;." --name "MTGA Sidekick" overlay.py || exit /b 1
set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
"%ISCC%" /Q /DVersion=%VERSION% installer.iss || exit /b 1
echo Done: dist\MTGA-Sidekick-Setup.exe
