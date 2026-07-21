@echo off
setlocal
cd /d "%~dp0"

py -3 -m venv .venv
if errorlevel 1 goto :error

call .venv\Scripts\activate.bat
if errorlevel 1 goto :error

python -m pip install --upgrade pip
if errorlevel 1 goto :error

python -m pip install -r requirements-lock.txt
if errorlevel 1 goto :error

python -m pip install -e .
if errorlevel 1 goto :error

echo.
echo ReStim Vector source environment installed successfully.
echo Run run_restim_vector.bat
pause
exit /b 0

:error
echo.
echo Installation failed. Review the error above.
echo Python 3.10-3.14 is required.
pause
exit /b 1
