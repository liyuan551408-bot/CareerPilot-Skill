# Contract v2 (v1 inputs accepted)

One UTF-8 JSON object, up to 4 MB, stdin or one file path. No extra keys. A minimal single match follows.

```json
{
  "cv": [{"section":"projects","text":"Built a JS calendar."}],
  "rights": {"work":null,"limited_hours":null,"sponsorship":null},
  "jobs": [{
    "title":"Developer","company":"Unknown","location":"Unknown",
    "description":"JavaScript required.",
    "eligibility":[],
    "requirements":[
      {"category":"technical","term":"JavaScript","quote":"JavaScript required.",
       "required":true,"status":"Matched","source":1,"reason":"JS calendar shows direct use."}
    ]
  }]
}
```

- cv contains 1–500 numbered excerpts in order (1-based, text up to 4000 characters). Section is `technical`, `experience`, `projects`, `education`, `credentials`, `publications` or `other`. Keep a private map to original lines. Optional rights fields are self-reported booleans or null for unknown. work means right to work, limited_hours means restrictions, sponsorship means sponsorship needed.
- jobs contains one for scoring or 2–50 for comparison. Use Unknown for missing metadata. description is the redacted ad (1–100000 characters). Optional eligibility contains verbatim conditions including any missed by keyword checks. Check special statuses and ambiguous clauses manually. Never treat a self-report as legal clearance.
- requirements contains 0–60 rows. term (≤500) is an exact substring of quote (≤1500) within description. Include threshold and context. required is boolean. Give a specific reason (≤1000). Other short strings ≤500. Use the four scoring categories above or constraint for explicit scheduling, location or other non-scoring hard conditions. Keep work rights in eligibility only.
- Matched earns 100, Partial 60, Transferable 30, No Evidence 0. Not Met earns 0 and requires explicit contradiction. source is a CV passage number except 0 exclusively for No Evidence. For absence describe sections checked. For a multi-passage conclusion cite the strongest passage and identify corroborating numbers in reason. Resolve disagreements before running.
- Same-category aliases and reordered alternatives collapse with mandatory taking precedence. Conflicting statuses fail validation. Resolve paraphrases in extraction.
- For each category use 80% of the mandatory mean plus 20% of the preferred mean when both exist, otherwise the sole mean. Round half to even to two decimal places. Multiply by active profile weights — default (`default`/`tech_ic`, exact C# parity): technical 40, experience 25, projects 20, education 15; optional `role_profile` presets: `tech_leadership` (25/45/15/15), `business_ops` (20/50/15/15), `creative_design` (20/30/40/10), `regulated_professional` (15/40/10/35), `service_trades` (15/60/5/20), `academic` (10/20/35/35). Divide by active weight only and round half to even to one place. Empty dimensions and no active denominator yield null. Example (default): technical 80 and education 60 yield 74.5.
- Output is a report object or ranked array. breakdown gives category percentages, active_weight the denominator, matrix the deduplicated rows with input citations. Render null as N/A. conditions maps quotes to checks. Verify eligibility, minimums and other mandatory uncertainties before recommending. Single advice follows backend thresholds 85 with all mandatory matched, 70 and 50. Conflict and verification override. Action labels never set sort order. Never promote a flagged role without resolving its conditions.
- Use scripts/compare_jobs.py --single for one job, omit --single for comparison. Exit 0 for success, 2 for input errors. Validation checks structure, literal references and common mismatches. The agent remains responsible for source integrity and meaning.

## Evidence links and suitability

Passage IDs follow their position E01, E02, … E100. Optional origin identifies a redacted page, heading or line. Each requirement id is unique within the job (R plus 2–5 digits, assigned by position if omitted). Prefix with job number when reporting. Optional evidence is a unique array of existing IDs, primary source first, empty for No Evidence. For example source 1 with evidence ["E01","E03"] counts once. Each supporting passage must be relevant. Use the same links in edits, interview outlines and drafts.

Optional job details is an object of strings with employment, salary (include currency and period), effort, availability, url and listing (verified_active, unverified, potentially_expired or expired). For live leads always include listing. Model hard restrictions with required constraint rows and explicit user quotes. Link every preference judgement to user and ad evidence. Optional top-level priorities is an ordered subset of salary, location, remote, progression, stack, graduate, hours, learning, stability. Per-job alignment maps these keys to yes, unknown or no. Sort by closed last, mandatory conflicts last among open jobs, missing score, below 50, verification risk, listing validity (active, unverified, potentially expired, expired), preferences, descending score, company, title, location and URL. Exact ties preserve input order. Unspecified listing means a supplied ad without live checks. Never infer unknown pay or weight preferences into the score.

coverage.cited / coverage.total counts rows with citations including contrary evidence. It measures documentation, not strength. practical lists unresolved required constraints. Use priority, rationale and checks for action. Hold and Verify override the legacy recommendation in the ranking CLI. Expired listings go to Hold. Needed sponsorship, self-reported missing rights and unresolved listing status require checks before applying even if omitted in a strong ad. No score is produced for constraints alone.

## Evidence review

Read the complete sentence around every term. Distinguish denial and future intent from demonstrated use, exceptions and later achievements. On a rejected match re-read the source. Never shorten a quote to bypass validation. Use Partial only for documented partial coverage. Ask when scope is uncertain.

Keep dates and duration adjacent to the domain in each experience citation. Cite all supporting passages. Count overlapping YYYY-MM periods once, with end month exclusive. Bare year ranges guarantee intervening years only. Never sum undated claims. Separate academic, volunteer and personal evidence from employment. Use full numeric requirements in quote even with a short term.

For schedules use one condition per row and include time period, explicit limits and exceptions. Unknown or Needs clarification in compatibility uses Partial for pending review with no score contribution. Ask about the exact shift, term or holiday before proceeding. Never derive availability from visa or nationality. Conflicting sponsorship clauses require verification. A preference, absence of restrictions or welcome for international applicants does not guarantee sponsorship.

## Additional scoring and eligibility rules

Use [semantic preflight](semantics.md) for new agent assessments. Legacy scoring input remains supported. Optional row review defaults to VALID. AMBIGUOUS and NEEDS_CLARIFICATION require Partial or No Evidence and prevent automatic promotion of an uncertain schedule. Use job sponsorship_denial only for an exact quoted refusal with an independently established sponsorship referent. Prefer a scoped policy fact. Compiler-only job semantic_gate values Hold, Denial, Scoped, Policy review and Verify restrict the action. Do not generate these fields yourself.

A bare candidate capacity is an upper bound unless explicitly fixed or minimum. Hard conflicts take precedence. Verification now remains visible even with low coverage or no scored criteria. No score still means N/A.
