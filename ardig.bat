@echo off
rem Starter kartvinduet i ARDig med Python fra QGIS.
rem En SOSI-fil kan ogsaa dras og slippes paa denne filen.
setlocal
set "LAUNCH="
for %%F in (python-qgis-ltr.bat python-qgis.bat) do (
  if exist "C:\OSGeo4W\bin\%%F" set "LAUNCH=C:\OSGeo4W\bin\%%F"
  for /d %%D in ("%ProgramFiles%\QGIS *") do if exist "%%D\bin\%%F" set "LAUNCH=%%D\bin\%%F"
)
if not defined LAUNCH (
  echo Fant ikke QGIS. Installer QGIS 3.34 eller nyere fra qgis.org.
  pause
  exit /b 2
)
set "PYTHONPATH=%~dp0src;%PYTHONPATH%"
call "%LAUNCH%" -m ardig.gui %*
if errorlevel 1 pause
