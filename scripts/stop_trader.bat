@echo off
title FIBORANGE - Parar
cd /d %~dp0
python auto_trader.py --stop
pause
