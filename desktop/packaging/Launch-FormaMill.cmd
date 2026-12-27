@echo off
setlocal EnableExtensions DisableDelayedExpansion
title FormaMill
set "ROOT=%~dp0root"
set "FORMAMILL_SITE=%~dp0site"
if exist "%~dp0site\pure.zip" set "FORMAMILL_SITE=%~dp0site;%~dp0site\pure.zip"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONHOME="
set "PYTHONPATH="
rem The interface needs Windows 10 version 1809. Older systems would only report a missing DLL.
set "FM_BUILD="
for /f "tokens=3 delims=.]" %%B in ('ver') do set "FM_BUILD=%%B"
if defined FM_BUILD if %FM_BUILD% LSS 17763 (
  echo FormaMill needs Windows 10 version 1809 or later, or Windows 11. This PC runs build %FM_BUILD%.
  echo Run Windows Update, or use FormaMill on another PC.
  pause
  exit /b 1
)
rem Keep an explicit override for developers. A portable copy never needs Program Files.
if not defined FORMAMILL_FREECAD_PATH if exist "%~dp0engine\" set "FORMAMILL_FREECAD_PATH=%~dp0engine"
if not defined FORMAMILL_FREECAD_PATH (
  for %%D in ("%ProgramFiles%\FreeCAD 1.1" "%ProgramFiles%\FreeCAD 1.1.4") do (
    if exist "%%~D\bin\python.exe" if exist "%%~D\bin\FreeCAD.exe" set "FORMAMILL_FREECAD_PATH=%%~D"
    if exist "%%~D\bin\python.exe" if exist "%%~D\FreeCAD.exe" set "FORMAMILL_FREECAD_PATH=%%~D"
  )
)
if not defined FORMAMILL_FREECAD_PATH set "FORMAMILL_FREECAD_PATH=%~dp0engine"
set "FORMAMILL_WORKER=%FORMAMILL_FREECAD_PATH%\bin\python.exe"
set "FM_EXE=%FORMAMILL_FREECAD_PATH%\bin\FreeCAD.exe"
if not exist "%FM_EXE%" set "FM_EXE=%FORMAMILL_FREECAD_PATH%\FreeCAD.exe"
set "FM_MISSING="
if not exist "%FORMAMILL_WORKER%" set "FM_MISSING=1"
if not exist "%FM_EXE%" set "FM_MISSING=1"
if defined FM_MISSING (
  echo FormaMill cannot find the complete FreeCAD engine.
  echo Right-click the ZIP, choose Extract All and use a short folder such as D:\FM.
  pause
  exit /b 1
)
if not defined FORMAMILL_PREFERENCES_DIR set "FORMAMILL_PREFERENCES_DIR=%LOCALAPPDATA%\FormaMill"
set "FM_PREF=%FORMAMILL_PREFERENCES_DIR%"
if not exist "%FM_PREF%\" mkdir "%FM_PREF%"
if not exist "%FM_PREF%\" (
  echo Cannot create the FormaMill preferences folder. Check permissions and free space.
  pause
  exit /b 1
)
set "FM_BRAND=%ROOT%\desktop\FormaMill\assets"
rem First start from a newly extracted folder: add FormaMill to the desktop and Start menu, once. The marker lives in
rem this release, so a new version re-points the shortcuts and a deleted shortcut stays deleted. Test runs skip it.
set "FM_SHORTCUTS_DONE=%ROOT%\shortcuts-created"
set "FM_PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not defined FORMAMILL_VERIFY_OFFLINE if not defined FORMAMILL_NO_SHORTCUTS if not exist "%FM_SHORTCUTS_DONE%" if exist "%ROOT%\desktop\packaging\make-shortcuts.ps1" "%FM_PS%" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%ROOT%\desktop\packaging\make-shortcuts.ps1" -Launcher "%~f0" -Icon "%FM_BRAND%\formamill.ico" -Done "%FM_SHORTCUTS_DONE%" >nul 2>&1
start "FormaMill" "%FM_EXE%" --user-cfg "%FM_PREF%\user.cfg" --system-cfg "%FM_PREF%\system.cfg" ^
  --set-config Application=FormaMill ExeName=FormaMill StartWorkbench=FormaMillWorkbench ^
  "AppIcon=%FM_BRAND%\formamill.ico" "SplashScreen=%FM_BRAND%\splash.png" "AboutImage=%FM_BRAND%\splash.png" ^
  SplashTextColor=#b9c7bf "SplashAlignment=Bottom|Right" ^
  -P "%ROOT%" -M "%ROOT%\desktop\FormaMill" "%ROOT%\desktop\packaging\start.FCMacro" %*
