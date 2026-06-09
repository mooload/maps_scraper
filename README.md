# 🗺 Google Maps Scraper

A Python desktop app that scrapes business data from Google Maps with a modern dark GUI.

## Extracted Fields

| Field | Description |
|-------|-------------|
| `name` | Business name |
| `category` | Business category/type |
| `address` | Full address |
| `city`, `state`, `country`, `postal_code` | Parsed address parts |
| `phone` | Landline number |
| `mobile` | Mobile / WhatsApp number |
| `website` | Official website URL |
| `email` | Email (if listed) |
| `rating` | Google star rating (1–5) |
| `reviews_count` | Number of reviews |
| `price_range` | Price indicator ($ to $$$$) |
| `latitude` | GPS latitude |
| `longitude` | GPS longitude |
| `hours_monday` … `hours_sunday` | Opening hours per day |
| `plus_code` | Google Plus Code |
| `maps_url` | Direct Google Maps URL |
| `scraped_at` | Timestamp |

## Quick Start

### Option A — Auto setup (recommended)
```bash
python setup_and_run.py
```

### Option B — Manual setup
```bash
pip install -r requirements.txt
playwright install chromium
python app.py
```

## Requirements

- Python 3.10 or newer
- Internet connection
- ~200 MB disk space (for Chromium)

## Usage

1. Enter a **keyword** (e.g. `rumah makan`, `hotel`, `klinik`)
2. Enter a **location** (e.g. `Jakarta Selatan`, `Bali`, `Surabaya`)
3. Set **max results** (5–200)
4. Choose **export format**: CSV, Excel, JSON, or All
5. Click **▶ Start Scraping**
6. Results appear live in the preview panel
7. Click **💾 Export Results** when done

## Tips

- **Headless mode ON** = faster, no browser window
- **Headless mode OFF** = you can watch the browser scrape
- Be respectful: add delays, don't scrape thousands of places quickly
- Google Maps may occasionally show CAPTCHAs — turn off headless mode to solve them manually
- Results are saved to the `output/` folder by default

## Output Example (CSV)

```
name,category,address,phone,rating,latitude,longitude,...
"Warung Bu Sari","Indonesian Restaurant","Jl. Sudirman No. 12, Jakarta","02155512345","4.5","-6.208763","106.845599",...
```

## Legal Notice

This tool is for educational and research purposes only. Scraping Google Maps may violate Google's Terms of Service. Use responsibly and check applicable laws in your jurisdiction before use.
