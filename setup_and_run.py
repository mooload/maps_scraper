#!/usr/bin/env python3
"""
Quick setup + launcher for Google Maps Scraper.
Run:  python setup_and_run.py
"""

import subprocess, sys, os

def run(cmd):
    print(f"\n  $ {cmd}")
    subprocess.check_call(cmd, shell=True)

print("=" * 55)
print("  Google Maps Scraper — Setup & Launch")
print("=" * 55)

print("\n[1/3] Installing Python dependencies…")
run(f"{sys.executable} -m pip install -r requirements.txt -q")

print("\n[2/3] Installing Playwright Chromium browser…")
run(f"{sys.executable} -m playwright install chromium")

print("\n[3/3] Launching GUI…")
os.system(f"{sys.executable} app.py")
