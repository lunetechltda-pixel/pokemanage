@echo off
setlocal
cd /d "%~dp0"
title PokeIdle Manager - instalacao

rem Roda UMA vez. Depois disso, atualizar e so trocar arquivos nesta pasta.

set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY goto :sem_python
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
if errorlevel 1 goto :sem_python

if exist "venv\Scripts\python.exe" goto :deps
echo Criando o ambiente Python...
%PY% -m venv venv
if errorlevel 1 goto :erro

:deps
echo Instalando as bibliotecas (leva alguns minutos na primeira vez)...
"venv\Scripts\python.exe" -m pip install -q -r requirements-app.txt
if errorlevel 1 goto :erro

echo Criando o atalho "PokeIdle Bot" na area de trabalho...
set "APP_DIR=%~dp0"
powershell -NoProfile -Command "$d=$env:APP_DIR; $s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\PokeIdle Bot.lnk'); $s.TargetPath=$d+'venv\Scripts\pythonw.exe'; $s.Arguments='lancador.py'; $s.WorkingDirectory=$d; $s.IconLocation=$d+'web\public\favicon.ico'; $s.Save()"
if errorlevel 1 goto :erro

echo.
echo Pronto. Feche o PokeIdle Manager antigo (icone perto do relogio, "Sair")
echo e abra pelo atalho "PokeIdle Bot". Suas contas aparecem do jeito que estao.
echo.
pause
exit /b 0

:sem_python
echo [erro] Instale o Python 3.12 ou mais novo em https://www.python.org/downloads/
:erro
echo.
echo A instalacao nao terminou. Veja a mensagem acima.
pause
exit /b 1
