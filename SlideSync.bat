@echo off
rem Starts SlideSync. Double-click me (or use the desktop shortcut the installer creates).
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo SlideSync is not installed yet. Starting the installer first...
  call "%~dp0Install SlideSync.bat"
)
start "" ".venv\Scripts\pythonw.exe" -m slidesync.gui
