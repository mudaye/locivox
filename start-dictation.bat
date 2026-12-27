@echo off
rem Installs Locivox dictation the first time, then starts it.
cd /d "%~dp0"
if exist venv-dictation\ready.txt goto start
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
%PY% -m venv venv-dictation || goto failed
venv-dictation\Scripts\python -m pip install -r requirements-dictation.txt || goto failed
venv-dictation\Scripts\python -m src.dictation setup || goto failed
echo ok> venv-dictation\ready.txt
:start
venv-dictation\Scripts\python -m src.dictation
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo Something went wrong. The message above says what.
pause
exit /b 1
