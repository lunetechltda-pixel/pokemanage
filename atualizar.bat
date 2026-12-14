@echo off
setlocal
cd /d "%~dp0"
title PokeIdle Manager - atualizar

rem 1) fecha o app  2) faz backup dos seus dados  3) aplica o .zip de atualizacoes\  4) abre de novo

if not exist "venv\Scripts\python.exe" goto :sem_instalar

"venv\Scripts\python.exe" atualizador.py
set "FALHOU=%errorlevel%"

echo Abrindo o PokeIdle Manager...
start "" "venv\Scripts\pythonw.exe" lancador.py

if not "%FALHOU%"=="0" goto :erro
timeout /t 5 >nul
exit /b 0

:sem_instalar
echo Rode o instalar.bat primeiro (so precisa uma vez).
pause
exit /b 1

:erro
echo.
echo A atualizacao NAO foi aplicada: o app abriu na versao anterior. Veja a mensagem acima.
pause
exit /b 1
