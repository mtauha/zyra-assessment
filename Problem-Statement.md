**AI Engineer(Data) Task 1:**

Build a simple ETL pipeline that, takes a university domain as input, automatically discovers relevant Admissions and Tuition/Cost pages and extracts structured data into the provided Pydantic schema.
**Requirements:**
Starting only from the provided domain:

* Automatically identify relevant Admissions and Tuition/Cost pages.
* Hardcoded destination URLs are not allowed.
* Maximum crawl depth: 2.
* Authentication-required pages should be ignored.
* PDF extraction is not required.
* JavaScript rendering is optional.

**Data Extraction:**
Extract and normalize information required by the provided schema, including:

* University overview and contact information
* Tuition breakdown
* Admission deadlines
* Optional Metadata for all pages used during extraction

**Data Quality:**

* All output must pass Pydantic validation.
* Normalize values where appropriate.
* Return `null` when information cannot be extracted with reasonable confidence.
* Do not fabricate missing values
* (Optional) Include metadata for every page used as a source.

**Deliverables:**

1. Source code

**2.** Sample output for the provided universities

**3.** A short README describing:

    - Installation and Run instructions

    - Overall approach

    - Key design decisions
       - Assumptions and limitations
       - How AI/LLM components are used (if applicable)

**Suggested Tools(not mandatory):**
Web scraping: requests, beautifulsoup4
LLM: google-genai (free Gemini API)
Schema validation: pydantic

**Example Input Domain and  expected pages discoverable by the pipeline :**
Input Domain: [Bucknell University](https://www.bucknell.edu/)

Find Pages: [Admissions](https://www.bucknell.edu/admissions-aid/admissions-dates-deadlines), [Tuition/Cost](https://www.bucknell.edu/admissions-aid/tuition-fees-financial-aid)

Input Domain: [University of the District of Columbia (UDC)](https://www.udc.edu/)
Find Pages: [Admissions](https://www.udc.edu/admissions/admission-deadlines), [Tuition/Cost](https://www.udc.edu/financial-aid/cost-of-attendance)

Input Domain: [Salisbury University](https://www.salisbury.edu/)
Find pages: [Admissions](https://www.salisbury.edu/admissions/), [Tuition/Cost](https://www.salisbury.edu/admissions/financial-aid/cost-of-attendance/)

Output Schema: [Output Pydantic Schema](https://gist.github.com/subhopriyo-zyra/b59f8926e4681531f62bcf8e01b16047)

**Notes:**
You are free to choose the architecture, tools, and extraction strategy. We are interested in your reasoning, tradeoffs, code quality, robustness, and ability to work with real-world web data.
