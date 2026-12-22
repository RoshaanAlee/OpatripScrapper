# OpatripScrapper

Collects tour listings from [opatrip.com](https://opatrip.com) into a spreadsheet.

## Desktop app (Windows and Mac)

**[Download the latest version](https://github.com/RoshaanAlee/OpatripScrapper/releases/latest)**

| Computer | File |
|---|---|
| Windows | `OpatripScrapper-Windows.exe` |
| Mac (Apple chip or Intel) | `OpatripScrapper-Mac.zip` |

### First time opening

The app is not signed with a paid developer certificate, so each system warns once:

- **Windows:** if a blue "Windows protected your PC" box appears, click **More info → Run anyway**.
- **Mac:** unzip the file, then right-click **OpatripScrapper** → **Open** → **Open**.
  If macOS still refuses: **System Settings → Privacy & Security**, scroll down and click **Open Anyway**.

### How to use

1. Paste a link into **Country link**, for example
   `https://opatrip.com/search-results?q=Germany` or
   `https://opatrip.com/destinations/europe/germany`.
2. Click **Browse...** and choose where to save. The app remembers the folder.
3. Press **Enter** or click **Scrape**.

You get an Excel file with the columns **Country, City, Tour Title, Price, Duration**.

## Web app (Streamlit)

```bash
pip install -r requirements.txt
streamlit run app.py
```

It uses Playwright's Chromium; `packages.txt` lists the system libraries for Streamlit Community Cloud.

## For the maintainer: publishing a new version

GitHub builds the desktop apps (see `.github/workflows/build.yml`).

1. Change `opatrip_scraper.py` and push it to `main`. Test the builds from the **Actions** tab → latest run → **Artifacts**.
2. Publish them with a new version tag:

```bash
git tag v1.0.1
git push origin v1.0.1
```

To run from source (Python 3.10+): `pip install openpyxl`, then `python opatrip_scraper.py`.
On Windows, `build_exe.bat` builds the `.exe` on your own PC.
