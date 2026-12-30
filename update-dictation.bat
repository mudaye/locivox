@echo off
rem Gets the newest Locivox, then starts it.
cd /d "%~dp0"
if not exist venv-dictation\ready.txt start-dictation.bat
rem One line, because the update replaces this very file while it runs.
(venv-dictation\Scripts\python -m src.dictation update && start-dictation.bat) || (pause & exit /b 1)
