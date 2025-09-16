#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
fetch_pdfs.py

Navigate -> find PDFs (unchanged logic) -> let Chrome download them -> parse from disk.

Key idea:
- Use Chrome prefs: "plugins.always_open_pdf_externally": True
  so direct PDF URLs are *downloaded* instead of opened in the viewer.
- Poll the download directory until the new .pdf finishes (no .crdownload),
  then parse with pypdf.

Outputs:
- data/downloads/        (all downloaded PDFs)
- data/parsed_pdfs/*.txt (extracted text per PDF)
- data/parsed_pdfs/summary.csv (label, month, url, pages, local_path)
"""

#Importing dependencies
from __future__ import annotations
import csv, os, re, time
from pathlib import Path
from typing import List, Tuple, Set
from urllib.parse import urljoin, urlparse

from pypdf import PdfReader

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager

#Configuration section for fetching pipeline

LANDING = "https://www.transportation.gov/individuals/aviation-consumer-protection/air-travel-consumer-reports"

TARGET_LINK_TEXTS = [
    "August 2025 Air Travel Consumer Report",
    "Air Travel Consumer Submissions Data: June - December 2024 and Full Year 2024",
    "Air Travel Consumer Submissions Data: June 2023 - December 2024",
    "2025 Air Travel Consumer Reports",
]

DOWNLOAD_DIR = Path("data/downloads").resolve()
PARSED_DIR   = Path("data/parsed_pdfs").resolve()
SUMMARY_CSV  = PARSED_DIR / "summary.csv"

#Utility helpers: prepare directories, check page readiness, clean filenames, and filter links

def ensure_dirs():
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    PARSED_DIR.mkdir(parents=True, exist_ok=True)
    if not SUMMARY_CSV.exists():
        with SUMMARY_CSV.open("w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(["label", "month_title", "pdf_url", "pages", "pdf_path", "txt_path"])

def wait_ready(driver, timeout: float = 15.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if driver.execute_script("return document.readyState") == "complete":
                return
        except Exception:
            pass
        time.sleep(0.15)

def sanitize_name(s: str) -> str:
    s = re.sub(r"[^\w\-.]+", "_", s.strip())
    return s[:180] or "file"

def is_same_site(u: str) -> bool:
    try:
        p = urlparse(u)
        return p.scheme in ("http","https") and p.netloc.endswith("transportation.gov")
    except Exception:
        return False

#Selenium helpers to start Chrome, find right links, and locate the PDFs

def launch_driver() -> webdriver.Chrome:
    ensure_dirs()
    opts = Options()
    # Keep window visible and open after script ends
    opts.add_experimental_option("detach", True)
    opts.add_argument("--disable-gpu")
    opts.add_argument("--no-sandbox")

    # Make PDFs auto-download to DOWNLOAD_DIR (no viewer UI)
    prefs = {
        "download.default_directory": str(DOWNLOAD_DIR),
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "plugins.always_open_pdf_externally": True,
        # Allow multiple files without prompt
        "profile.default_content_setting_values.automatic_downloads": 1,
    }
    opts.add_experimental_option("prefs", prefs)

    service = Service(ChromeDriverManager().install())
    return webdriver.Chrome(service=service, options=opts)

def find_link_by_text(driver, text_exact: str) -> str | None:
    for a in driver.find_elements(By.TAG_NAME, "a"):
        if (a.text or "").strip() == text_exact:
            h = a.get_attribute("href")
            if h: return h
    tgt = text_exact.lower()
    for a in driver.find_elements(By.TAG_NAME, "a"):
        t = (a.text or "").strip().lower()
        if tgt in t:
            h = a.get_attribute("href")
            if h: return h
    return None

def links_in_reports_block(driver) -> List[Tuple[str, str]]:
    """
    Anchors between 'Reports' (h2/h3) and the next heading.
    Filters out mailto/tel/javascript/# and non-transportation.gov links.
    """
    js = r"""
      const out = [];
      const hs = Array.from(document.querySelectorAll('h2, h3'));
      const i = hs.findIndex(h => h.textContent.trim().toLowerCase() === 'reports');
      if (i === -1) return out;
      const start = hs[i];
      const stop  = hs.slice(i+1).find(Boolean);
      let n = start.nextElementSibling;
      while (n && n !== stop) {
        for (const a of n.querySelectorAll('a[href]')) {
          const txt  = (a.textContent || '').trim();
          const href = (a.getAttribute('href') || '').trim();
          if (!href) continue;
          if (/^(mailto:|tel:|javascript:|#)/i.test(href)) continue;
          out.push([txt, href]);
        }
        n = n.nextElementSibling;
      }
      return out;
    """
    items = driver.execute_script(js) or []
    base = driver.current_url
    seen: Set[str] = set(); out=[]
    for txt, href in items:
        absu = urljoin(base, href)
        if absu in seen: 
            continue
        if not is_same_site(absu):
            continue
        seen.add(absu)
        out.append((txt, absu))
    return out

def find_pdf_after_document(driver) -> str | None:
    """
    First anchor after a heading that contains 'Document' (or 'Downloads').
    Prefer .pdf; fallback to first anchor if needed. Same-site only.
    """
    xps = [
        "//*[self::h1 or self::h2 or self::h3]"
        "[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'document') "
        " or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'downloads')]"
        "/following::a[contains(@href,'.pdf')][1]",
        "//*[self::h1 or self::h2 or self::h3]"
        "[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'document') "
        " or contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'downloads')]"
        "/following::a[1]",
    ]
    for xp in xps:
        try:
            el = driver.find_element(By.XPATH, xp)
            href = (el.get_attribute("href") or "").strip()
            if href:
                absu = urljoin(driver.current_url, href)
                if is_same_site(absu):
                    return absu
        except Exception:
            pass
    # Fallback: any explicit .pdf on page
    try:
        el = driver.find_element(By.CSS_SELECTOR, 'a[href$=".pdf"]')
        href = (el.get_attribute("href") or "").strip()
        if href:
            absu = urljoin(driver.current_url, href)
            if is_same_site(absu):
                return absu
    except Exception:
        pass
    return None

#Managing downloads: keeping track of what PDFs are in downloads folder and wait until new PDF finishes downloading

def list_downloads() -> Set[Path]:
    return set(p for p in DOWNLOAD_DIR.glob("*") if p.is_file())

def newest_pdf(prev: Set[Path]) -> Path | None:
    pdfs = [p for p in DOWNLOAD_DIR.glob("*.pdf") if p.is_file() and p not in prev]
    if not pdfs:
        return None
    return max(pdfs, key=lambda p: p.stat().st_mtime)

def wait_for_download_complete(before: Set[Path], timeout: float = 90.0) -> Path | None:
    """
    Wait for a new .pdf to appear (not .crdownload). Returns the new file path.
    """
    end = time.time() + timeout
    while time.time() < end:
        # Any .crdownload still in progress?
        in_progress = list(DOWNLOAD_DIR.glob("*.crdownload"))
        if in_progress:
            time.sleep(0.5)
            continue
        # See if a new PDF arrived
        np = newest_pdf(before)
        if np and np.exists() and np.suffix.lower() == ".pdf":
            return np
        time.sleep(0.3)
    return None

#Takes freshly downloaded PDF, extract text, and then saves the text and the metadata

def parse_pdf_file(path: Path) -> tuple[int, str]:
    reader = PdfReader(str(path))
    n = len(reader.pages)
    parts = []
    for i in range(n):
        try:
            txt = reader.pages[i].extract_text() or ""
            if txt:
                parts.append(txt)
        except Exception:
            continue
    return n, "\n".join(parts)

def save_parsed(label: str, month: str, pdf_url: str, pdf_path: Path, pages: int, text: str):
    base = sanitize_name(f"{label}__{month}__{pdf_path.name}")
    txt_path = PARSED_DIR / (base + ".txt")
    txt_path.write_text(text, encoding="utf-8", errors="ignore")
    with SUMMARY_CSV.open("a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([label, month, pdf_url, pages, str(pdf_path), str(txt_path)])
    print(f"         ✓ Parsed {pages} page(s) → {txt_path.name}")

#Automates full workflow of finding, downloading, and saving the text from the PDFs

def process_target(driver, label: str):
    print("\n" + "=" * 80)
    print(f"[Target] {label}")

    # Resolve from landing
    driver.get(LANDING); wait_ready(driver)
    href = find_link_by_text(driver, label)
    if not href:
        print("  → Link not found on landing page.")
        return

    print(f"  → Opening: {href}")
    driver.get(href); wait_ready(driver)

    month_links = links_in_reports_block(driver)
    if not month_links:
        print("  → No ‘Reports’ list; scanning this page directly.")
        month_links = [("(single page)", driver.current_url)]

    parsed = 0
    for i, (title, url) in enumerate(month_links, 1):
        print(f"    [{i:02d}] {title} -> {url}")
        driver.get(url); wait_ready(driver)

        pdf_url = find_pdf_after_document(driver)
        if not pdf_url:
            print("         ⚠️ No PDF link found near ‘Document’.")
            continue

        # Start download by navigating to the direct PDF URL
        print(f"         → Downloading PDF: {pdf_url}")
        before = list_downloads()
        driver.get(pdf_url)                 # with Chrome prefs, this triggers a file download
        path = wait_for_download_complete(before, timeout=120.0)
        if not path:
            print("         ⚠️ Download did not complete (timeout).")
            continue

        # Parse from disk
        try:
            pages, text = parse_pdf_file(path)
            save_parsed(label, title, pdf_url, path, pages, text)
            parsed += 1
        except Exception as e:
            print(f"         ⚠️ Parse failed: {e}")

    print(f"  ✅ Done: parsed {parsed}/{len(month_links)} PDFs for “{label}”. Output → {PARSED_DIR}")

def main():
    ensure_dirs()
    driver = launch_driver()
    print(f"Opening landing: {LANDING}")
    driver.get(LANDING); wait_ready(driver)

    for label in TARGET_LINK_TEXTS:
        process_target(driver, label)

    print("\nAll done. Downloads →", DOWNLOAD_DIR)
    print("Parsed text & summary →", PARSED_DIR)
    print("Browser stays open (detach=True). Ctrl-C to stop.")

if __name__ == "__main__":
    main()