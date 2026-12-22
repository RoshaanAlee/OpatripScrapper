"""OpatripScrapper desktop app.

Paste an Opatrip country link, choose a folder, and click Scrape. The app saves
an Excel file with the columns Country, City, Tour Title, Price and Duration.
"""

import json
import os
import queue
import re
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from openpyxl import Workbook
from openpyxl.styles import Font

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) OpatripScrapper/1.0"
API = "https://opatrip.com/api/"
TIMEOUT = 120    # seconds to wait for a response on a slow connection
RETRIES = 4      # extra attempts if a request fails
COLUMNS = ["Country", "City", "Tour Title", "Price", "Duration"]
COUNTRY_ALIASES = {
    "usa": "united states",
    "us": "united states",
    "united states of america": "united states",
    "america": "united states",
    "uk": "united kingdom",
    "uae": "united arab emirates",
}
SETTINGS_FILE = os.path.join(
    os.environ.get("APPDATA") or os.path.expanduser("~"), "OpatripScrapper", "settings.json"
)
BAD_LINK = (
    "Please paste an Opatrip link like one of these:\n\n"
    "https://opatrip.com/search-results?q=Germany\n"
    "https://opatrip.com/destinations/europe/germany"
)


def ssl_context():
    """Windows uses its own certificates. A packaged Mac app has none, so use certifi's."""
    if sys.platform == "darwin":
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    return None


# --------------------------------------------------------------------------- core

def get_json(path, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(1 + RETRIES):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT, context=ssl_context()) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise ValueError("Opatrip has no page at that link.") from exc
            if attempt == RETRIES:
                raise ValueError(f"Opatrip returned an error ({exc.code}). Try again later.") from exc
        except Exception as exc:  # dropped connection, timeout, short read
            if attempt == RETRIES:
                raise ValueError("Could not reach opatrip.com. Check your internet connection.") from exc
        time.sleep(2 ** attempt)


def country_path(name):
    """Return the API path of the country called `name`, or None if it is not a country."""
    wanted = " ".join(name.lower().split())
    wanted = COUNTRY_ALIASES.get(wanted, wanted)
    for continent in get_json("destinations")["data"]:
        for country in get_json(f"destinations/{continent['slug']}")["countries"]:
            if country["name"].lower() == wanted:
                return f"destinations/{continent['slug']}/{country['slug']}"
    return None


def resolve_link(link):
    """Turn an Opatrip page link into (api path, query parameters)."""
    link = link.strip()
    if not re.match(r"^https?://", link, re.I):
        link = "https://" + link
    parts = urllib.parse.urlsplit(link)
    host = (parts.hostname or "").lower()
    if not (host == "opatrip.com" or host.endswith(".opatrip.com")):
        raise ValueError(BAD_LINK)
    segments = [s for s in parts.path.split("/") if s]
    if segments[:1] == ["api"]:
        segments = segments[1:]
    params = dict(urllib.parse.parse_qsl(parts.query))
    params.pop("page", None)

    if segments in (["search-results"], ["search"]):
        query = params.get("q", "").strip()
        if not query:
            raise ValueError(BAD_LINK)
        # A search for a country name only matches text, so it misses most of that
        # country's tours and picks up others. Use the country's own page instead.
        if set(params) == {"q"}:
            path = country_path(query)
            if path:
                return path, {}
        return "search", params

    # destinations/<continent>/<country> or .../<city>
    if segments[:1] == ["destinations"] and len(segments) in (3, 4):
        return "/".join(urllib.parse.quote(s) for s in segments), params

    raise ValueError(BAD_LINK)


def format_price(tour):
    amount = tour.get("price_from_discounted") or tour.get("price_from")
    if amount in (None, ""):
        return ""
    value = float(amount)
    text = f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"
    currency = tour.get("currency") or "USD"
    text = f"${text}" if currency == "USD" else f"{currency} {text}"
    unit = (tour.get("type") or "").replace("-", " ")
    return f"{text} {unit}".strip()


def format_duration(tour):
    """Same wording as the tour cards on the website: '150 min', '2h', '3d'."""
    amount, unit = tour.get("duration"), tour.get("duration_unit") or ""
    if not amount or not unit:
        return ""
    for prefix, suffix in (("hour", "h"), ("minute", " min"), ("day", "d")):
        if unit.startswith(prefix):
            return f"{amount}{suffix}"
    return f"{amount} {unit}"


def to_row(tour):
    location = tour.get("location") or {}
    return [
        (location.get("country") or {}).get("name") or "",
        location.get("name") or "",
        (tour.get("title") or "").strip(),
        format_price(tour),
        format_duration(tour),
    ]


def scrape(link, report):
    """Return one row per tour. report(page, last_page, count) is called after each page."""
    path, params = resolve_link(link)
    tours, page, last_page = {}, 1, 1
    while page <= last_page:
        result = get_json(path, {**params, "page": page})
        data, meta = result.get("data"), result.get("meta")
        if not isinstance(data, list) or not isinstance(meta, dict):
            raise ValueError("That link does not show a list of tours.")
        last_page = meta.get("last_page") or 1
        for tour in data:
            tours[tour["id"]] = tour
        report(page, last_page, len(tours))
        page += 1
    if not tours:
        raise ValueError("No tours were found at that link.")
    return sorted((to_row(t) for t in tours.values()), key=lambda r: (r[0], r[1], r[2]))


