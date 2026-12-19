@echo off
setlocal
set "APP_EXE=%~dp0dist\AliceControl\AliceControl.exe"
if exist "%APP_EXE%" (
  start "" "%APP_EXE%"
  exit /b 0
)
where py >nul 2>nul
if errorlevel 1 goto no_python
py -3 -c "import PySide6, aiohttp, keyring, qrcode, zeroconf" >nul 2>nul
if errorlevel 1 goto missing_packages
py -3 "%~dp0main.py"
if errorlevel 1 (
  echo.
  echo Приложение завершилось с ошибкой. Проверь README.md.
  pause
)
exit /b 0

:no_python
echo В этой папке пока нет готового AliceControl.exe.
echo Для запуска исходного кода установи Python 3.11+ и следуй разделу "Запуск" в README.md.
goto finish

:missing_packages
echo Не установлены библиотеки приложения.
echo Открой PowerShell в этой папке и выполни: py -3 -m pip install -r requirements.txt
echo Затем снова запусти START.bat.

:finish
pause
pause
