"""
Google Maps Scraper - Main Application
Requires: pip install customtkinter playwright pandas openpyxl
          playwright install chromium
"""

import customtkinter as ctk
import threading
import json
import csv
import time
import re
import os
from datetime import datetime
from pathlib import Path
import pandas as pd

# ── Playwright for browser automation ─────────────────────────────────────────
try:
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
    PLAYWRIGHT_OK = True
except ImportError:
    PLAYWRIGHT_OK = False

# ── Theme ──────────────────────────────────────────────────────────────────────
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

ACCENT   = "#1A73E8"      # Google blue
SUCCESS  = "#34A853"
WARNING  = "#FBBC04"
DANGER   = "#EA4335"
BG_DARK  = "#1E1E2E"
BG_MID   = "#2A2A3E"
BG_CARD  = "#313147"
FG_MAIN  = "#E8E8F0"
FG_DIM   = "#9090A8"


# ══════════════════════════════════════════════════════════════════════════════
#  DATA MODEL
# ══════════════════════════════════════════════════════════════════════════════
class PlaceRecord:
    fields = [
        "name", "category", "address", "city", "state", "country", "postal_code",
        "phone", "mobile", "website", "email",
        "rating", "reviews_count", "price_range",
        "latitude", "longitude",
        "hours_monday", "hours_tuesday", "hours_wednesday",
        "hours_thursday", "hours_friday", "hours_saturday", "hours_sunday",
        "plus_code", "maps_url", "scraped_at",
    ]

    def __init__(self):
        self.data = {f: "" for f in self.fields}

    def set(self, key, value):
        if key in self.data:
            self.data[key] = str(value).strip() if value else ""

    def to_dict(self):
        return dict(self.data)


