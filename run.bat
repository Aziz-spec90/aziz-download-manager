@echo off
REM Runs Aziz Download Manager from source (installs requirements the first time).
cd /d "%~dp0"
python -m pip install -q -r requirements.txt
start "" pythonw main.py
