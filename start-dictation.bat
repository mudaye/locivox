@echo off
rem Installs Locivox dictation the first time, then starts it.
rem "start-dictation.bat check" only reports which Python it would use.
setlocal
cd /d "%~dp0"
if /i "%~1"=="check" goto check
if exist venv-dictation\ready.txt goto start

call :find
if not defined PY call :offer
if not defined PY goto nopython
echo Using Python: %PY%
call %PY% -m venv venv-dictation || goto failed
venv-dictation\Scripts\python -m pip install -r requirements-dictation.txt || goto failed
venv-dictation\Scripts\python -m src.dictation setup || goto failed
echo ok> venv-dictation\ready.txt

:start
set LOCIVOX_CAN_RESTART=1
venv-dictation\Scripts\python -m src.dictation
if %errorlevel%==75 goto start
if errorlevel 1 goto failed
exit /b 0

:check
call :find
if not defined PY goto missing
echo Using Python: %PY%
exit /b 0

rem The py launcher and PATH can each miss a Python that is installed, or point
rem to one that is gone, so every candidate is run before it is trusted.
:find
set "PY="
call :try py -3
call :try python
call :try python3
for /d %%D in (
  "%LOCALAPPDATA%\Programs\Python\Python3*"
  "%LOCALAPPDATA%\Python\pythoncore-3*"
  "%ProgramFiles%\Python3*"
  "%SystemDrive%\Python3*"
) do call :try "%%~D\python.exe"
for %%D in (
  "%USERPROFILE%\anaconda3"
  "%USERPROFILE%\miniconda3"
  "%USERPROFILE%\miniforge3"
  "%LOCALAPPDATA%\anaconda3"
  "%LOCALAPPDATA%\miniconda3"
  "%ProgramData%\anaconda3"
  "%ProgramData%\miniconda3"
) do call :try "%%~D\python.exe"
exit /b 0

rem Accepts 64-bit Python 3.9 or newer.
:try
if defined PY exit /b 0
call %* -c "import sys, venv; sys.exit(sys.version_info[:2] < (3, 9) or sys.maxsize < 2147483648)" >nul 2>nul
if not %errorlevel%==0 exit /b 0
set PY=%*
exit /b 0

:offer
where winget >nul 2>nul || exit /b 0
echo Locivox needs Python, and no working copy was found on this computer.
choice /c YN /m "Install Python 3.13 from python.org now"
if errorlevel 2 exit /b 0
winget install --exact --id Python.Python.3.13 --scope user
call :find
exit /b 0

:nopython
echo.
call :missing
pause
exit /b 1

:missing
echo Could not find a working 64-bit Python, version 3.9 or newer.
echo.
echo 1. Download it from https://www.python.org/downloads/windows/
echo 2. In the installer, tick "Add python.exe to PATH".
echo 3. Run start-dictation.bat again.
echo.
echo If Python is already installed, open its installer again and choose Repair.
exit /b 1

:failed
echo.
echo Something went wrong. The message above says what.
pause
exit /b 1