# ══════════════════════════════════════════════════════════════════════════════
#  SCRAPER ENGINE
# ══════════════════════════════════════════════════════════════════════════════
class GoogleMapsScraper:
    def __init__(self, log_callback, progress_callback):
        self.log = log_callback
        self.set_progress = progress_callback
        self._stop = False
        self.results: list[PlaceRecord] = []

    def stop(self):
        self._stop = True

    def scrape(self, keyword: str, location: str, max_results: int, headless: bool):
        if not PLAYWRIGHT_OK:
            self.log("❌ Playwright not installed. Run: pip install playwright && playwright install chromium", "error")
            return []

        self.results = []
        self._stop = False
        query = f"{keyword} {location}".strip()
        url   = f"https://www.google.com/maps/search/{query.replace(' ', '+')}"

        self.log(f"🌐 Opening Google Maps: {query}", "info")

        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=headless,
                args=["--disable-blink-features=AutomationControlled",
                      "--no-sandbox", "--disable-dev-shm-usage"],
            )
            ctx     = browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
                locale="en-US",
            )
            page = ctx.new_page()

            try:
                # Use 'load' instead of 'networkidle' — Google Maps never
                # fully settles so networkidle always times out.
                self.log("🌍 Loading Google Maps…", "info")
                page.goto(url, wait_until="load", timeout=60000)
                time.sleep(3)

                # Accept cookies / consent screen if present (EU / ID region)
                for btn_text in ["Accept all", "Agree", "I agree", "Setuju", "Terima semua"]:
                    try:
                        page.click(f'text="{btn_text}"', timeout=2000)
                        self.log("  ✓ Dismissed consent dialog", "dim")
                        time.sleep(1)
                        break
                    except:
                        pass

                # Scroll results panel to load more
                self.log("📜 Scrolling to load results...", "info")
                panel_sel = 'div[role="feed"]'

                # Wait up to 15 s for the results feed to appear
                try:
                    page.wait_for_selector(panel_sel, timeout=15000)
                except Exception:
                    # Sometimes the feed selector differs — try alternate
                    alt = page.query_selector('div[aria-label*="Results"]')
                    if not alt:
                        self.log("⚠️  Could not find results feed. Tips:\n"
                                 "  • Disable headless mode to see what's happening\n"
                                 "  • Try a different keyword/location\n"
                                 "  • Google may have shown a CAPTCHA", "warn")
                        browser.close()
                        return []

                collected_urls = set()
                scroll_attempts = 0
                max_scrolls = max(10, max_results // 5)

                while len(collected_urls) < max_results and scroll_attempts < max_scrolls:
                    if self._stop:
                        break

                    links = page.query_selector_all('a[href*="/maps/place/"]')
                    for link in links:
                        href = link.get_attribute("href") or ""
                        if href and href not in collected_urls:
                            collected_urls.add(href)

                    self.log(f"  Found {len(collected_urls)} listings so far…", "dim")
                    self.set_progress(min(len(collected_urls) / max_results * 30, 30))

                    page.evaluate(
                        f'document.querySelector(\'{panel_sel}\').scrollTop += 2000'
                    )
                    time.sleep(1.5)
                    scroll_attempts += 1

                urls_to_visit = list(collected_urls)[:max_results]
                self.log(f"✅ Found {len(urls_to_visit)} places. Extracting details…", "success")

                for idx, place_url in enumerate(urls_to_visit):
                    if self._stop:
                        break

                    self.set_progress(30 + (idx / len(urls_to_visit)) * 65)
                    self.log(f"  [{idx+1}/{len(urls_to_visit)}] Visiting place…", "dim")

                    record = self._scrape_place(page, place_url)
                    if record:
                        self.results.append(record)
                        self.log(f"  ✓ {record.data['name']}", "success")
                    time.sleep(1.2)

            except Exception as ex:
                self.log(f"❌ Scraper error: {ex}", "error")
            finally:
                browser.close()

        self.set_progress(100)
        self.log(f"\n🎉 Done! Scraped {len(self.results)} places.", "success")
        return self.results

    # ── Extract single place ───────────────────────────────────────────────
    def _scrape_place(self, page, url: str) -> PlaceRecord | None:
        rec = PlaceRecord()
        rec.set("maps_url", url)
        rec.set("scraped_at", datetime.now().isoformat())

        try:
            page.goto(url, wait_until="load", timeout=40000)
            # Wait for the place title to appear (confirms page rendered)
            try:
                page.wait_for_selector('h1', timeout=8000)
            except Exception:
                pass
            time.sleep(1.5)

            # Name
            for sel in ['h1.DUwDvf', 'h1[class*="fontHeadlineLarge"]', 'h1']:
                el = page.query_selector(sel)
                if el:
                    rec.set("name", el.inner_text())
                    break

            # Category
            el = page.query_selector('button[jsaction*="category"]')
            if not el:
                el = page.query_selector('span.DkEaL')
            if el:
                rec.set("category", el.inner_text())

            # Address
            addr_el = page.query_selector('button[data-item-id="address"]')
            if addr_el:
                addr_full = addr_el.get_attribute("aria-label") or addr_el.inner_text()
                rec.set("address", addr_full.replace("Address: ", ""))
                self._parse_address(rec, rec.data["address"])

            # Phone (landline)
            phone_el = page.query_selector('button[data-item-id*="phone:tel"]')
            if phone_el:
                ph = phone_el.get_attribute("aria-label") or phone_el.inner_text()
                rec.set("phone", re.sub(r'\D', '', ph.replace("Phone:", "").strip()))

            # Website
            web_el = page.query_selector('a[data-item-id="authority"]')
            if web_el:
                rec.set("website", web_el.get_attribute("href") or web_el.inner_text())

            # Rating & reviews
            rating_el = page.query_selector('div.F7nice span[aria-hidden="true"]')
            if rating_el:
                rec.set("rating", rating_el.inner_text())
            reviews_el = page.query_selector('span[aria-label*="reviews"]')
            if reviews_el:
                raw = reviews_el.get_attribute("aria-label") or ""
                nums = re.findall(r'[\d,]+', raw)
                if nums:
                    rec.set("reviews_count", nums[0].replace(",", ""))

            # Price range
            price_el = page.query_selector('span[aria-label*="Price"]')
            if price_el:
                rec.set("price_range", price_el.inner_text())

            # Hours
            self._extract_hours(page, rec)

            # ── Coordinates — 4-method cascade ──────────────────────────
            # Problem: Google Maps rewrites the URL client-side AFTER page.goto()
            # finishes, so reading page.url immediately often misses @lat,lng.
            # We poll for up to 5 seconds, then try 3 fallback sources.
            lat, lng = "", ""

            # Method 1: poll for JS URL rewrite (@lat,lng appears after JS runs)
            for _ in range(10):
                current_url = page.url
                m = re.search(r'@(-?\d+\.\d+),(-?\d+\.\d+)', current_url)
                if m:
                    lat, lng = m.group(1), m.group(2)
                    break
                time.sleep(0.5)

            # Method 2: <link rel="canonical"> sometimes has coords even if URL doesn't
            if not lat:
                canonical = page.query_selector('link[rel="canonical"]')
                if canonical:
                    href = canonical.get_attribute("href") or ""
                    m2 = re.search(r'@(-?\d+\.\d+),(-?\d+\.\d+)', href)
                    if m2:
                        lat, lng = m2.group(1), m2.group(2)

            # Method 3: og:image meta tag encodes center=lat,lng in the map thumbnail URL
            if not lat:
                og_img = page.query_selector('meta[property="og:image"]')
                if og_img:
                    content = og_img.get_attribute("content") or ""
                    m3 = re.search(r'center=(-?\d+\.\d+),(-?\d+\.\d+)', content)
                    if m3:
                        lat, lng = m3.group(1), m3.group(2)

            # Method 4: JSON-LD structured data Google inlines on the page
            if not lat:
                for script in page.query_selector_all('script[type="application/ld+json"]'):
                    text = script.inner_text()
                    m4 = re.search(r'"latitude":\s*(-?\d+\.\d+).*?"longitude":\s*(-?\d+\.\d+)', text)
                    if m4:
                        lat, lng = m4.group(1), m4.group(2)
                        break

            if lat:
                rec.set("latitude", lat)
                rec.set("longitude", lng)

            # Plus code
            plus_el = page.query_selector('button[data-item-id="oloc"]')
            if plus_el:
                rec.set("plus_code", plus_el.inner_text())

        except Exception as ex:
            pass  # partial record still returned

        return rec if rec.data["name"] else None

    def _parse_address(self, rec: PlaceRecord, addr: str):
        parts = [p.strip() for p in addr.split(",")]
        if len(parts) >= 1:
            rec.set("city", parts[-3] if len(parts) >= 3 else "")
            rec.set("state", parts[-2] if len(parts) >= 2 else "")
            rec.set("country", parts[-1] if len(parts) >= 1 else "")

    def _extract_hours(self, page, rec: PlaceRecord):
        days = ["monday","tuesday","wednesday","thursday","friday","saturday","sunday"]
        try:
            # Try opening hours table
            rows = page.query_selector_all('tr.y0skZc')
            for row in rows:
                day_el = row.query_selector('td.ylH6lf')
                hrs_el = row.query_selector('td.mxowUb')
                if day_el and hrs_el:
                    d = day_el.inner_text().strip().lower()
                    h = hrs_el.inner_text().strip()
                    for day in days:
                        if d.startswith(day[:3]):
                            rec.set(f"hours_{day}", h)
        except:
            pass


# ══════════════════════════════════════════════════════════════════════════════
#  EXPORT
# ══════════════════════════════════════════════════════════════════════════════
class Exporter:
    @staticmethod
    def to_csv(records: list[PlaceRecord], path: str):
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=PlaceRecord.fields)
            w.writeheader()
            for r in records:
                w.writerow(r.to_dict())

    @staticmethod
    def to_excel(records: list[PlaceRecord], path: str):
        df = pd.DataFrame([r.to_dict() for r in records])
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Places")
            ws = writer.sheets["Places"]
            for col in ws.columns:
                max_len = max(len(str(c.value or "")) for c in col) + 2
                ws.column_dimensions[col[0].column_letter].width = min(max_len, 40)

    @staticmethod
    def to_json(records: list[PlaceRecord], path: str):
        with open(path, "w", encoding="utf-8") as f:
            json.dump([r.to_dict() for r in records], f, indent=2, ensure_ascii=False)


