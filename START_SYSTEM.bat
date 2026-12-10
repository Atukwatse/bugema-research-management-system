@echo off
title Bugema University Research Management System
cd /d "%~dp0"
set PY=python
where python >nul 2>nul || set PY=py
%PY% -c "import flask" 2>nul || (
  echo Installing Flask - this happens only once...
  %PY% -m pip install -r requirements.txt
)
start "" http://localhost:5000
%PY% run.py
pause
