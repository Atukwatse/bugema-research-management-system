@echo off
cd /d "%~dp0"
echo WARNING: This will ERASE all existing data and load demonstration data.
set /p ok=Type YES to continue: 
if /I not "%ok%"=="YES" exit /b
set PY=python
where python >nul 2>nul || set PY=py
%PY% -c "import flask" 2>nul || %PY% -m pip install -r requirements.txt
%PY% run.py --demo --no-server
echo Done. Now double-click START_SYSTEM.bat
pause
