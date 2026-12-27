@echo off
rem Starts the project planner: double-click this file, or type planner in this folder (#396).
rem Anything typed after it goes to the planner command, e.g.  planner check C:\Plans\House
setlocal
set "HERE=%~dp0"
set "PY=%HERE%.venv\Scripts\python.exe"
if not "%~1"=="" if exist "%PY%" goto command

title Project planner
if exist "%PY%" goto start
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=py -3" && goto first
python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>nul && set "PY=python" && goto first
echo The planner needs Python 3.11 or newer, and it is not on this computer.
echo Install it from https://www.python.org/downloads/ and start this file again.
goto failed

:first
%PY% "%HERE%tools\start.py" %*
if errorlevel 1 goto failed
exit /b 0

:start
"%PY%" "%HERE%tools\start.py"
if errorlevel 1 goto failed
exit /b 0

:command
"%PY%" -m project_planner %*
exit /b %errorlevel%

:failed
echo.
echo The planner did not start. The reason is above.
pause
exit /b 1
