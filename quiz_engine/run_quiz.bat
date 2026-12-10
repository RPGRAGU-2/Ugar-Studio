@echo off
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto deps
echo First run: setting up, please wait...
py -3 -m venv .venv 2>nul || python -m venv .venv
if not exist "%PY%" goto nopython
:deps
"%PY%" -c "import PySide6.QtWidgets" 2>nul || "%PY%" -m pip install PySide6
if errorlevel 1 goto failed
"%PY%" quiz.py
if errorlevel 1 goto failed
exit /b 0
:nopython
echo Python was not found. Install it from python.org and tick "Add python.exe to PATH".
:failed
pause
exit /b 1
