@echo off
title FIBORANGE - Vigilante
cd /d %~dp0
echo Iniciando vigilante FIBORANGE...
echo Feche esta janela ou pressione Ctrl+C para parar com seguranca.
python auto_trader.py --run
pause
