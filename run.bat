@echo off
REM Ενημερώνει τα δεδομένα και ανοίγει την εφαρμογή στον υπολογιστή
cd /d "%~dp0"
python -m pip install -q -r requirements.txt
python build.py
start "" http://127.0.0.1:8765
python -m http.server 8765 --bind 127.0.0.1 --directory docs
