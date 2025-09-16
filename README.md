# Aviametrics Air Travel Consumer Report (ATCR) Scraper & Analyzer

Executive summary: Airline passengers deserve transparency about how carriers perform. The U.S. Department of Transportation (DOT) publishes Air Travel Consumer Reports (ATCR) with data on mishandled baggage, on-time arrivals, and cancellations, but the problem is that these reports are spread across many PDFs, each with different layouts, making it hard to extract insights or compare airlines. Aviametrics is an automated scraper and analyzer that consolidates all of the data from the PDFs from the DOT using Selenium into one dataset, parses performance tables with pdfplumber, normalizes airline names across reports, and generates a an “Airline Notoriety Score” to rank carriers by performance.

Problem statement/motivation: Raw DOT reports are published as separate PDFs, with inconsistent formatting, and no centralized scoring. Automating this process saves hours of manual work, improves transparency, and allows for quick benchmarking of carriers.

Technical Architecture
1.	Acquisition (Selenium)
	•	fetch_pdfs.py opens DOT’s site, follows the 4 target links you specified, and downloads linked PDFs to data/downloads/.
2.	Parsing (pdfplumber)
	•	scraper.py reads each PDF page, extracts positioned text (words with x/y).
	•	It detects the airline name (left-aligned name band; ignores “Office of …”, etc.).
	•	It locates metric columns per page using nearby headers:
	•	On-time % (via “On-Time Arrivals/Performance” headers)
	•	Cancel % (via “Cancel(ed)/Cancellations” headers)
	•	Mishandled per 1,000 (via “Mishandled Baggage” headers)
	•	For each airline line, it picks the nearest number under each detected column, validating ranges:
	•	Mishandled/1,000 → [0, 20]
	•	On-time % → [45, 100]
	•	Cancel % → [0, 20]
	•	Emits long rows:
(pdf, page, airline, year?, month?, metric, value)	
3.	Canonicalization & Merge
	•	Airline names are normalized (e.g., “JetBlue” → “JetBlue Airways”).
	•	If an airline/metric appears on multiple pages, the latest occurrence wins for that PDF.
	•	Output remains long-form and is written to data/aqi/airline_metrics.csv.
  A simple airline list goes to data/aqi/airline_entities.csv.
4.	Aggregation (per airline, across PDFs)
	•	For each (airline, metric), compute the mean of value across all parsed PDFs.
  This yields one number per airline for each metric:
	•	mishandled_per_1000 (mean)
	•	on_time_percent (mean)
	•	cancel_percent (mean)
5.	Scoring (Notoriety Score)
	•	Convert each metric into a Z-score across airlines:
	•	For mishandled & cancel: z = (x - μ) / σ
	•	For on-time: invert first so higher = worse
  z = ((100 - x) - μ) / σ
	•	Combine with weights (your choices):
	•	Cancel = 0.50
	•	Mishandled = 0.35
	•	On-time = 0.15
	•	Map to 0–100 scale with 50 as average:
  Notoriety = 50 + 10 * (0.35*z_bags + 0.15*z_ontime + 0.50*z_cancel)
  (Clipped to [0, 100].)
6.	Presentation & Filtering
	•	Formatting:
	•	Mishandled/1,000 → integer
	•	On-time %, Cancel %, Notoriety → two decimals
	•	Default lists hide regionals (PSA, Envoy, Republic, Piedmont, SkyWest, Horizon, Mesa, Endeavor).
	•	They still exist in the dataset and are queryable explicitly with --airline "<name>".
	•	Add --include-regionals to show them in Top-N lists.

flowchart TD
    A[DOT ATCR Web Pages] -->|Selenium| B[fetch_pdfs.py: Downloader]
    B -->|Save PDFs| C[data/downloads/]
    C -->|pdfplumber| D[scraper.py: Analyzer]
    D -->|Parse tables| E[Canonicalize + Merge]
    E -->|Long-form dataset| F[CSV Outputs<br/>data/aqi/airline_metrics.csv<br/>data/aqi/airline_entities.csv]
    F -->|Aggregate| G[Metric Aggregator<br/>(mean per airline & metric)]
    G -->|Z-scores + Weights| H[Scoring Engine<br/>(Notoriety Score)]
    H -->|Filtering & Formatting| I[CLI Outputs<br/>Top-N Rankings (mainline only)<br/>Airline Queries (all carriers)]

Key components:
	•	Selenium (fetch_pdfs.py): Navigates DOT pages, collects PDFs
	•	pdfplumber (scraper.py): Parses tables (mishandled baggage, on-time, cancellations)
	•	Canonicalizer: Normalizes airline names (e.g., “Delta” → “Delta Air Lines”)
	•	Scoring Engine: Combines metrics into a weighted Notoriety Score
	•	CLI Interface: Query specific airlines or generate Top-N rankings

  Notoriety Score:
  The score is a weighted index where higher = worse performance:
	•	Cancellations (50%) — most disruptive
	•	Mishandled baggage (35%) — significant but secondary
	•	On-time arrivals (15%) — least weighted
  Scores are normalized (average = 50). Airlines above 50 perform worse than peers; below 50 perform better. So, in short,
  	•	50 = average airline performance across all metrics.
	•	Scores > 50 → Worse than average (more cancellations, more mishandled baggage, or poorer on-time performance).
	•	Scores < 50 → Better than average.

  Performance metrics:
  •	Scraping speed: ~2–3 PDFs/minute with Selenium (network-dependent)
	•	Parsing speed: ~50–100 pages/minute with pdfplumber
	•	Parsing accuracy: ~90%+ for mainline carriers (some regionals vary due to layout inconsistencies)
	•	Error rate: Non-critical parsing errors logged, PDFs skipped gracefully

Set Up and Deployment:
Requirements
	•	Python 3.9+
	•	Google Chrome + chromedriver (auto-installed via webdriver-manager)
Install dependencies
	•	pip install selenium webdriver-manager httpx pandas pdfplumber numpy python-dateutil

Run pipeline:
	1.	Fetch PDFs from DOT
    •	python fetch_pdfs.py
  2.	Rebuild dataset from PDFs
    •	python scraper.py --rebuild
  3.	Query a specific airline
    •	python scraper.py --airline "Delta"
  4.	Show Top 10 (mainline airlines only)
    •	python scraper.py --top 10
  5.	Include regionals in rankings (optional)
    •	python scraper.py --top 10 --include-regionals