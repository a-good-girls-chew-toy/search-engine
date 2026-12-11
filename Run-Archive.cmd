@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Archive - Desktop Search
set "PIN=63b1ed7516ab3baacd7ac6503d6729e3977f93bd"
set "ARCHIVE_HOME=%LOCALAPPDATA%\Archive\launcher\%PIN%"
set "ARCHIVE_SOURCE=%ARCHIVE_HOME%\search-engine-%PIN%"
set "ARCHIVE_VENV=%ARCHIVE_HOME%\venv"

rem Use an existing checkout when this launcher is in its root.
if not exist "%~dp0pyproject.toml" goto standalone
if not exist "%~dp0src\archive_search\gui.py" goto standalone
set "ARCHIVE_SOURCE=%~dp0."
set "ARCHIVE_VENV=%~dp0.venv"
goto setup

:standalone
if exist "%ARCHIVE_SOURCE%\pyproject.toml" goto setup
if not exist "%ARCHIVE_HOME%" mkdir "%ARCHIVE_HOME%"
echo Downloading Archive v0.2.0 from GitHub...
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $zip=Join-Path $env:ARCHIVE_HOME 'source.zip'; try { Invoke-WebRequest -UseBasicParsing -Uri ('https://github.com/a-good-girls-chew-toy/search-engine/archive/'+$env:PIN+'.zip') -OutFile $zip; Expand-Archive -LiteralPath $zip -DestinationPath $env:ARCHIVE_HOME -Force } finally { if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip } }"
if errorlevel 1 goto failed
if not exist "%ARCHIVE_SOURCE%\pyproject.toml" goto failed

:setup
set "VPY=%ARCHIVE_VENV%\Scripts\python.exe"
if exist "%VPY%" goto checkdeps
echo Creating Archive's private Python environment...
for %%V in (3.12 3.13 3.11 3.10 3) do (
    py -%%V -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
    if not errorlevel 1 (
        py -%%V -m venv "%ARCHIVE_VENV%"
        if errorlevel 1 goto failed
        goto checkdeps
    )
)
python -c "import sys; assert sys.version_info >= (3,10)" >nul 2>&1
if errorlevel 1 goto nopython
python -m venv "%ARCHIVE_VENV%"
if errorlevel 1 goto failed

:checkdeps
if not exist "%VPY%" goto failed
"%VPY%" -c "import archive_search, PySide6, pypdf, docx, sklearn" >nul 2>&1
if not errorlevel 1 goto launch
echo Installing Archive and its dependencies. Internet access is required for setup.
pushd "%ARCHIVE_SOURCE%"
if errorlevel 1 goto failed
"%VPY%" -m pip install -e ".[gui,documents,semantic]"
set "INSTALL_RESULT=%ERRORLEVEL%"
popd
if not "%INSTALL_RESULT%"=="0" goto failed

:launch
echo Starting Archive...
"%VPY%" -m archive_search gui
if errorlevel 1 goto failed
exit /b 0

:nopython
echo Python 3.10 or newer is required. Install 64-bit Python 3.12 from https://www.python.org/downloads/windows/ and enable the Python launcher, then run this file again.
pause
exit /b 1

:failed
echo.
echo Archive could not start. See the error above. Check your internet connection and Python installation, then try again.
pause
exit /b 1