def save_excel(rows, folder):
    countries = {r[0] for r in rows}
    label = countries.pop() if len(countries) == 1 else "tours"
    label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", label).strip(" .") or "tours"
    stem = f"Opatrip {label} {datetime.now():%Y-%m-%d %H-%M}"
    path, n = os.path.join(folder, stem + ".xlsx"), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{stem} ({n}).xlsx"), n + 1

    book = Workbook()
    sheet = book.active
    sheet.title = "Tours"
    sheet.append(COLUMNS)
    for row in rows:
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            cell.data_type = "s"  # keep text such as "=..." from running as a formula
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for letter, width in zip("ABCDE", (20, 22, 75, 22, 12)):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    book.save(path)
    return path


# ----------------------------------------------------------------------- settings

def load_folder():
    """The folder used last time, or Downloads."""
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            folder = json.load(f)["folder"]
        if os.path.isdir(folder):
            return folder
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return os.path.join(os.path.expanduser("~"), "Downloads")


def remember_folder(folder):
    try:
        os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({"folder": folder}, f)
    except OSError:
        pass  # not being able to remember the folder should not stop a scrape


# ---------------------------------------------------------------------------- GUI

def open_file(path):
    if sys.platform == "darwin":
        subprocess.run(["open", path], check=True)
    else:
        os.startfile(path)

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("OpatripScrapper")
        self.resizable(False, False)
        self.events = queue.Queue()
        self.busy = False

        pad = {"padx": 10, "pady": 6}
        frm = ttk.Frame(self, padding=12)
        frm.grid()

        ttk.Label(frm, text="Country link:").grid(row=0, column=0, sticky="w", **pad)
        self.link = tk.StringVar()
        link_entry = ttk.Entry(frm, textvariable=self.link, width=70)
        link_entry.grid(row=0, column=1, columnspan=2, sticky="we", **pad)
        link_entry.focus()

        ttk.Label(frm, text="Save to:").grid(row=1, column=0, sticky="w", **pad)
        self.folder = tk.StringVar(value=load_folder())
        ttk.Entry(frm, textvariable=self.folder, width=58).grid(row=1, column=1, sticky="we", **pad)
        ttk.Button(frm, text="Browse...", command=self.browse).grid(row=1, column=2, sticky="e", **pad)

        self.button = ttk.Button(frm, text="Scrape", command=self.start)
        self.button.grid(row=2, column=0, columnspan=3, **pad)

        self.bar = ttk.Progressbar(frm, length=520, mode="determinate")
        self.bar.grid(row=3, column=0, columnspan=3, **pad)
        self.status = tk.StringVar(value="Paste a country link, choose a folder, then click Scrape.")
        ttk.Label(frm, textvariable=self.status, wraplength=520).grid(
            row=4, column=0, columnspan=3, sticky="w", **pad
        )

        self.bind("<Return>", lambda _e: self.start())

    def browse(self):
        chosen = filedialog.askdirectory(initialdir=self.folder.get() or None, title="Choose where to save")
        if chosen:
            self.folder.set(os.path.normpath(chosen))
            remember_folder(self.folder.get())

    def start(self):
        if self.busy:
            return
        link, folder = self.link.get().strip(), self.folder.get().strip()
        if not link:
            messagebox.showwarning("Missing link", "Please paste a country link.")
            return
        if not folder or not os.path.isdir(folder):
            messagebox.showwarning("Missing folder", "Please choose a folder that exists.")
            return
        remember_folder(folder)
        self.busy = True
        self.button.state(["disabled"])
        self.bar["value"] = 0
        self.status.set("Reading the link...")
        threading.Thread(target=self.worker, args=(link, folder), daemon=True).start()
        self.after(100, self.poll)

    def worker(self, link, folder):
        try:
            rows = scrape(link, lambda *a: self.events.put(("progress", *a)))
            self.events.put(("done", save_excel(rows, folder), len(rows)))
        except PermissionError:
            self.events.put(("error", "Saving in that folder is not allowed. Choose another one."))
        except Exception as exc:
            self.events.put(("error", str(exc) or exc.__class__.__name__))

    def poll(self):
        while not self.events.empty():
            kind, *args = self.events.get()
            if kind == "progress":
                page, last_page, count = args
                self.bar["maximum"] = last_page
                self.bar["value"] = page
                self.status.set(f"Page {page} of {last_page}: {count} tours so far...")
                continue
            # "done" or "error": free the button before the pop-up, then stop polling
            self.button.state(["!disabled"])
            if kind == "done":
                path, count = args
                self.status.set(f"Saved {count} tours to {path}")
                if messagebox.askyesno("Done", f"Saved {count} tours to:\n{path}\n\nOpen the file?"):
                    try:
                        open_file(path)
                    except (OSError, subprocess.CalledProcessError):
                        messagebox.showinfo("Cannot open", "No program is set up to open Excel files.")
            else:
                self.status.set("Failed: " + args[0])
                messagebox.showerror("Could not scrape", args[0])
            self.busy = False
            return
        self.after(100, self.poll)


def self_test():
    """Used by the GitHub build: check that the packaged app starts, scrapes and saves."""
    try:
        App().destroy()
        rows = scrape("https://opatrip.com/destinations/europe/germany/berlin", lambda *a: None)
        with tempfile.TemporaryDirectory() as folder:
            save_excel(rows, folder)
    except Exception:
        return 1
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    App().mainloop()
