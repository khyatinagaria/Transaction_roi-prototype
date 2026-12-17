@echo off
cd /d "%~dp0"
where python >nul 2>nul || (echo Python is not installed. Get it from python.org and tick "Add Python to PATH". & pause & exit /b 1)
python -m pip install -q PyYAML
python server.py
pause
