# Unified Structured Facts, Independent Semantic Review & Coverage Spec

Use the current host in **STANDARD** mode (no external API key, no third-party runtime dependencies). Optional **ENHANCED** adapters (`NLISemanticVerifier`, `ExternalLLMSemanticVerifier`) are advisory only, require explicit consent on public-only snippets, and safely fall back to STANDARD.

## 1. Three-Layer Verification Boundary

Never equate these three distinct properties:
1. **Structure valid**: JSON schema, types, IDs and numeric bounds pass deterministic checks.
2. **Citations grounded**: Every `quote` appears verbatim in the original CV passage or job description, with no prompt injection.
3. **Semantically verified**: An independent review pass (`HostSemanticVerifier` or authorised optional verifier) confirms the claim against the original passage, AND an independent `coverage_reviews` pass confirms no mandatory JD requirements were omitted.

Self-reported extraction certainty (`certainty: "Confirmed"`) is **never** treated as independent verification.

## 2. Unified Structured Fact Model (14 Types)

Send `{"provider":"HostLLM","input":…,"facts":[…],"reviews":[…],"coverage_reviews":{…},"corrections":[…]}` via UTF-8 stdin to [hybrid.py](../scripts/hybrid.py) (`--single` or multi-job comparison) or [semantic.py](../scripts/semantic.py).

Each fact includes `kind`, `job` (1-based), `row` (`R01..` or `null`), `source` (`E01..` or `"ad"`), `quote`, `subject` (`"candidate"`/`"employer"`), `scope`, `polarity` (`"positive"`/`"negative"`/`"unknown"`), `period` (`"all"`/`"semester"`/`"holiday"`/`"past"`/`"present"`/`"future"`/`"unknown"`), `certainty`, `review` (bool), `value` (structured object), plus optional `fact_id` (`F01..`), `location`, `classification`, `relation`.

Supported fact types (plus legacy compatible aliases `SemanticEvidence`, `EligibilityCondition`):
- `RequirementEvidence`: ad criterion (`{"required":true}` + optional `years`/`months` + optional `commercial_only`: bool, default `true`; set `false` when clinical placements, academic research or NGO experience count).
- `SkillClaim`, `ExperienceClaim`: candidate skill/role evidence. When independently confirmed (`relation: "Supported"`, `confirmation_required: false`), reviewed synonyms, action-oriented duties and cross-language (ZH↔EN) matches are accepted while hard false-friend guardrails (`Java`≠`JavaScript`, `React`≠`React Native`, `.NET`≠`.NET Framework`, `C`≠`C++`/`C#`) and section anti-inflation rules (`projects`≠`experience`) remain enforced.
- `EmploymentDuration`: structured intervals (`{"start":"2021-01","end":"2023-07"|"present"|null,"relevant":true,"commercial":true}`) or legacy `{"start","end"}`/`{"months"}`/`{"years"}`. Anchors both ISO and natural international date formats (`Jan 2021 - Jul 2023`, `2021.01 - 2023.07`, `2021年1月 - 2023年7月`, `01/2021`, `15 Jan 2021`). Supports functional CVs where `ExperienceClaim` (`E01`) and `EmploymentDuration` (`E02`) reside in separate `experience` passages. Python (`intervals.py`) computes union of overlaps, enforces `commercial_only` (default `true`), and returns `Unknown` for bare years, incomplete or future dates without inventing endpoints.
- `EducationClaim`, `QualificationClaim`, `CertificationClaim`: structured award (`level`, `discipline`, `status`: `completed`/`in_progress`/`incomplete`/`unknown`, `honours`, `equivalent_accredited`, `meets_requirement`).
- `AvailabilityConstraint`: structured hours (`{"weekly_hours":20,"days_per_week":5,"period":"semester"}` or `{"hours_per_shift":8,"shifts_per_week":5}` or `{"fortnightly_hours":40}` or legacy `{"unit","min","max","count"}`). Python never re-multiplies `weekly_hours` by `days_per_week`; it deterministically multiplies `hours_per_shift * shifts_per_week`.
- `WorkRightsConstraint`, `SponsorshipPolicy` (`{"state","role"}`), `LocationConstraint`, `SalaryConstraint`: structured eligibility & practical constraints.
- `SemanticConflict`, `UncertaintyRecord`: explicit conflict/uncertainty flags (`review: true`, `value: {}`).

## 3. Independent Semantic Review (`SemanticVerifier`)

Every substantive claim (`Matched` or `Not Met`) requires an independent review entry in `reviews`:
```json
{
  "verifier_kind": "HostSemanticVerifier",
  "fact_id": "F02",
  "job": 1,
  "row": "R01",
  "source": "E01",
  "quote": "I watched someone else use SQL.",
  "hypothesis": "The candidate has practical SQL experience.",
  "relation": "Neutral",
  "rationale": "Observation of another person is not personal hands-on use.",
  "uncertainty": "None",
  "confirmation_required": false,
  "suggested_classification": "No Evidence"
}
```
- `relation` must be `Supported`, `Contradicted`, `Neutral` or `Ambiguous`.
- `Ambiguous` requires `confirmation_required: true`.
- `Neutral` (lack of evidence, third-party attribution, hypotheticals) maps to `No Evidence`, **never** `Matched` or `Not Met`.
- `Contradicted` (explicit self-denial or confirmed deficit) maps to `Not Met`.
- Never include numeric probability or score fields in review output.

## 4. Independent Requirement Coverage Review & Bounded Correction

Provide `coverage_reviews["<job_index>"]` from an independent second read of the original JD:
- Fields: `verified` (bool), `reviewer`, `total_requirements` (int or null), `covered_ids`, `omitted_requirements` (`[{quote, category, required, reason}]`), `discrepancies`.
- If `verified` is false or any requirement is omitted, Python sets `final_score_determinable = false`, keeps `assessed_score` for the reviewed subset, sets final `score = null`, and routes to `Verify`. Never present an unconditional full score on incomplete extraction.
- Up to 2 data-level correction passes may be logged in `corrections` (`attempt`: 1..2). If still unresolved after 2 attempts, retain verified facts, flag uncertainty, pause final scoring and ask the user for clarification. Never mutate skill code or tests at runtime.
