@echo off
rem Drag your company PowerPoint template (.pptx or .potx) onto this file. Several at once are fine.
rem It goes into upload\training-video-builder.zip, and a test deck is made next to the template.
cd /d "%~dp0.."
if "%~1"=="" goto usage
if not exist ".venv\Scripts\python.exe" goto notinstalled
".venv\Scripts\python.exe" -c "import pptx" 2>/dev/null || ".venv\Scripts\python.exe" -m pip install -q python-pptx
set "PYTHONPATH=%CD%"
set ARGS=
:next
if "%~1"=="" goto pack
set ARGS=%ARGS% --template "%~1"
".venv\Scripts\python.exe" copilot\skills\training-video-builder\scripts\build_training.py --test-deck --template "%~1" --out "%~dp1."
if exist "%~dp1%~n1 - SlideSync test.pptx" start "" "%~dp1%~n1 - SlideSync test.pptx"
shift
goto next
:pack
echo.
".venv\Scripts\python.exe" copilot\make_skills.py %ARGS%
if errorlevel 1 goto failed
echo.
echo Done. Check the test deck that just opened: title slide, points, picture, footer.
echo Then upload copilot\upload\training-video-builder.zip to your agent: Configure, Skills.
pause
exit /b 0
:usage
echo Drag your company PowerPoint template (.pptx or .potx) onto this file.
pause
exit /b 1
:notinstalled
echo SlideSync is not installed yet. Run "Install SlideSync.bat" first.
pause
exit /b 1
:failed
echo The template was not added. See the message above.
pause
exit /b 1
