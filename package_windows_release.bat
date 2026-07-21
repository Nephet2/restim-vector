@echo off
setlocal
cd /d "%~dp0"
if not exist "dist\ReStimVector\ReStimVector.exe" (
  echo ERROR: dist\ReStimVector\ReStimVector.exe was not found.
  echo Run install_source.bat and build_windows.bat first.
  pause
  exit /b 1
)
set RELEASE=ReStim-Vector-0.1.0-RC1-Windows-x64
if exist "%RELEASE%" rmdir /s /q "%RELEASE%"
mkdir "%RELEASE%"
xcopy /e /i /q /y "dist\ReStimVector\*" "%RELEASE%\" >nul
copy /y "COMMUNITY_ANNOUNCEMENT.md" "%RELEASE%\" >nul
copy /y "RELEASE_CHECKLIST.md" "%RELEASE%\" >nul
powershell -NoProfile -Command "Compress-Archive -Path '%RELEASE%\*' -DestinationPath '%RELEASE%.zip' -Force"
powershell -NoProfile -Command "(Get-FileHash '%RELEASE%.zip' -Algorithm SHA256).Hash + '  %RELEASE%.zip' | Set-Content '%RELEASE%.zip.sha256.txt'"
echo.
echo Created:
echo   %CD%\%RELEASE%.zip
echo   %CD%\%RELEASE%.zip.sha256.txt
pause
