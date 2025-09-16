#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
scraper.py — ATCR analytics with strict airline detection, column mapping,
canonical merging, and Notoriety Score.

Behavior:
- Parses PDFs in data/downloads/ with pdfplumber (not OCR).
- Finds per-page columns for On-Time %, Cancel % and Mishandled per 1,000.
- Canonicalizes airline names and merges across pages/tables.
- Computes Notoriety Score (higher = worse):
    Weights: cancel 50%, mishandled 35%, on-time 15%.
- Formatting: mishandled as integer; % and score to 2 decimals.
- Regionals are KEPT in the dataset (so you can search them),
  but are HIDDEN from top lists / default output unless explicitly queried.

Usage:
  python3 src/scraper.py --rebuild [--debug]
  python3 src/scraper.py --airline "Delta"
  python3 src/scraper.py --top 10
  python3 src/scraper.py --top 10 --include-regionals
"""

#Importing libraries needed for parsing PDFs, cleaning text, and organizing the extracted airline data
from __future__ import annotations
import argparse, re, sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

import numpy as np
import pandas as pd

try:
    import pdfplumber
except Exception:
    print("[ERR] pdfplumber is required: pip install pdfplumber", file=sys.stderr)
    raise

#Where the scraper reads PDFs from and where it saves the extracted airline data
DOWNLOAD_DIR = Path("data/downloads")
OUT_DIR      = Path("data/aqi")
DEBUG_DIR    = OUT_DIR / "debug"
METRICS_CSV  = OUT_DIR / "airline_metrics.csv"
ALIASES_CSV  = OUT_DIR / "airline_entities.csv"

#Building mapping logic to standardize airline names
AIRLINE_CANON: Dict[str, List[str]] = {
    "Alaska Airlines": ["alaska"],
    "Allegiant Air": ["allegiant"],
    "American Airlines": ["american"],
    "Delta Air Lines": ["delta", "delta air lines"],
    "Frontier Airlines": ["frontier"],
    "Hawaiian Airlines": ["hawaiian"],
    "JetBlue Airways": ["jetblue", "jet blue", "jetblue airways"],
    "Southwest Airlines": ["southwest"],
    "Spirit Airlines": ["spirit"],
    "United Airlines": ["united"],
    # regionals commonly shown
    "Endeavor Air": ["endeavor"],
    "Envoy Air": ["envoy"],
    "Horizon Air": ["horizon"],
    "Mesa Airlines": ["mesa"],
    "PSA Airlines": ["psa"],
    "Republic Airways": ["republic"],
    "SkyWest Airlines": ["skywest"],
    "Piedmont Airlines": ["piedmont"],
}
ALIAS_TO_CANON = {a.lower(): canon for canon, aliases in AIRLINE_CANON.items()
                  for a in [canon, *aliases]}
CANON_TOKENS = ("airlines", "airways", "air lines")  # strong tokens for true carriers

#Turns short aliases for airlines into its full name
SHORT_ALIASES = {
    "delta": "Delta Air Lines",
    "american": "American Airlines",
    "united": "United Airlines",
    "alaska": "Alaska Airlines",
    "jetblue": "JetBlue Airways",
    "jet blue": "JetBlue Airways",
    "southwest": "Southwest Airlines",
    "frontier": "Frontier Airlines",
    "spirit": "Spirit Airlines",
    "hawaiian": "Hawaiian Airlines",
    "envoy": "Envoy Air",
    "endeavor": "Endeavor Air",
    "republic": "Republic Airways",
    "skywest": "SkyWest Airlines",
    "piedmont": "Piedmont Airlines",
    "psa": "PSA Airlines",
    "horizon": "Horizon Air",
    "mesa": "Mesa Airlines",
}

# Regional airlines to hide from leaderboards unless explicitly searched
REGIONALS = {
    "PSA Airlines",
    "Envoy Air",
    "Republic Airways",
    "Piedmont Airlines",
    "SkyWest Airlines",
    "Horizon Air",
    "Mesa Airlines",
    "Endeavor Air",
}

#Filter list of negative phrases (ones that aren't airlines)
NEGATIVE_LEX = (
    "office of", "department of", "bureau", "report", "table", "figure",
    "exhibit", "appendix", "total", "all carriers", "all reporting carriers"
)

#Defines patterns to locate performance columns and numbers in the PDFs, and the realistic ranges for those numbers
HDR_ON_TIME   = re.compile(r"\bon[-\s]?time\b.*\b(arrival|arrivals|performance)\b", re.I)
HDR_CANCEL    = re.compile(r"\bcancel(?:led|ed|lations?)\b", re.I)
HDR_BAG       = re.compile(r"\bmishandled\b.*\bbag(?:gage|s)?\b|\bbaggage\b.*\b(mishandled|handling)\b", re.I)

PCT_RE        = re.compile(r"([-+]?\d+(?:\.\d+)?)\s*%")
NUM_RE        = re.compile(r"[-+]?\d{1,3}(?:,\d{3})*(?:\.\d+)?")

RANGE = {
    "mishandled_per_1000": (0.0, 20.0),
    "on_time_percent":     (45.0, 100.0),
    "cancel_percent":      (0.0, 20.0),
}

#Clean PDF text, convert to normalized numbers or date info
def norm(s: Any) -> str:
    if isinstance(s, bytes):
        try: s = s.decode("utf-8", "ignore")
        except Exception: s = str(s)
    return re.sub(r"\s+", " ", str(s) if s is not None else "").strip()

def decomma(s: str) -> str:
    return s.replace(",", "")

def parse_float(s: str) -> Optional[float]:
    s = norm(s)
    m = NUM_RE.search(s)
    if not m: return None
    try: return float(decomma(m.group(0)))
    except Exception: return None

def to_percent(s: str) -> Optional[float]:
    s = norm(s)
    mp = PCT_RE.search(s)
    if mp:
        try: return float(mp.group(1))
        except Exception: return None
    v = parse_float(s)
    if v is not None and 0 <= v <= 100:
        return v
    return None

def to_rate(s: str) -> Optional[float]:
    v = parse_float(s)
    if v is None: return None
    return v if 0 <= v <= 1000 else None

def detect_month_year_from_filename(p: Path) -> Tuple[Optional[int], Optional[int]]:
    m = re.search(r"(\d{4})[-_/](\d{2})", str(p))
    if m:
        return int(m.group(1)), int(m.group(2))
    # Best effort; many files won't have explicit month
    return None, None

#Groups PDF words into lines while preserving positions for column/metric detection
@dataclass
class WordBox:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float

def iter_page_words(page) -> List[WordBox]:
    ws = page.extract_words(use_text_flow=True)
    out: List[WordBox] = []
    for w in ws:
        t = norm(w.get("text", ""))
        if not t: continue
        out.append(WordBox(t, w["x0"], w["x1"], w["top"], w["bottom"]))
    return out

def group_lines(words: List[WordBox], y_tol: float = 3.5) -> List[Tuple[float, List[WordBox]]]:
    if not words: return []
    words = sorted(words, key=lambda w: (w.top, w.x0))
    lines: List[List[WordBox]] = []
    cur = [words[0]]
    for w in words[1:]:
        if abs(w.top - cur[-1].top) <= y_tol:
            cur.append(w)
        else:
            lines.append(cur); cur = [w]
    lines.append(cur)
    out: List[Tuple[float, List[WordBox]]] = []
    for line in lines:
        y = float(np.mean([w.top for w in line]))
        out.append((y, line))
    return out

#Identifies true airline names from PDF text and normalizes it
LEFT_NAME_BAND_MAX_X = 260.0  # names tend to be left; tune if needed

def is_negative_text(text: str) -> bool:
    low = text.lower()
    return any(neg in low for neg in NEGATIVE_LEX)

def airline_from_line(ws: List[WordBox]) -> Optional[str]:
    """
    Accept only clear carriers:
      - appears in the left name band
      - has airline tokens ('Airlines','Airways','Air Lines') OR matches a known/short alias
      - rejects governmental/section terms
    """
    if not ws: return None
    left_ws = [w for w in ws if (w.x0 + w.x1)/2.0 <= LEFT_NAME_BAND_MAX_X] or ws
    text = norm(" ".join(w.text for w in left_ws))
    if not text or is_negative_text(text):
        return None

    low = text.lower()
    # direct alias/canon match
    for alias, canon in ALIAS_TO_CANON.items():
        if alias in low:
            return canon
    # short aliases like "Envoy", "PSA", "Delta"
    for short, canon in SHORT_ALIASES.items():
        if re.search(rf"\b{re.escape(short)}\b", low):
            return canon
    # must include a carrier token to accept (prevents 'Office of Airline…')
    if not any(tok in low for tok in CANON_TOKENS):
        return None
    # keep readable if not in alias map (rare)
    return text

def canonicalize_airline(name: str) -> str:
    s = norm(name)
    low = s.lower()
    for alias, canon in ALIAS_TO_CANON.items():
        if alias in low:
            return canon
    for short, canon in SHORT_ALIASES.items():
        if re.search(rf"\b{re.escape(short)}\b", low):
            return canon
    return s

#Locate metric columns (by x-position) in PDF table and extracts correct numeric values
def nearest_percent_column(lines: List[Tuple[float, List[WordBox]]], header_pat: re.Pattern) -> Optional[float]:
    """
    Find the x-position (column) associated with a header like On-Time or Cancellations.
    Strategy: find header line; then look on same/next lines for % values and pick their x-center mode.
    """
    col_xs: List[float] = []
    idxs = []
    for i, (_, ws) in enumerate(lines):
        txt = norm(" ".join(w.text for w in ws))
        if header_pat.search(txt):
            idxs.append(i)
    for i in idxs:
        for j in range(i, min(i+6, len(lines))):
            _, ws = lines[j]
            for w in ws:
                v = to_percent(w.text)
                if v is not None:
                    col_xs.append((w.x0 + w.x1)/2.0)
    if not col_xs:
        return None
    xs = sorted(col_xs)
    bin_w = 24.0
    buckets: Dict[int, int] = {}
    for x in xs:
        b = int(x // bin_w)
        buckets[b] = buckets.get(b, 0) + 1
    best_b = max(buckets.items(), key=lambda kv: kv[1])[0]
    return (best_b + 0.5) * bin_w

def nearest_rate_column(lines: List[Tuple[float, List[WordBox]]], header_pat: re.Pattern) -> Optional[float]:
    """
    Find x-position of mishandled rate column near the baggage header.
    """
    col_xs: List[float] = []
    idxs = []
    for i, (_, ws) in enumerate(lines):
        txt = norm(" ".join(w.text for w in ws))
        if header_pat.search(txt):
            idxs.append(i)
    for i in idxs:
        for j in range(i, min(i+6, len(lines))):
            _, ws = lines[j]
            for w in ws:
                if "%" in w.text:
                    continue
                v = to_rate(w.text)
                if v is not None and RANGE["mishandled_per_1000"][0] <= v <= RANGE["mishandled_per_1000"][1]:
                    col_xs.append((w.x0 + w.x1)/2.0)
    if not col_xs:
        return None
    xs = sorted(col_xs)
    bin_w = 24.0
    buckets: Dict[int, int] = {}
    for x in xs:
        b = int(x // bin_w)
        buckets[b] = buckets.get(b, 0) + 1
    best_b = max(buckets.items(), key=lambda kv: kv[1])[0]
    return (best_b + 0.5) * bin_w

def value_at_column(ws: List[WordBox], col_x: float, percent: bool, tol: float = 42.0) -> Optional[float]:
    cands: List[Tuple[float, float]] = []
    for w in ws:
        v = to_percent(w.text) if percent else to_rate(w.text)
        if v is None:
            continue
        x = (w.x0 + w.x1)/2.0
        dx = abs(x - col_x)
        if dx <= tol:
            cands.append((dx, v))
    if not cands:
        return None
    return min(cands, key=lambda t: t[0])[1]

#Core PDF parsing and consolidation logic
def parse_pdf(pdf_path: Path, debug: bool=False) -> Tuple[List[Dict], pd.DataFrame]:
    rows: List[Dict] = []
    dbg_recs: List[Dict] = []
    year, month = detect_month_year_from_filename(pdf_path)

    with pdfplumber.open(str(pdf_path)) as pdf:
        for pi, page in enumerate(pdf.pages, start=1):
            words = iter_page_words(page)
            if not words:
                continue
            lines = group_lines(words)
            # Find columns once per page
            ontime_x  = nearest_percent_column(lines, HDR_ON_TIME)
            cancel_x  = nearest_percent_column(lines, HDR_CANCEL)
            bagrate_x = nearest_rate_column(lines, HDR_BAG)

            if debug:
                print(f"    [debug] p{pi}: ontime_x={ontime_x} cancel_x={cancel_x} bagrate_x={bagrate_x}")

            # per-page dedupe map
            page_map: Dict[Tuple[str,str], float] = {}

            for y, ws in lines:
                # airline (strict)
                airline = airline_from_line(ws)
                if not airline:
                    continue
                full_text = norm(" ".join(w.text for w in ws))

                # pull values from columns if present
                if ontime_x is not None:
                    v = value_at_column(ws, ontime_x, percent=True)
                    if v is not None and RANGE["on_time_percent"][0] <= v <= RANGE["on_time_percent"][1]:
                        page_map[(airline, "on_time_percent")] = v
                        if debug:
                            dbg_recs.append({"pdf": pdf_path.name, "page": pi, "airline": airline,
                                             "metric": "on_time_percent", "value": v, "line": full_text[:240]})

                if cancel_x is not None:
                    v = value_at_column(ws, cancel_x, percent=True)
                    if v is not None and RANGE["cancel_percent"][0] <= v <= RANGE["cancel_percent"][1]:
                        page_map[(airline, "cancel_percent")] = v
                        if debug:
                            dbg_recs.append({"pdf": pdf_path.name, "page": pi, "airline": airline,
                                             "metric": "cancel_percent", "value": v, "line": full_text[:240]})

                if bagrate_x is not None:
                    v = value_at_column(ws, bagrate_x, percent=False)
                    if v is not None and RANGE["mishandled_per_1000"][0] <= v <= RANGE["mishandled_per_1000"][1]:
                        page_map[(airline, "mishandled_per_1000")] = v
                        if debug:
                            dbg_recs.append({"pdf": pdf_path.name, "page": pi, "airline": airline,
                                             "metric": "mishandled_per_1000", "value": v, "line": full_text[:240]})

            # Emit page rows
            for (air, metric), val in page_map.items():
                rows.append({
                    "pdf": pdf_path.name, "page": pi, "airline": air,
                    "year": year, "month": month, "metric": metric, "value": float(val)
                })

    # Merge across pages with canonicalized names (replaces simple drop_duplicates)
    if rows:
        rows = merge_rows_across_pages(rows)

    return rows, pd.DataFrame(dbg_recs)

def merge_rows_across_pages(rows: List[dict]) -> List[dict]:
    """
    Consolidate multiple page hits into a single record per (pdf, airline, metric),
    with name canonicalization. Then return one row per (pdf, airline, metric).
    """
    if not rows:
        return []

    df = pd.DataFrame(rows).copy()

    # Canonicalize names FIRST
    df["airline"] = df["airline"].map(canonicalize_airline)

    # Sort so the last occurrence per (pdf, airline, metric) wins
    df.sort_values(["pdf","airline","metric","page"], inplace=True)
    df = df.drop_duplicates(["pdf","airline","metric"], keep="last")

    return df.to_dict("records")

#(Re)creates cleaned airline metrics dataset from parsed PDFs
def rebuild_dataset(debug: bool=False) -> Tuple[pd.DataFrame, pd.DataFrame]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if debug: DEBUG_DIR.mkdir(parents=True, exist_ok=True)

    pdfs = sorted(DOWNLOAD_DIR.glob("*.pdf"))
    if not pdfs:
        print(f"[ERR] No PDFs in {DOWNLOAD_DIR}. Run your Selenium downloader first.", file=sys.stderr)
        sys.exit(2)

    all_rows: List[Dict] = []
    seen = set()

    for p in pdfs:
        try:
            print(f"[PARSE] {p.name} …", end="", flush=True)
            rows, dbg = parse_pdf(p, debug=debug)
            print(f" {len(rows)} rows")
            all_rows.extend(rows)
            for r in rows:
                seen.add(r["airline"])
            if debug and not dbg.empty:
                dbg.to_csv(DEBUG_DIR / f"{p.stem}.debug.csv", index=False)
        except Exception as e:
            print(f" error: {e}")

    if not all_rows:
        print("[ERR] 0 rows extracted from all PDFs.", file=sys.stderr)
        sys.exit(2)

    df = pd.DataFrame(all_rows)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    for col in ("year", "month"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    df = df.dropna(subset=["value"])

    df[["airline","year","month","metric","value"]].to_csv(METRICS_CSV, index=False)
    pd.DataFrame({"airline": sorted(seen)}).to_csv(ALIASES_CSV, index=False)
    return df, pd.DataFrame({"airline": sorted(seen)})

def load_dataset() -> Tuple[pd.DataFrame, pd.DataFrame]:
    if not METRICS_CSV.exists():
        return rebuild_dataset()
    return pd.read_csv(METRICS_CSV), pd.read_csv(ALIASES_CSV)

#Transforms metrics into scoring system (Notoriety Score) and provides user-friendly lookup and summaries
"""
Compute Notoriety Score with weights:
  cancel 50% > mishandled 35% > on-time 15%
