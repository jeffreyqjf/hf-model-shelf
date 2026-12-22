@echo off
cd /d "%~dp0"
python -c "import huggingface_hub" 2>nul
if errorlevel 1 (
  echo Please install huggingface_hub using python -m pip install huggingface_hub
  pause
  exit /b 1
)
python app.py
pause
