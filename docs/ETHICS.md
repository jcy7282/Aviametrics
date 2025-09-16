1. Legal Analysis

This project interacts with publicly available information published by the U.S. Department of Transportation (DOT) on its official website: https://www.transportation.gov/.
	•	Legality of scraping government sites:
U.S. federal government works are generally in the public domain (see 17 U.S.C. § 105), which means ATCR reports can be freely accessed and used.
	•	Computer Fraud and Abuse Act (CFAA, 18 U.S.C. § 1030):
Courts have clarified that scraping publicly accessible websites (i.e., those that do not require authentication or bypass access controls) does not, by itself, violate the CFAA. In hiQ Labs v. LinkedIn (9th Cir. 2019), the court held that scraping public data is not “unauthorized access” under the CFAA.
	•	Terms of Service:
While scraping may potentially implicate a site’s terms of service (ToS), the DOT’s reports are explicitly intended for public use and dissemination. This reduces risk of ToS conflict compared to commercial/private sites.

Conclusion: Scraping DOT ATCR PDFs is legally permissible, as they are public-domain government works, no authentication is bypassed, and access is not restricted.

⸻

2. Impact on Website Operations
	•	Load considerations:
Excessive automated requests can degrade performance for other users. To mitigate this:
	•	Requests are throttled (PDFs are fetched once, not continuously).
	•	Users are encouraged to store and reuse local copies (data/downloads/) rather than re-scraping unnecessarily.
	•	Respect for infrastructure:
The scraper targets only relevant ATCR pages and linked PDFs, avoiding unnecessary crawling of unrelated DOT resources.
	•	Fallback options:
If DOT ever provides an official API or bulk download, the scraper should be retired in favor of that method.

⸻

3. Privacy Considerations
	•	Data source:
All scraped data originates from official DOT ATCR reports. These contain aggregated airline performance metrics only.
	•	No personal data:
Reports do not contain passenger-level information, personally identifiable information (PII), or confidential airline data.
	•	Privacy impact:
Since the dataset is limited to airline-level statistics, there are no privacy concerns for individuals.

⸻

4. Ethical Framework

Our team follows four guiding principles:
	1.	Transparency: Data should be presented clearly, with proper context about its source and limitations.
	2.	Non-maleficence: Avoid harming the DOT website (e.g., by rate limiting, caching downloads).
	3.	Accountability: Provide clear documentation of what data is used, how it is processed, and how scores are computed.
	4.	Fairness: Airlines are ranked by a reproducible, weighted scoring system. Users are informed of the methodology and can critique or adjust weights.

⸻

5. Alternative Approaches Considered
	•	Manual download and entry:
Could have avoided scraping entirely, but would be time-consuming, error-prone, and unsustainable for multiple months/years.
	•	FOIA Requests (Freedom of Information Act):
The Freedom of Information Act (5 U.S.C. § 552) allows any person to formally request access to records held by U.S. federal agencies. Under FOIA, the DOT would be legally obligated to search for and provide the requested ATCR reports, unless the records fell under one of nine exemptions (such as national security or trade secrets).
	•	Partnering with DOT for direct dataset access:
The ideal solution if DOT offers a structured API or CSV bulk downloads. In the meantime, scraping is the only way to automate access.
