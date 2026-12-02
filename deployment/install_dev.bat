@echo off
cd /d "%~dp0.."
uv venv .venv --python 3.11
.venv\Scripts\pip.exe install -r requirements.txt
npm --prefix cloud_backend install
echo Development environment ready.
