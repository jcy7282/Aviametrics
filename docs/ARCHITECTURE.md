Overview

AviaMetrics transforms DOT Air Travel Consumer Reports (ATCR) PDFs into a structured dataset and a ranked “Notoriety Score” for airlines.
	•	Downloader: fetch_pdfs.py (Selenium)
	•	Analyzer: scraper.py (pdfplumber + pandas)
	•	Outputs: data/aqi/airline_metrics.csv, data/aqi/airline_entities.csv, CLI reports

flowchart TD
    A[DOT ATCR Web Pages] -->|Selenium| B[fetch_pdfs.py]
    B -->|PDF files| C[data/downloads/]

    C -->|pdfplumber| D[scraper.py]
    D --> E[Airline name detection<br/>+ Column discovery]
    E --> F[Canonicalize & Merge rows]
    F --> G[Persist CSVs<br/>airline_metrics.csv, airline_entities.csv]
    G --> H[Aggregate by airline/metric]
    H --> I[Weighted Z-scores → Notoriety Score]
    I --> J[CLI Output<br/>Top-N (mainline by default)<br/>Airline detail]

Key Technical Design Decisions

1) Browser Automation vs. HTTP-only
	•	Decision: Use Selenium (Chrome) in fetch_pdfs.py.
	•	Why: DOT site search and link depth vary; Selenium reliably renders dynamic pages and follows nested links to the PDFs.
	•	Trade-off: Heavier than HTTP scraping, but fewer brittle selectors and fewer misses when layouts change.
	•	Operational note: Headless by default; a non-headless mode is available for debugging.

2) PDF Parser Choice
	•	Decision: Use pdfplumber for text/word-box extraction (not image OCR).
	•	Why: ATCR tables are text-based in most months; word positions let us infer table columns even when grid lines are absent.
	•	Alternatives considered:
	•	Camelot/Tabula: Good for explicit table borders; brittle on ATCR variations.
	•	OCR (Tesseract): Unnecessary and noisy; slower and error-prone for text PDFs.

3) Column Discovery via Headers
	•	Decision: Detect columns per page by locating header text (e.g., “On-Time…”, “Cancellations”, “Mishandled Baggage”), then computing the modal x-center of nearby numeric values.
	•	Why: ATCR layouts vary by month; per-page discovery is more robust than fixed column indices.
	•	Consequence: Slight layout drift can still cause misses; code uses tolerances and plausibility ranges.

4) Strict Airline Detection
	•	Decision: Recognize airline names from the left name band and require airline tokens (“Airlines”, “Airways”, “Air Lines”) or known aliases. Filter out negatives such as “Office of…”, “Total”, “All carriers”.
	•	Why: Prevents false positives from headers and footers; reduces “Office of Airline…” errors.
	•	Consequence: Some edge cases (short names without tokens) are handled via a curated alias list.

5) Canonical Names & Merging
	•	Decision: Map aliases (e.g., “JetBlue”, “Jet Blue”) to a canonical name and merge across pages so one (pdf, airline, metric) survives.
	•	Why: Eliminates duplicate/partial rows; produces stable entities for aggregation.
	•	Consequence: Canon map must be maintained as new airlines/aliases appear.

6) Metrics & Ranges
	•	Decision: Extract three metrics:
	•	mishandled_per_1000 (range guard: 0–20)
	•	on_time_percent (45–100)
	•	cancel_percent (0–20)
	•	Why: These are the most consistently reported and comparable across months.
	•	Consequence: Out-of-range values are discarded; some rows may stay NaN if a metric is absent.

7) Aggregation & Scoring
	•	Decision: Aggregate by mean per airline/metric across parsed PDFs; compute Notoriety Score via weighted Z-scores:
	•	Weights: Cancel 50% > Mishandled 35% > On-time 15%
	•	On-time is inverted (100 − on_time) so higher means worse.
	•	Score = 50 + 10 * Σ(weight * z); clipped to [0,100]; 50 ≈ average.
	•	Why: Z-scores normalize for scale and spread; weights reflect perceived customer impact.
	•	Consequence: Missing metrics reduce information for that airline but do not crash the scoring.

8) Regional Carriers Policy
	•	Decision: Keep regionals (PSA, Envoy, Republic, etc.) in the dataset for explicit queries, but exclude them from default Top-N lists.
	•	Why: Most consumers book by mainline brand; regionals confuse comparisons.
	•	Consequence: Pass --include-regionals to show them in lists.

9) Data Schema (long-form)
	•	Decision: Store parsed results in long-form CSV with columns:
	•	airline (canonical), year?, month?, metric, value
	•	Why: Long-form is simple for appends and pivoting; resilient to adding new metrics later.