# ══════════════════════════════════════════════════════════════════════════════
#  GUI
# ══════════════════════════════════════════════════════════════════════════════
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Google Maps Scraper")
        self.geometry("1060x720")
        self.minsize(900, 620)
        self.configure(fg_color=BG_DARK)

        self._scraper   = None
        self._results   = []
        self._thread    = None

        self._build_ui()
        self._check_deps()

    # ── Dependency check ───────────────────────────────────────────────────
    def _check_deps(self):
        if not PLAYWRIGHT_OK:
            self._log("⚠  Playwright not found. Install with:\n"
                      "   pip install playwright\n"
                      "   playwright install chromium", "warn")
        else:
            self._log("✅ All dependencies OK. Ready to scrape!", "success")

    # ── Build UI ───────────────────────────────────────────────────────────
    def _build_ui(self):
        # ── Header ────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(self, fg_color=BG_MID, corner_radius=0, height=58)
        hdr.pack(fill="x", side="top")
        hdr.pack_propagate(False)

        ctk.CTkLabel(
            hdr, text="🗺  Google Maps Scraper",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=FG_MAIN,
        ).pack(side="left", padx=20, pady=12)

        self._status_badge = ctk.CTkLabel(
            hdr, text="● Ready", font=ctk.CTkFont(size=13),
            text_color=SUCCESS,
        )
        self._status_badge.pack(side="right", padx=20)

        # ── Main body ──────────────────────────────────────────────────────
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=12)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        # Left panel
        left = ctk.CTkFrame(body, fg_color=BG_MID, corner_radius=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0,8))
        self._build_left(left)

        # Right panel
        right = ctk.CTkFrame(body, fg_color=BG_MID, corner_radius=12)
        right.grid(row=0, column=1, sticky="nsew")
        self._build_right(right)

    def _build_left(self, parent):
        parent.columnconfigure(0, weight=1)

        ctk.CTkLabel(
            parent, text="Search Settings",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=FG_MAIN,
        ).grid(row=0, column=0, padx=16, pady=(16,4), sticky="w")

        # Keyword
        ctk.CTkLabel(parent, text="Keyword / Business Type", text_color=FG_DIM, font=ctk.CTkFont(size=12)).grid(row=1, column=0, padx=16, pady=(8,2), sticky="w")
        self._kw = ctk.CTkEntry(parent, placeholder_text="e.g. restaurant, hotel, clinic…", height=36)
        self._kw.grid(row=2, column=0, padx=16, sticky="ew")

        # Location
        ctk.CTkLabel(parent, text="Location / City", text_color=FG_DIM, font=ctk.CTkFont(size=12)).grid(row=3, column=0, padx=16, pady=(10,2), sticky="w")
        self._loc = ctk.CTkEntry(parent, placeholder_text="e.g. Jakarta, Surabaya, Bali…", height=36)
        self._loc.grid(row=4, column=0, padx=16, sticky="ew")

        # Max results
        ctk.CTkLabel(parent, text="Max Results", text_color=FG_DIM, font=ctk.CTkFont(size=12)).grid(row=5, column=0, padx=16, pady=(10,2), sticky="w")
        slider_row = ctk.CTkFrame(parent, fg_color="transparent")
        slider_row.grid(row=6, column=0, padx=16, sticky="ew")
        slider_row.columnconfigure(0, weight=1)
        self._max_var = ctk.IntVar(value=20)
        self._slider = ctk.CTkSlider(slider_row, from_=5, to=200, variable=self._max_var, command=self._update_slider_label)
        self._slider.grid(row=0, column=0, sticky="ew")
        self._slider_lbl = ctk.CTkLabel(slider_row, text="20", width=40, text_color=ACCENT, font=ctk.CTkFont(weight="bold"))
        self._slider_lbl.grid(row=0, column=1, padx=(8,0))

        # Options
        opts = ctk.CTkFrame(parent, fg_color="transparent")
        opts.grid(row=7, column=0, padx=16, pady=(12,0), sticky="ew")
        opts.columnconfigure((0,1), weight=1)

        self._headless_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(opts, text="Headless mode", variable=self._headless_var, text_color=FG_DIM, font=ctk.CTkFont(size=12)).grid(row=0, column=0, sticky="w")

        # Export format
        ctk.CTkLabel(parent, text="Export Format", text_color=FG_DIM, font=ctk.CTkFont(size=12)).grid(row=8, column=0, padx=16, pady=(12,2), sticky="w")
        self._fmt = ctk.CTkSegmentedButton(
            parent, values=["CSV", "Excel", "JSON", "All"],
            font=ctk.CTkFont(size=12),
        )
        self._fmt.set("CSV")
        self._fmt.grid(row=9, column=0, padx=16, sticky="ew")

        # Output folder
        ctk.CTkLabel(parent, text="Output Folder", text_color=FG_DIM, font=ctk.CTkFont(size=12)).grid(row=10, column=0, padx=16, pady=(10,2), sticky="w")
        folder_row = ctk.CTkFrame(parent, fg_color="transparent")
        folder_row.grid(row=11, column=0, padx=16, sticky="ew")
        folder_row.columnconfigure(0, weight=1)
        self._outdir = ctk.CTkEntry(folder_row, placeholder_text="./output", height=32)
        self._outdir.insert(0, "./output")
        self._outdir.grid(row=0, column=0, sticky="ew")
        ctk.CTkButton(folder_row, text="…", width=36, height=32, command=self._browse_folder).grid(row=0, column=1, padx=(4,0))

        # Buttons
        btns = ctk.CTkFrame(parent, fg_color="transparent")
        btns.grid(row=12, column=0, padx=16, pady=16, sticky="ew")
        btns.columnconfigure((0,1), weight=1)

        self._btn_start = ctk.CTkButton(
            btns, text="▶  Start Scraping",
            fg_color=ACCENT, hover_color="#1557B0",
            font=ctk.CTkFont(size=13, weight="bold"),
            height=40,
            command=self._start,
        )
        self._btn_start.grid(row=0, column=0, sticky="ew", padx=(0,4))

        self._btn_stop = ctk.CTkButton(
            btns, text="⏹  Stop",
            fg_color=DANGER, hover_color="#C62828",
            font=ctk.CTkFont(size=13),
            height=40,
            state="disabled",
            command=self._stop,
        )
        self._btn_stop.grid(row=0, column=1, sticky="ew", padx=(4,0))

        self._btn_export = ctk.CTkButton(
            parent, text="💾  Export Results",
            fg_color=SUCCESS, hover_color="#2E7D32",
            font=ctk.CTkFont(size=13),
            height=38,
            state="disabled",
            command=self._export,
        )
        self._btn_export.grid(row=13, column=0, padx=16, pady=(0,16), sticky="ew")

        # Progress bar
        self._progress = ctk.CTkProgressBar(parent, height=8)
        self._progress.set(0)
        self._progress.grid(row=14, column=0, padx=16, pady=(0,16), sticky="ew")

        self._progress_lbl = ctk.CTkLabel(parent, text="0%", text_color=FG_DIM, font=ctk.CTkFont(size=11))
        self._progress_lbl.grid(row=15, column=0, padx=16, pady=(0,12), sticky="e")

    def _build_right(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=3)
        parent.rowconfigure(3, weight=2)

        # ── Log ──────────────────────────────────────────────────────────
        ctk.CTkLabel(
            parent, text="Activity Log",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=FG_MAIN,
        ).grid(row=0, column=0, padx=16, pady=(16,4), sticky="w")

        self._log_box = ctk.CTkTextbox(
            parent, fg_color=BG_CARD, text_color=FG_MAIN,
            font=ctk.CTkFont(family="Courier", size=12),
            corner_radius=8, wrap="word",
        )
        self._log_box.grid(row=1, column=0, padx=16, sticky="nsew")
        self._log_box.configure(state="disabled")

        # ── Results preview ───────────────────────────────────────────────
        ctk.CTkLabel(
            parent, text="Results Preview",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=FG_MAIN,
        ).grid(row=2, column=0, padx=16, pady=(12,4), sticky="w")

        self._result_box = ctk.CTkTextbox(
            parent, fg_color=BG_CARD, text_color=FG_MAIN,
            font=ctk.CTkFont(family="Courier", size=11),
            corner_radius=8, wrap="none",
        )
        self._result_box.grid(row=3, column=0, padx=16, pady=(0,16), sticky="nsew")
        self._result_box.configure(state="disabled")

    # ── Controls ───────────────────────────────────────────────────────────
    def _update_slider_label(self, val):
        self._slider_lbl.configure(text=str(int(float(val))))

    def _browse_folder(self):
        from tkinter import filedialog
        d = filedialog.askdirectory()
        if d:
            self._outdir.delete(0, "end")
            self._outdir.insert(0, d)

    def _log(self, msg: str, level: str = "info"):
        colors = {"info": FG_MAIN, "success": SUCCESS, "warn": WARNING, "error": DANGER, "dim": FG_DIM}
        self._log_box.configure(state="normal")
        self._log_box.insert("end", msg + "\n")
        self._log_box.see("end")
        self._log_box.configure(state="disabled")

    def _set_progress(self, pct: float):
        self._progress.set(pct / 100)
        self._progress_lbl.configure(text=f"{int(pct)}%")

    def _show_results(self, records: list[PlaceRecord]):
        self._result_box.configure(state="normal")
        self._result_box.delete("1.0", "end")
        header = " | ".join(["Name".ljust(30), "Phone".ljust(16), "Rating".ljust(6), "Address".ljust(40), "Lat".ljust(12), "Lng"])
        self._result_box.insert("end", header + "\n" + "-" * len(header) + "\n")
        for r in records:
            d = r.data
            row = " | ".join([
                d["name"][:29].ljust(30),
                d["phone"][:15].ljust(16),
                d["rating"][:5].ljust(6),
                d["address"][:39].ljust(40),
                d["latitude"][:11].ljust(12),
                d["longitude"],
            ])
            self._result_box.insert("end", row + "\n")
        self._result_box.configure(state="disabled")

    def _start(self):
        kw  = self._kw.get().strip()
        loc = self._loc.get().strip()
        if not kw:
            self._log("❌ Please enter a keyword.", "error"); return
        if not loc:
            self._log("❌ Please enter a location.", "error"); return

        self._btn_start.configure(state="disabled")
        self._btn_stop.configure(state="normal")
        self._btn_export.configure(state="disabled")
        self._status_badge.configure(text="● Scraping…", text_color=WARNING)
        self._progress.set(0)
        self._result_box.configure(state="normal")
        self._result_box.delete("1.0", "end")
        self._result_box.configure(state="disabled")

        max_r    = int(self._max_var.get())
        headless = self._headless_var.get()

        def run():
            scraper = GoogleMapsScraper(
                log_callback=lambda m, l="info": self.after(0, self._log, m, l),
                progress_callback=lambda p: self.after(0, self._set_progress, p),
            )
            self._scraper = scraper
            results = scraper.scrape(kw, loc, max_r, headless)
            self._results = results
            self.after(0, self._on_done, results)

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()

    def _stop(self):
        if self._scraper:
            self._scraper.stop()
            self._log("⏹ Stop requested…", "warn")

    def _on_done(self, results):
        self._btn_start.configure(state="normal")
        self._btn_stop.configure(state="disabled")
        if results:
            self._btn_export.configure(state="normal")
            self._status_badge.configure(text=f"● {len(results)} found", text_color=SUCCESS)
            self._show_results(results)
        else:
            self._status_badge.configure(text="● No results", text_color=DANGER)

    def _export(self):
        if not self._results:
            return
        outdir = self._outdir.get() or "./output"
        Path(outdir).mkdir(parents=True, exist_ok=True)
        ts  = datetime.now().strftime("%Y%m%d_%H%M%S")
        fmt = self._fmt.get()

        saved = []
        try:
            if fmt in ("CSV", "All"):
                p = f"{outdir}/places_{ts}.csv"
                Exporter.to_csv(self._results, p); saved.append(p)
            if fmt in ("Excel", "All"):
                p = f"{outdir}/places_{ts}.xlsx"
                Exporter.to_excel(self._results, p); saved.append(p)
            if fmt in ("JSON", "All"):
                p = f"{outdir}/places_{ts}.json"
                Exporter.to_json(self._results, p); saved.append(p)
            for s in saved:
                self._log(f"💾 Saved: {s}", "success")
        except Exception as ex:
            self._log(f"❌ Export error: {ex}", "error")


# ══════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    app = App()
    app.mainloop()
