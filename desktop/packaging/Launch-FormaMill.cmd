@echo off
setlocal
title FormaMill
set "ROOT=%~dp0root"
set "FORMAMILL_SITE=%~dp0site"
set "PYTHONNOUSERSITE=1"
rem The release carries FreeCAD 1.1.4 portable, unmodified, in engine\ next to this file. An explicit
rem FORMAMILL_FREECAD_PATH still wins; an installed FreeCAD 1.1 is the fallback for development folders.
if not defined FORMAMILL_FREECAD_PATH if exist "%~dp0engine\bin\python.exe" set "FORMAMILL_FREECAD_PATH=%~dp0engine"
if not defined FORMAMILL_FREECAD_PATH (
  for %%D in ("%ProgramFiles%\FreeCAD 1.1" "%ProgramFiles%\FreeCAD 1.1.4") do (
    if exist "%%~D\bin\python.exe" set "FORMAMILL_FREECAD_PATH=%%~D"
  )
)
set "FM_EXE=%FORMAMILL_FREECAD_PATH%\FreeCAD.exe"
if not exist "%FM_EXE%" set "FM_EXE=%FORMAMILL_FREECAD_PATH%\bin\FreeCAD.exe"
if not exist "%FM_EXE%" (
  echo FormaMill cannot find its CAD engine, the "engine" folder next to this file.
  echo Right-click the FormaMill zip, choose Extract All, and start FormaMill from the extracted folder.
  pause
  exit /b 1
)
set "FORMAMILL_WORKER=%FORMAMILL_FREECAD_PATH%\bin\python.exe"
if not defined FORMAMILL_PREFERENCES_DIR set "FORMAMILL_PREFERENCES_DIR=%LOCALAPPDATA%\FormaMill"
set "FM_PREF=%FORMAMILL_PREFERENCES_DIR%"
if not exist "%FM_PREF%" mkdir "%FM_PREF%"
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
