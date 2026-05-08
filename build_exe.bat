@echo off
REM Build a Windows EXE for the Sales Order Analyzer script.
REM Run this on a Windows machine with Python installed.
pyinstaller --onefile --name SalesOrderAnalyzer --windowed --clean Sales_order_analyzer.py
echo Build complete. The EXE will be in the dist\ folder.
pause
