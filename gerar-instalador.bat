@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Gera o instalador do Windows em dist_instalador\. Baixa o Electron e o PyInstaller na primeira vez.
if not exist "venv\Scripts\python.exe" (
  echo Rode o instalar.bat primeiro.
  pause
  exit /b 1
)
where npm >nul 2>nul || (
  echo Instale o Node.js ^(nodejs.org^) e tente de novo.
  pause
  exit /b 1
)
venv\Scripts\python.exe -m pip install pyinstaller pystray pillow || goto :erro
call npm install || goto :erro
call npm run dist || goto :erro
echo.
echo Pronto. O instalador esta na pasta dist_instalador e uma copia foi para a pasta "mandar pro gabriel roludo" da Area de Trabalho.
explorer dist_instalador
pause
exit /b 0
:erro
echo.
echo Algo falhou. Veja a mensagem acima.
pause
exit /b 1
