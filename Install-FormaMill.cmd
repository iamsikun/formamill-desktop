@echo off
setlocal EnableExtensions DisableDelayedExpansion
title FormaMill Setup
set "PSModulePath=%SystemRoot%\System32\WindowsPowerShell\v1.0\Modules"
set "PATH=%SystemRoot%\System32;%SystemRoot%;%SystemRoot%\System32\WindowsPowerShell\v1.0"
if /i not "%PROCESSOR_ARCHITECTURE%"=="AMD64" if /i not "%PROCESSOR_ARCHITEW6432%"=="AMD64" goto fail
if not defined LOCALAPPDATA goto fail
set "base=%LOCALAPPDATA%\FormaMillApps"
set "dest=%base%\v0.1.0-preview1"
set "src=%~dp0"
if exist "%dest%" (
 echo Already installed. Open Launch-FormaMill.cmd in:
 echo "%dest%"
 pause
 exit /b 2
)
set "stage=%base%\setup-%RANDOM%-%RANDOM%"
mkdir "%stage%" || goto fail
cd /d "%stage%" || goto fail
echo [1/3] FormaMill
call :fetch FormaMill-Windows-x64.zip 303c32135118c3b81d261c2e4f0ef39a784e40037768dde368bf30a5a2cb8a84 https://github.com/iamsikun/formamill-desktop/releases/download/v0.1.0-preview1 || goto fail
echo [2/3] FreeCAD
call :fetch FreeCAD_1.1.4-Windows-x86_64-py311.7z 4828741fc91ee37fafcdb97a1abacb18b04ba451ac4372d9ff7a7349b36f4d6d https://github.com/FreeCAD/FreeCAD/releases/download/1.1.4 || goto fail
echo [3/3] Extracting files. This may take several minutes.
mkdir app || goto fail
tar.exe -xf FormaMill-Windows-x64.zip -C app || goto fail
tar.exe -xf FreeCAD_1.1.4-Windows-x86_64-py311.7z -C app || goto fail
ren "app\FreeCAD_1.1.4-Windows-x86_64-py311" engine || goto fail
if not exist app\engine\bin\python.exe goto fail
if not exist app\engine\bin\FreeCAD.exe if not exist app\engine\FreeCAD.exe goto fail
if not exist app\Launch-FormaMill.cmd goto fail
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; [IO.Directory]::Move((Join-Path $env:stage 'app'),$env:dest)" || goto fail
del /q FormaMill-Windows-x64.zip FreeCAD_1.1.4-Windows-x86_64-py311.7z
cd /d "%dest%" || goto fail
rd "%stage%"
echo Installed in "%dest%"
if /i "%~1"=="--no-launch" exit /b 0
set "FORMAMILL_FREECAD_PATH="
call Launch-FormaMill.cmd
exit /b %errorlevel%
:fetch
if exist "%src%%~1" (
 copy /b "%src%%~1" "%~1" >nul || exit /b 1
) else (
 curl.exe -q --proto "=https" --fail --location --retry 3 --connect-timeout 30 --output "%~1" "%~3/%~1" || exit /b 1
)
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; if ((Get-FileHash -LiteralPath '%~1' -Algorithm SHA256).Hash -ne '%~2') {throw 'SHA256 mismatch. Do not run this file.'}"
exit /b %errorlevel%
:fail
echo Setup failed. Check Windows x64, disk space, downloads and SHA256.
echo "%stage%"
pause
exit /b 1

