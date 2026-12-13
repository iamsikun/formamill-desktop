@echo off
setlocal
rem Local trial. Keep shortcuts and the regular FormaMill preference directory unchanged.
set "FORMAMILL_NO_SHORTCUTS=1"
set "FORMAMILL_PREFERENCES_DIR=%LOCALAPPDATA%\FormaMill-Render-Preview"
set "FORMAMILL_FREECAD_PATH=%~dp0engine"
call "%~dp0Launch-FormaMill.cmd"
