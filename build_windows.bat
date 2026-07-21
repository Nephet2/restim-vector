@echo off
setlocal
cd /d "%~dp0"

if not exist .venv\Scripts\python.exe (
  echo ReStim Vector build environment is not installed.
  echo Run install_source.bat first, then run this file again.
  pause
  exit /b 1
)

call .venv\Scripts\activate.bat
python -m pip install -r requirements-dev.txt
if errorlevel 1 goto :error

python -m PyInstaller --noconfirm --clean packaging\ReStimVector.spec
if errorlevel 1 goto :error

copy /Y README.md dist\ReStimVector\README.md >nul
copy /Y LICENSE dist\ReStimVector\LICENSE.txt >nul
copy /Y ACKNOWLEDGEMENTS.md dist\ReStimVector\ACKNOWLEDGEMENTS.md >nul
copy /Y THIRD_PARTY_NOTICES.txt dist\ReStimVector\THIRD_PARTY_NOTICES.txt >nul
copy /Y CHANGELOG.md dist\ReStimVector\CHANGELOG.md >nul
copy /Y docs\QUICK_START.md dist\ReStimVector\QUICK_START.md >nul
copy /Y docs\SAFETY.md dist\ReStimVector\SAFETY.md >nul
copy /Y docs\TROUBLESHOOTING.md dist\ReStimVector\TROUBLESHOOTING.md >nul

if not exist dist\ReStimVector\ReStimVector.exe goto :error

echo.
echo Windows one-folder build created successfully:
echo   dist\ReStimVector\
echo.
echo Copy the ENTIRE ReStimVector folder to Windows Sandbox.
echo Do not copy ReStimVector.exe by itself; the _internal folder is required.
pause
exit /b 0

:error
echo.
echo Build failed. Review the first ERROR line above.
pause
exit /b 1
