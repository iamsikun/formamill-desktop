@echo off
setlocal
set "FORMAMILL_VERIFY_OFFLINE=1"
set "FORMAMILL_VERIFY_LAUNCH_CLOCK=%DATE% %TIME%"
call "%~dp0Launch-FormaMill.cmd"
