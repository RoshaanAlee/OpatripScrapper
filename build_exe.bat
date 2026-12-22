@echo off
rem Rebuilds dist\OpatripScrapper.exe after you change opatrip_scraper.py
cd /d "%~dp0"
python -m pip install openpyxl pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name OpatripScrapper --specpath build --exclude-module numpy --exclude-module pandas --exclude-module PIL --exclude-module lxml opatrip_scraper.py
pause