Scoring scale:
  - Around 50 = average airline performance
  - Higher than 50 = worse than average
  - Lower than 50 = better than average
"""
def notoriety_scores(df: pd.DataFrame,
                     weights: Dict[str, float] = None) -> pd.DataFrame:
    """
    Compute Notoriety Score with weights:
      cancel 50% > mishandled 35% > on-time 15%
    Returns a tidy, formatted DataFrame:
      [airline, mishandled_per_1000, on_time_percent, cancel_percent, NotorietyScore]
    """
    if weights is None:
        weights = {"mishandled_per_1000": 0.35, "on_time_percent": 0.15, "cancel_percent": 0.50}

    df = df.copy()
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["value"])

    pivot = df.pivot_table(index=["airline", "metric"], values="value", aggfunc="mean").reset_index()
    wide = pivot.pivot(index="airline", columns="metric", values="value")

    # Weighted Z-score combo (invert on_time so higher=worst across the board)
    zparts = []
    for metric, w in weights.items():
        if metric not in wide.columns:
            continue
        series = pd.to_numeric(wide[metric], errors="coerce")
        base = (100.0 - series) if metric == "on_time_percent" else series
        if base.dropna().empty:
            continue
        mu = float(base.mean(skipna=True))
        sd = float(base.std(ddof=0, skipna=True)) or 1.0
        zparts.append(w * ((base - mu) / sd).fillna(0.0))

    if not zparts:
        raise RuntimeError("No usable metrics to compute scores.")

    score = 50.0 + 10.0 * sum(zparts)
    wide["NotorietyScore"] = score.clip(0, 100)

    # ---------- Presentation formatting ----------
    if "mishandled_per_1000" in wide.columns:
        wide["mishandled_per_1000"] = pd.to_numeric(wide["mishandled_per_1000"], errors="coerce").round(0).astype("Int64")
    if "on_time_percent" in wide.columns:
        wide["on_time_percent"] = pd.to_numeric(wide["on_time_percent"], errors="coerce").round(2)
    if "cancel_percent" in wide.columns:
        wide["cancel_percent"] = pd.to_numeric(wide["cancel_percent"], errors="coerce").round(2)
    wide["NotorietyScore"] = pd.to_numeric(wide["NotorietyScore"], errors="coerce").round(2)

    wide = wide.reset_index()
    out_cols = ["airline", "mishandled_per_1000", "on_time_percent",
                "cancel_percent", "NotorietyScore"]
    for c in out_cols:
        if c not in wide.columns:
            wide[c] = np.nan
    return wide[out_cols].sort_values("NotorietyScore", ascending=False)

def filter_out_regionals(scores: pd.DataFrame) -> pd.DataFrame:
    """Hide regionals from leaderboards / default views."""
    return scores[~scores["airline"].isin(REGIONALS)].reset_index(drop=True)

# -------------------- Lookup helpers --------------------
def find_airline_name(name: str, ents: pd.DataFrame) -> Optional[str]:
    name_l = str(name).lower().strip()
    for a in ents["airline"]:
        al = str(a).lower()
        if name_l == al or name_l in al or al in name_l:
            return str(a)
    return ALIAS_TO_CANON.get(name_l, None) or SHORT_ALIASES.get(name_l, None)

def describe_airline(target: str, scores: pd.DataFrame) -> str:
    row = scores[scores["airline"].str.lower() == target.lower()]
    if row.empty:
        return f"Sorry, I don’t have metrics for “{target}”."
    r = row.iloc[0]
    def fmt(x, pat): return (pat.format(x) if pd.notna(x) else "n/a")
    return "\n".join([
        f"{target} — Notoriety Score: {fmt(r['NotorietyScore'], '{:.2f}')}",
        f"  • Mishandled baggage (per 1,000): {fmt(r['mishandled_per_1000'], '{:.0f}')}",
        f"  • On-time arrivals: {fmt(r['on_time_percent'], '{:.2f}%')}",
        f"  • Cancellations: {fmt(r['cancel_percent'], '{:.2f}%')}",
        "",
        "Interpretation: higher Notoriety Score indicates comparatively worse performance.",
    ])

#Makes scraper usable from terminal
def main():
    ap = argparse.ArgumentParser(description="ATCR analytics — canonical merge + weighted Notoriety Score")
    ap.add_argument("--rebuild", action="store_true", help="parse PDFs in data/downloads/ and rebuild dataset")
    ap.add_argument("--airline", type=str, help="airline to query (e.g., 'Delta' or 'PSA')")
    ap.add_argument("--top", type=int, default=0, help="show top N worst Notoriety scores (regionals hidden)")
    ap.add_argument("--debug", action="store_true", help="write per-PDF debug CSVs")
    args = ap.parse_args()

    # Load or rebuild raw metric dataset (includes regionals)
    if args.rebuild:
        print("Rebuilding dataset from PDFs…")
        df, ents = rebuild_dataset(debug=args.debug)
    else:
        df, ents = load_dataset()

    # Compute scores for ALL airlines (incl. regionals)
    full_scores = notoriety_scores(df)

    # Explicit airline lookup (will show regionals if asked)
    if args.airline:
        # Show using the full set so regionals are visible
        canon = find_airline_name(args.airline, ents) or args.airline
        print(describe_airline(canon, full_scores))
        return

    # Leaderboards / default output: regionals hidden
    public_scores = filter_out_regionals(full_scores)

    if args.top and args.top > 0:
        print(public_scores.head(args.top).to_string(index=False))
        return

    print(public_scores.head(10).to_string(index=False))

if __name__ == "__main__":
    main()