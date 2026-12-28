# Workflow contracts

Use each row independently. Parentheses denote optional inputs. All steps are local unless discovery is named. Resolve missing essentials from context first. Use the cited references only for selected stages. Check source support before returning the stated output.

| Intent | Inputs | Procedure, completion and fallback |
|---|---|---|
| QUICK_MATCH | CV, ad (rights) | [Score](scoring-rules.md), check blockers, give one proof, gap and action. No Python means no numeric score. |
| DEEP_MATCH | CV, ad (preferences) | Same scorer, inspect every row, coverage and weights. Report verified gaps and strategy. Defer conflicting criteria. |
| CV_REVIEW | CV (target) | [Audit](cv-analysis.md), prioritise issues, show supported edits. Request selectable text if unreadable. |
| JOB_ANALYSIS | Ad (market) | [Extract](job-requirements.md) explicit criteria and unknowns. Quote ambiguous wording. No candidate assessment. |
| JOB_DISCOVERY | Target (region, filters, cap) | [Discover](discovery.md), deduplicate and verify. Return linked results or labelled search plan. |
| MULTI_JOB_COMPARISON | One CV, multiple ads (priorities) | Rank via scorer. Explain tiers and ties with citations. With one role offer a single assessment. |
| SKILL_GAP_ANALYSIS | Inventory, goal (hours) | [Triage](skill-gap-analysis.md), distinguish evidence checks from training, provide a test. Without ad label benchmarks provisional. |
| CV_TAILORING | CV, target (mode) | Map requirements to verified edits. Without target offer general review. |
| COVER_LETTER | Ad, facts (format, recipient) | [Draft](cover-letter-guidelines.md) and check claims against ledger. Request an example if unsupported. |
| INTERVIEW_PREPARATION | Role (ad, CV, stage) | [Prepare](interview-preparation.md) relevant questions, assessment aims and answer structures. No CV means no personal examples. |
| MOCK_INTERVIEW | Role (stage, language) | Ask, wait, evaluate and adapt. Never answer on the user's behalf. End with drills. |
| CAREER_ROADMAP | Goal, baseline (hours, horizon) | Plan gap-specific deliverables and tests. State assumed capacity and reduce infeasible scope. |
| COMPANY_RESEARCH | Employer (domain, role) | [Research](discovery.md) official then independent sources. Resolve namesakes first. If offline use supplied facts only. |
| COMPLETE_APPLICATION | Selected job, candidate facts (format) | Check constraints, tailor CV, draft requested materials, attach fact ledger and review checklist. Flag blockers. Never submit. |
| JOB_SEARCH_AND_RANK | Target, CV (filters, limits) | Discover, verify, extract, compare once. Deliver a shortlist and blockers. Without results offer search terms. Without CV give unranked leads. |

For “find roles and draft for the best three”, carry verified job IDs forward, shortlist eligible roles, surface unresolved conditions and draft only for suitable choices up to the cap. State any shortfall. Do not rerun search or request the CV again.
