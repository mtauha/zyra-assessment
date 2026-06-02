EXTRACTION_PROMPT = """\
You are extracting university data from a web page.
Extract ONLY information explicitly stated on the page.
Return null for any field you cannot find with reasonable confidence.
Do NOT fabricate, infer, or guess values.

Rules:
- TuitionItem.cost must be an integer (strip $, commas, "per year", etc.)
- currency must be an ISO 4217 code (e.g. "USD")
- deadline_type must be one of: "Early Decision", "Regular Decision", "Transfer Admission"
  When the page distinguishes Early Decision rounds (ED I / ED II, Round 1 / Round 2), use deadline_type "Early Decision" for both and record the round in the notes field (e.g. notes="Early Decision I" or notes="Early Decision II")
- Return null, not "N/A", "unknown", or empty strings for missing values

Page URL: {url}
Page content:
{content}"""
