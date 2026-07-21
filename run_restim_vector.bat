@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe -m restim_vector --live --open-browser --output restim_vector_0_1_0_rc1d_log.csv
) else (
  py -3 -m restim_vector --live --open-browser --output restim_vector_0_1_0_rc1d_log.csv
)
if errorlevel 1 pause
