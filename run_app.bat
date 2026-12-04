@echo off
REM Double-click to install the requirements (first run only takes a minute) and open the dashboard.
cd /d "%~dp0"
py -m pip install -r requirements.txt --quiet
py -m streamlit run app.py
pause
