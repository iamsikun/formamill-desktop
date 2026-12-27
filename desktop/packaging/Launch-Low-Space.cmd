@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "FORMAMILL_NO_SHORTCUTS=1"
set "FORMAMILL_FREECAD_PATH=%~dp0engine"
rem Keep outputs outside the app folder so replacing the app preserves them.
for %%D in ("%~dp0..\FormaMill-Data") do set "FM_DATA=%%~fD"
set "TEMP=%FM_DATA%\Temp"
set "TMP=%TEMP%"
set "FORMAMILL_OUTPUT_DIR=%FM_DATA%\Outputs"
if not exist "%TEMP%\" mkdir "%TEMP%"
if not exist "%FORMAMILL_OUTPUT_DIR%\" mkdir "%FORMAMILL_OUTPUT_DIR%"
if not exist "%TEMP%\" goto unwritable
if not exist "%FORMAMILL_OUTPUT_DIR%\" goto unwritable
rem Once per extracted folder, let Windows store the app compressed. It then takes about half the space and works as
rem before. Drives that are not NTFS cannot do this, so a failure changes nothing.
set "FM_COMPRESSED=%~dp0root\folder-compressed"
if not exist "%FM_COMPRESSED%" (
  echo Compressing the app folder to save space. This happens once and can take several minutes.
  "%SystemRoot%\System32\compact.exe" /c /s:"%~dp0." /a /i /q /exe:lzx >nul 2>&1
  echo done>"%FM_COMPRESSED%"
)
set "OPENBLAS_NUM_THREADS=1"
set "OMP_NUM_THREADS=1"
set "FORMAMILL_LOW_SPACE=1"
"%~dp0Launch-FormaMill.cmd" %*

:unwritable
echo Could not create "%FM_DATA%". Extract the app to a writable drive with free space.
pause
exit /b 1