10) File Layout & Idempotency
	•	Decision:
	•	PDFs → data/downloads/
	•	Outputs → data/aqi/ (airline_metrics.csv, airline_entities.csv, optional debug/*.csv)
	•	Why: Clear separation of inputs/outputs; re-running is idempotent (rebuild overwrites outputs, PDFs cached).

11) CLI & Config
	•	Decision: Use argparse flags:
	•	Downloader: site navigation options (headless, waits)
	•	Analyzer: --rebuild, --airline, --top, --include-regionals, --debug
	•	Why: Reproducible runs; easy automation.

12) Error Handling & Validation
	•	Decision: Fail soft:
	•	Skip unreadable PDFs; log counts (“0 rows”) and continue.
	•	Validate numeric ranges; drop implausible cells.
	•	Optional debug CSVs with (pdf, page, airline, metric, value, sample line).
	•	Why: Monthly pipeline should not fail due to one malformed file.

13) Performance & Caching
	•	Decision:
	•	Selenium fetches PDFs once; subsequent runs reuse local files.
	•	pdfplumber parses word boxes (fast) rather than full OCR (slow).
	•	Observed (hardware/network dependent):
	•	Scraping: ~2–3 PDFs/minute
	•	Parsing: ~50–100 pages/minute
	•	Consequence: Throughput is sufficient for monthly refresh; can parallelize parsing later if needed.

14) Security & Compliance
	•	Decision: Scrape public DOT pages only; no authentication; reasonable rate limits; local storage only.
	•	Why: Aligns with ethics & legal analysis (see ETHICS.md).
	•	Consequence: If DOT offers an API/bulk download, switch to that.

15) Extensibility
	•	Add metrics: implement a new header regex + range and let the pipeline emit new metric values.
	•	New outputs: CSVs are pivot-friendly; easy to add an API server or dashboard layer.
	•	Internationalization: Canonical map can grow for non-U.S. carriers if needed.

⸻

Data Flow & Types
	1.	Parse stage rows
(pdf, page, airline_raw, metric, value_float, year?, month?)
	2.	Canonicalization
airline = canonicalize(airline_raw)
	3.	Merge (pdf, airline, metric) → last page occurrence wins
	4.	Persist → airline_metrics.csv (long-form), airline_entities.csv (unique airlines)
	5.	Aggregate → mean per (airline, metric)
	6.	Score → weighted Z-scores; format for CLI:
	•	mishandled_per_1000 → integer
	•	percentages & score → 2 decimals

⸻

Alternatives Considered (and why not)
	•	Tabula/Camelot only: Good with grid lines; ATCR often omits them → fragile.
	•	OCR pipeline: Unneeded; text-based PDFs parse cleaner/faster with pdfplumber.
	•	HTTP-only scraper: Works until site search/JS rendering changes; Selenium is more robust to presentation changes.
	•	Wide-table storage: Less flexible than long-form for evolving metrics.

⸻

Known Limitations
	•	Some months place metrics in unusual layouts → occasional NaN.
	•	Regional carriers sometimes lack % tables → NaN by design.
	•	Year/month inference from filenames is best-effort; not all DOT filenames encode dates.
	•	Canonical map requires upkeep as DOT naming varies.

⸻

Testing Strategy
	•	Unit-ish checks:
	•	Header detection on representative pages
	•	Airline detection against known strings (positive/negative)
	•	Range validation on synthetic numbers
	•	Golden files: Keep a curated set of PDFs to regression-test parsing.
	•	Debug artifacts: Inspect data/aqi/debug/*.csv on rebuild.

⸻

Operations & Runbook
	•	Monthly cadence:
	1.	python fetch_pdfs.py
	2.	python scraper.py --rebuild
	•	Investigating misses:
	•	Check terminal counts per PDF
	•	Open corresponding debug CSV to see captured lines
	•	Adjust header regex/tolerances if a new layout appears
	•	Backup: Archive data/downloads/ and data/aqi/ monthly.

⸻

Future Work
	•	Add a light API or dashboard serving the CSVs.
	•	Parallelize parsing (per-PDF worker pool).
	•	Expand canonical map automatically via fuzzy matching + review.
	•	Provide airport/route-level slices if DOT data supports it.
	•	Offer annual-first enterprise packaging and report generation.

⸻

Contact / Ownership
	•	Downloader ownership: fetch_pdfs.py maintainer
	•	Analyzer ownership: scraper.py maintainer
	•	Data contract: airline_metrics.csv (long-form), versioned by schema changes