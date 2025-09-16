Overview

This project used generative AI tools (mainly ChatGPT) to accelerate development. AI was employed for coding assistance, documentation drafting, and brainstorming, but critical logic, validation, and final decisions were performed by humans.

⸻

Areas Where AI Was Used

1. Code Assistance
	•	Helped draft Python scripts for:
	•	Selenium scraping (fetch_pdfs.py).
	•	PDF parsing with pdfplumber (scraper.py).
	•	Data aggregation and scoring logic.
	•	AI suggested fallback strategies (e.g., handling parsing failures gracefully, using canonical airline names).
	•	Human developers reviewed, modified, and tested all code to ensure functionality.

2. Documentation Drafting
	•	Generated first drafts of:
	•	README.md (executive summary, setup, deployment instructions).
	•	ETHICS.md (legal/privacy analysis, FOIA explanation, ethical framework).
	•	BUSINESS_CASE.md (market research, pricing strategies).
	•	ARCHITECTURE.md (technical design decisions and diagrams).
	•	Drafts were then refined for accuracy, tone, and clarity.

3. Brainstorming & Research Support
	•	AI was used to:
	•	Compare competitor pricing models (FlightStats, Cirium, OAG).
	•	Suggest alternative pricing structures (tiered, API-based, sponsor-funded).
	•	Identify relevant legal frameworks (CFAA, FOIA, 17 U.S.C. § 105).
	•	Propose system diagram structures (Mermaid diagrams).

⸻

Areas Where AI Was Not Used
	•	Data Collection: Selenium and pdfplumber directly accessed DOT reports without AI intervention.
	•	Parsing Results: All parsing outputs were validated and debugged manually. AI did not “read” or interpret PDFs directly.
	•	Final Business/Legal Judgments: Human review ensured citations and claims were correct and contextually accurate.
	•	Ethical/Strategic Decisions: Final calls on ethical framework, pricing, and scope were made by humans.

⸻

Rationale for AI Use
	1.	Efficiency: AI accelerated boilerplate coding and documentation.
	2.	Idea Generation: AI provided multiple solution approaches quickly (e.g., handling missing PDF data, scoring algorithms).

⸻

Risks and Mitigations
	•	Risk: Over-reliance on AI code → Mitigation: All code tested, debugged, and reviewed by humans.
	•	Risk: Inaccurate legal/market claims → Mitigation: Verified against official DOT data, legal texts, and competitor sites.
	•	Risk: Lack of originality → Mitigation: AI outputs were treated as drafts; substantial modifications were made by the project team.

⸻

Conclusion

AI played a supporting role in this project by providing code scaffolding, documentation drafts, and market research prompts, but the critical engineering, validation, and ethical reasoning were human-led. The result is a project that balances AI-driven acceleration with human oversight and accountability.
