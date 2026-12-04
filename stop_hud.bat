@echo off
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*agy_hud.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
