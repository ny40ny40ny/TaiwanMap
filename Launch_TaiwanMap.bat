@echo off
cd /d "%~dp0"
if exist "dist\TaiwanMapExplorer\TaiwanMapExplorer.exe" (
    start "" "dist\TaiwanMapExplorer\TaiwanMapExplorer.exe"
) else (
    start "" pythonw main.py
)
