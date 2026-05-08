# Sales Order Analyzer - Windows EXE Packaging

This repository contains `Sales_order_analyzer.py` and packaging support for building a Windows executable.

## Build a Windows EXE
1. Open a Windows environment with Python 3 installed.
2. Open Command Prompt in this repository folder.
3. Install dependencies:
   ```bat
   python -m pip install -r requirements.txt
   ```
4. Run the build script:
   ```bat
   build_exe.bat
   ```
5. The output EXE will be generated in the `dist\` folder as `SalesOrderAnalyzer.exe`.

## Notes
- This environment is macOS, so creating a Windows EXE directly here is not possible.
- A local Git repository has been initialized, but remote GitHub access and authentication were not available here, so I could not create/push a private GitHub repo from this session.
- If you want, I can also add a Windows-specific `SalesOrderAnalyzer.spec` file for PyInstaller.
