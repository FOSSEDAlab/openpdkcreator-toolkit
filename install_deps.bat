@echo off
rem Windows (tested target: Windows 11) port of install_deps.sh.
rem Installs the real Python libraries main.py needs, beyond the
rem standard library:
rem
rem   - klayout   -- klayout.db, used by `main.py gds` (and anything
rem                  else reading/writing real GDS data). Lazily
rem                  imported everywhere it's used, so every other
rem                  command here already runs fine without it --
rem                  this script exists for the commands that don't.
rem   - PyYAML    -- yaml, used for this project's own real per-PDK
rem                  save/load state (saves/*.yaml).
rem
rem `tkinter` (the GUI, `main.py gui`) ships bundled with the official
rem python.org Windows installer as long as "tcl/tk and IDLE" was left
rem checked under Optional Features -- this script only checks for it,
rem it never installs anything itself. Unlike on Linux, Windows' own Tk
rem talks to the native Win32 window manager, not X11/Xvnc -- but
rem whether `main.py gui` actually runs end-to-end on Windows (and
rem whether the real EDA toolchain -- Magic/KLayout/Netgen/ngspice/
rem xschem -- can be driven from Windows at all, vs. needing the Linux
rem container this project already uses) is UNVERIFIED; this script
rem only covers the same ground install_deps.sh does: the two real
rem pip packages, plus a tkinter presence check.
rem
rem Usage:  install_deps.bat
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "VENV_DIR=.venv"
set "PYCMD="

rem Prefer the official Python Launcher (py -3): recommended by
rem python.org for Windows and not confusable with the Microsoft
rem Store's "python"/"python3" stub shims, which can silently fail
rem (open the Store instead of running) when no real Python is
rem installed yet.
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "1" >nul 2>nul
    if not errorlevel 1 set "PYCMD=py -3"
)
if not defined PYCMD (
    where python >nul 2>nul
    if not errorlevel 1 (
        python -c "1" >nul 2>nul
        if not errorlevel 1 set "PYCMD=python"
    )
)
if not defined PYCMD (
    echo Python was not found on PATH ^(or only the Microsoft Store stub is^).
    echo Install it from https://www.python.org/downloads/windows/ and make
    echo sure "Add python.exe to PATH" is checked in the installer, then
    echo re-run this script.
    exit /b 1
)

set "PIPERR=%TEMP%\install_deps_pip_err_%RANDOM%.txt"

echo Installing: klayout PyYAML (from requirements.txt)
%PYCMD% -m pip install --user -r requirements.txt >"%PIPERR%" 2>&1
if not errorlevel 1 goto :verify

findstr /c:"externally-managed-environment" "%PIPERR%" >nul
if not errorlevel 1 (
    echo.
    echo This Python is externally managed ^(PEP 668^) -- a plain pip
    echo install is refused to protect the system's own packages. Falling
    echo back to a real, isolated virtual environment at %VENV_DIR%\ ...
    del "%PIPERR%" >nul 2>nul
    if not exist "%VENV_DIR%" %PYCMD% -m venv "%VENV_DIR%"
    "%VENV_DIR%\Scripts\pip.exe" install -r requirements.txt
    if errorlevel 1 exit /b 1
    set "PYCMD=%VENV_DIR%\Scripts\python.exe"
    goto :verify
) else (
    type "%PIPERR%" 1>&2
    del "%PIPERR%" >nul 2>nul
    exit /b 1
)

:verify
del "%PIPERR%" >nul 2>nul

echo.
echo Verifying the real imports resolve (using %PYCMD%)...
%PYCMD% -c "import klayout.db; print('klayout.db: OK')"
if errorlevel 1 exit /b 1
%PYCMD% -c "import yaml; print('yaml (PyYAML): OK', yaml.__version__)"
if errorlevel 1 exit /b 1

%PYCMD% -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    echo tkinter: OK ^(bundled with python.org's Windows installer^)
) else (
    echo tkinter: MISSING -- re-run the python.org installer, choose
    echo   "Modify", and make sure "tcl/tk and IDLE" is checked under
    echo   Optional Features.
    echo main.py gui will not run until this is installed.
)

echo.
if "%PYCMD%"=="%VENV_DIR%\Scripts\python.exe" (
    echo Done. Since %VENV_DIR%\ was used, run commands as:
    echo   %VENV_DIR%\Scripts\python.exe main.py inventory
    echo or activate it first: %VENV_DIR%\Scripts\activate.bat ^&^& python main.py inventory
) else (
    echo Done. Try: %PYCMD% main.py inventory
)

endlocal
