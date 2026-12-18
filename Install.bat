@echo off
rem  One-time setup for running Kuzay Engineering FEA from this folder.
rem  Needs Python 3.11 or newer from https://www.python.org/downloads/
rem  (tick "Add python.exe to PATH" when installing it).
cd /d "%~dp0"
echo.
echo  Setting up Kuzay Engineering FEA. This downloads about 500 MB and takes a few minutes.
echo.
set PY=python
where py >nul 2>nul
if %errorlevel%==0 set PY=py -3
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo  Python was not found. Install Python 3.11 or newer from
  echo  https://www.python.org/downloads/  and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
if not exist .venv (
  %PY% -m venv .venv || (echo Could not create the Python environment. & pause & exit /b 1)
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt || (echo Installing packages failed. & pause & exit /b 1)
echo.
echo  Checking it works ...
.venv\Scripts\python -m feaapp --selftest
echo.
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Kuzay FEA.lnk'); $s.TargetPath='%CD%\.venv\Scripts\pythonw.exe'; $s.Arguments='-m feaapp'; $s.WorkingDirectory='%CD%'; $s.IconLocation='%CD%\feaapp\assets\icon.ico'; $s.Save()"
echo  Done. Start the app from the "Kuzay FEA" shortcut on your desktop,
echo  or double-click "Start FEA.bat" in this folder.
pause
