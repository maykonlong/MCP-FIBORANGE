@echo off
title FIBORANGE - Status
cd /d %~dp0
python auto_trader.py --status
pause
