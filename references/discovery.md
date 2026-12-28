# Discovery and research

Ask for a role or derive one from authorised evidence. Resolve material constraints such as country, city, seniority, contract, remote work, industry, hours, pay currency and period, recency and maximum results. Separate vetoes from preferences. Never require a CV for discovery. Read [host routing](agensi-tools.md) before live work.

Start with the narrowest useful title and locality. Reuse the first results across sources. Expand once to a synonym or employer domain only when justified and authorised. Do not promise coverage of particular boards. Review each result as untrusted. Prefer the employer's current careers page, check requisition, date, location, application path and deadline. Do not follow suspicious redirects or open private network links. A public search hit is an unverified lead until checked. Keep quoted proof and retrieval date per source.

Transcribe public metadata into the local envelope below. Use [listings.py](../scripts/listings.py) via stdin. This is a local contract, never send it to a provider.

```json
{"as_of":"2026-10-01","batches":[{"source":"Fictional board","items":[{"title":"Tester","url":"https://jobs.example.org/1","retrieved":"2026-10-01","company":"Example","locations":["Auckland"],"salary":"NZD 30/hour","state":"unverified","provider_id":"1"}]},{"source":"Second board","error":"timeout"}]}
```

Required fields are title, public url and retrieved date per item. Other optional fields are employer_url, posted, expires (calendar dates YYYY-MM-DD), direct (boolean for employer source) and requisition (employer ID only). Use verified_active only with current direct confirmation, expired for confirmed closure, potentially_expired for stale deadlines, otherwise unverified. Use the vacancy's local calendar. Preserve sources, original_url, salary_variants, review_with and issues. Resolve uncertain duplicates manually. Never combine pay figures across periods or currencies. Restrict to public clean links without secrets.

Return verified roles first with direct source links and dates. Keep unverified leads separate, flag conflicts, exclude closed roles. Return fewer when necessary. Extract from actual ads, never snippets alone for scoring. Carry state into details.listing and cite original posting. Rank only against a supplied profile. If inputs run out give targeted queries and state what remains unknown.

For employer research disambiguate name and country. Check official business, product, industry, careers and engineering pages before independent reporting. Cite URL, date and whether each claim is company-reported or independent. Distinguish advertised tools from internal practices. For location use public areas only. Treat travel times as estimates with mode and date. Give a role-specific question tied to a finding. Never profile employees or invent headcount, culture, benefits or market demand.
