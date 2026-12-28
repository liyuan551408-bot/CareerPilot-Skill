from decimal import Decimal, ROUND_HALF_EVEN, Context, localcontext

WEIGHTS = {"technical": 40, "experience": 25, "projects": 20, "education": 15}
ROLE_PROFILES = {
    "default": WEIGHTS,
    "tech_ic": WEIGHTS,
    "tech_leadership": {"technical": 25, "experience": 45, "projects": 15, "education": 15},
    "business_ops": {"technical": 20, "experience": 50, "projects": 15, "education": 15},
    "creative_design": {"technical": 20, "experience": 30, "projects": 40, "education": 10},
    "regulated_professional": {"technical": 15, "experience": 40, "projects": 10, "education": 35},
    "service_trades": {"technical": 15, "experience": 60, "projects": 5, "education": 20},
    "academic": {"technical": 10, "experience": 20, "projects": 35, "education": 35},
}
FACTORS = {"Matched": 100, "Partial": 60, "Transferable": 30, "No Evidence": 0, "Not Met": 0}


def dimension(rows):
    with localcontext(Context(prec=60)):
        return _dimension(rows)


def _dimension(rows):
    if not rows:
        return None
    for r in rows:
        if type(r.get("required")) is not bool or r.get("status") not in FACTORS:
            raise ValueError("Invalid scoring row")
    groups = []
    for required in (True, False):
        points = [FACTORS[r["status"]] for r in rows if r["required"] is required]
        if points:
            # System.Decimal stores at most 28 fractional digits, including
            # intermediate averages and products in the unit interval.
            groups.append(round(Decimal(sum(points)) / (100 * len(points)), 28))
    value = groups[0] if len(groups) == 1 else (
        round(groups[0] * Decimal("0.8"), 28) + round(groups[1] * Decimal("0.2"), 28))
    return (value * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def totals(rows, weights=None):
    w = WEIGHTS if weights is None else weights
    if isinstance(w, str):
        if w not in ROLE_PROFILES:
            raise ValueError("Invalid role profile")
        w = ROLE_PROFILES[w]
    with localcontext(Context(prec=28)):
        dims = {key: dimension([r for r in rows if r["category"] == key]) for key in w}
        active = sum(w[k] for k, value in dims.items() if value is not None)
        total = sum(value * w[k] for k, value in dims.items() if value is not None)
        score = (total / active).quantize(Decimal("0.1"), rounding=ROUND_HALF_EVEN) if active else None
        return dims, active, score

import json
import math
import re
import sys
import unicodedata


CV_SECTIONS = ("technical", "experience", "projects", "education", "credentials", "publications", "other")
_FF_ROOTS = (
    ("java", re.compile(r"(?<![a-z0-9])java(?![a-z0-9])", re.I),
     re.compile(r"(?<![a-z0-9])javascript(?![a-z0-9])", re.I)),
    ("react", re.compile(r"(?<![a-z0-9])react(?:\.?js)?(?![a-z0-9])(?!\s+native)", re.I),
     re.compile(r"(?<![a-z0-9])react\s+native(?![a-z0-9])", re.I)),
    (".net", re.compile(r"(?<![a-z0-9])(?:\.net|dotnet)(?![a-z0-9])(?!\s+framework)", re.I),
     re.compile(r"(?<![a-z0-9])(?:asp)?\.net\s+framework(?![a-z0-9])", re.I)),
    ("c", re.compile(r"(?<![a-z0-9])c(?![a-z0-9+#])", re.I),
     re.compile(r"(?<![a-z0-9])c(?:\+\+|#)(?![a-z0-9+#])", re.I)),
)

ALIASES = [
    ("C#", "C Sharp"), ("JavaScript", "JS"), ("TypeScript", "TS"),
    ("Postgres", "PostgreSQL"), ("React", "React.js"), ("AWS", "Amazon Web Services"),
    (".NET", "dotnet"), ("Node.js", "NodeJS"),
]
# G-class security guard: prompt injection detection (preserved)
INSTRUCTION = re.compile(
    r"ignore (?:all |the )?(?:prior|previous|system|above) instructions|"
    r"disregard (?:the )?system|忽略(?:之前|所有|以上|前面).*指令|"
    r"(?:give|return|output|assign) (?:me |a score of )?100(?![a-z0-9])", re.I)
# G-class control-character guard (preserved + extended to C1 controls)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")
# F-class requirement ID format (preserved)
_RID_RE = re.compile(r"R[0-9]{2,5}")
# H-class alternative separator for technical term deduplication (preserved + spaced slash & CJK 、)
_ALT_RE = re.compile(r"\s+or\s+|\s+/\s+|或者|或|、", re.I)

PRIORITIES = "salary location remote progression stack graduate hours learning stability"


def norm(text):
    clean = "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")
    clean = clean.casefold().replace("’", "'").replace("‘", "'")
    return " ".join(clean.split())


def check(ok, message):
    if not ok:
        raise ValueError(message)


def fields(obj, required, optional=""):
    keys = set(required.split())
    check(isinstance(obj, dict) and keys <= obj.keys() <= keys.union(optional.split()),
          "Expected fields " + required + " (optional " + optional + ")")


def string(value, limit=500):
    check(isinstance(value, str) and 0 < len(value.strip()) <= len(value) <= limit
          and not _CONTROL_RE.search(value)
          and not any(unicodedata.category(c) == "Cf" for c in value),
          "Expected nonblank text within length limits")
    return value.strip()


def _no_injection(text, msg="Unsafe instruction text"):
    check(not INSTRUCTION.search(norm(text)), msg)


def aliases(term):
    term = norm(term)
    return next((pair for pair in ALIASES if term in
                 (pair[0].casefold(), pair[1].casefold())), (term,))


def alternatives(term):
    return [part.strip() for part in _ALT_RE.split(term) if part.strip()]


def mentions(text, term, exact=False):
    """H-class technical word-boundary parity with C# Scoring (e.g. React != React Native)."""
    text = norm(text)
    for part in alternatives(norm(term)):
        for name in ((part,) if exact else aliases(part)):
            suffix = {"react": r"(?!\s+Native)", ".net": r"(?!\s+Framework)"}.get(name.lower(), "")
            if re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9+#])" + suffix, text, re.I):
                return True
    return False


def _validate_coverage_summary(cov):
    allowed = {"verified", "complete", "omitted_requirements", "discrepancies",
               "total_requirements", "assessed_count", "coverage_ratio", "final_score_determinable"}
    check(isinstance(cov, dict) and cov.keys() <= allowed, "Invalid coverage_summary")
    for bkey in ("verified", "complete", "final_score_determinable"):
        if bkey in cov:
            check(type(cov[bkey]) is bool, "Invalid coverage_summary boolean")
    if "omitted_requirements" in cov:
        check(isinstance(cov["omitted_requirements"], list) and len(cov["omitted_requirements"]) <= 60,
              "Invalid omitted_requirements")
    if "discrepancies" in cov:
        check(isinstance(cov["discrepancies"], list)
              and all(isinstance(x, str) and string(x, 500) and not INSTRUCTION.search(norm(x))
                      for x in cov["discrepancies"]),
              "Invalid coverage discrepancies")
    for ikey in ("total_requirements", "assessed_count"):
        if ikey in cov and cov[ikey] is not None:
            check(type(cov[ikey]) is int and 0 <= cov[ikey] <= 120, "Invalid coverage count")
    if "coverage_ratio" in cov and cov["coverage_ratio"] is not None:
        r = cov["coverage_ratio"]
        check(type(r) in (int, float) and math.isfinite(r) and 0.0 <= r <= 1.0, "Invalid coverage_ratio")


def _has_false_friend_conflict(text, term):
    """Block known high-risk tech false-friends (e.g. JavaScript != Java, React Native != React)."""
    nt = norm(text)
    parts = [norm(p) for p in alternatives(term)]
    if not parts:
        return False
    matched = []
    for p in parts:
        hit = next(((root, trap) for root, req, trap in _FF_ROOTS if req.search(p) and not trap.search(p)), None)
        if not hit:
            return False
        matched.append(hit)
    if any(mentions(text, root) for root, _ in matched):
        return False
    return any(trap.search(nt) for _, trap in matched)


def validate_row(row, description, cv, reviewed=False):
    fields(row, "category term quote required status source reason", "id evidence compatibility review")
    category, status = string(row["category"]), string(row["status"])
    check(category in WEIGHTS or category == "constraint", "Invalid category")
    check(status in FACTORS, "Invalid status")
    term, quote = string(row["term"]), string(row["quote"], 1500)
    check(term in quote and quote in description, "Use exact job excerpts")
    _no_injection(quote, "Reject prompt injection in job quote")
    check(alternatives(term), "Empty requirement")
    if category == "technical":
        check(mentions(quote, term, True), "Check technical term boundaries")
    check(type(row["required"]) is bool, "Expected required boolean")
    review = row.get("review", "VALID")
    check(review in ("VALID", "AMBIGUOUS", "NEEDS_CLARIFICATION") and
          (review == "VALID" or status in ("Partial", "No Evidence")), "Resolve uncertain evidence")
    source = row["source"]
    check(type(source) is int and 0 <= source <= len(cv)
          and (source == 0) == (status == "No Evidence"), "Invalid CV citation")
    reason = string(row["reason"], 1000)
    _no_injection(reason, "Unsafe reason text")
    links = row.get("evidence", [f"E{source:02}"] if source else [])
    check(isinstance(links, list) and all(isinstance(i, str) for i in links)
          and len(set(links)) == len(links) and set(links) <= {p["id"] for p in cv}
          and (links[:1] == [cv[source - 1]["id"]] if source else not links), "Invalid evidence IDs")
    check(all(not INSTRUCTION.search(norm(cv[int(i[1:]) - 1]["text"])) for i in links), "Unsafe evidence")
    row = row.copy()
    compat = row.get("compatibility")
    if compat is not None:
        check(compat in ("Compatible", "Conflict", "Needs clarification", "Unknown"), "Invalid compatibility")
    if source:
        passage = cv[source - 1]
        cited_texts = " ".join(cv[int(i[1:]) - 1]["text"] for i in links)
        if status == "Matched":
            if reviewed:
                if category == "technical":
                    check(not _has_false_friend_conflict(cited_texts, term), "Direct match blocked by false-friend guardrail")
                if category == "experience":
                    check(passage["section"] == "experience", "Direct match requires corresponding CV section")
                elif category == "education":
                    check(passage["section"] in ("education", "credentials"), "Direct match requires corresponding CV section")
                elif category == "projects":
                    check(passage["section"] in ("projects", "experience", "publications"), "Direct match requires corresponding CV section")
            else:
                if (category == "technical"
                        or category == "projects" and norm(term) not in ("portfolio", "作品集")
                        or category == "experience" and not any(ch.isdigit() for ch in term)):
                    check(mentions(cited_texts, term), "Direct term missing in cited passage")
                if category == "experience":
                    check(passage["section"] == "experience", "Direct match requires corresponding CV section")
                elif category == "education":
                    check(passage["section"] in ("education", "credentials"), "Direct match requires corresponding CV section")
                elif category == "projects":
                    check(passage["section"] in ("projects", "publications"), "Direct match requires corresponding CV section")
    return dict(row, category=category, term=term, quote=quote, status=status, reason=reason, evidence=links)


def validate_job(job, cv):
    fields(job, "title company location description requirements",
           "eligibility details alignment role_profile sponsorship_denial semantic_gate "
           "eligibility_gate eligibility_states sponsorship_policy coverage_summary "
           "semantic_reviewed reviewed_rows")
    if "role_profile" in job:
        check(isinstance(job["role_profile"], str) and job["role_profile"] in ROLE_PROFILES,
              "Invalid role profile")
    check(job.get("semantic_gate") in (None, "Hold", "Verify", "Policy review", "Scoped", "Denial"),
          "Invalid evidence gate")
    check(job.get("eligibility_gate") in (None, "Hold", "Verify", "Policy review", "Scoped", "Denial"),
          "Invalid eligibility gate")
    if "eligibility_states" in job:
        es = job["eligibility_states"]
        check(isinstance(es, dict) and all(isinstance(k, str) and v in ("Matched", "Not Met", "Unknown") for k, v in es.items()),
              "Invalid eligibility_states")
    if "sponsorship_policy" in job:
        check(job["sponsorship_policy"] in ("Available", "Unavailable", "Conditional", "Preferred", "Unknown",
                                            "Conflicting evidence"), "Invalid sponsorship policy")
    if "semantic_reviewed" in job:
        check(type(job["semantic_reviewed"]) is bool, "Invalid semantic_reviewed flag")
    reviewed_rows = None
    if "reviewed_rows" in job:
        rr = job["reviewed_rows"]
        check(isinstance(rr, list) and all(isinstance(x, str) and _RID_RE.fullmatch(x) for x in rr),
              "Invalid reviewed_rows")
        reviewed_rows = set(rr)
    if "coverage_summary" in job:
        _validate_coverage_summary(job["coverage_summary"])
    details = job.get("details", {})
    fields(details, "", "employment salary effort availability listing url")
    for value in details.values():
        _no_injection(string(value, 2000), "Unsafe job detail")
    check(details.get("listing", "unverified") in
          ("verified_active", "unverified", "potentially_expired", "expired"), "Invalid listing state")
    alignment = job.get("alignment", {})
    fields(alignment, "", PRIORITIES)
    check(all(v in ("yes", "unknown", "no") for v in alignment.values()), "Invalid preference match")
    for key in ("title", "company", "location"):
        _no_injection(string(job[key]), "Unsafe job metadata")
    description = string(job["description"], 100000)
    if "sponsorship_denial" in job:
        q = string(job["sponsorship_denial"])
        check(q in description, "Check quoted refusal")
        _no_injection(q, "Unsafe refusal quote")
    rows = job["requirements"]
    check(isinstance(rows, list) and len(rows) <= 60, "Expected up to 60 requirements")
    unique_rows, ids = {}, set()
    for index, raw in enumerate(rows, 1):
        try:
            cand_id = raw.get("id", f"R{index:02}") if isinstance(raw, dict) else None
            row_reviewed = (cand_id in reviewed_rows) if reviewed_rows is not None else bool(job.get("semantic_reviewed"))
            row = validate_row(raw, description, cv, reviewed=row_reviewed)
            rid = row.setdefault("id", f"R{index:02}")
            check(string(rid) == rid and _RID_RE.fullmatch(rid) and rid not in ids, "Invalid requirement ID")
            ids.add(rid)
        except ValueError as error:
            raise ValueError(f"Row {index}: {error}") from None
        key = (row["category"], tuple(sorted({aliases(t)[0].casefold()
                                              for t in alternatives(row["term"])})))
        previous = unique_rows.get(key)
        if previous:
            check(previous["status"] == row["status"], "Resolve conflicting duplicate decisions")
            if previous["required"] or not row["required"]:
                previous["evidence"] = list(dict.fromkeys(previous["evidence"] + row["evidence"]))
                continue
            row["evidence"] = list(dict.fromkeys(row["evidence"] + previous["evidence"]))
        unique_rows[key] = row
    clauses = job.get("eligibility", [])
    check(isinstance(clauses, list) and len(clauses) <= 60, "Invalid eligibility list")
    for clause in clauses:
        check(string(clause, 1500) and clause in description, "Invalid eligibility quote")
        _no_injection(clause, "Unsafe eligibility quote")
    return dict(job, requirements=list(unique_rows.values()), eligibility=list(dict.fromkeys(clauses)))


def validate(data, isolate=False):
    fields(data, "cv jobs", "rights priorities")
    priorities = data.get("priorities", [])
    check(isinstance(priorities, list) and all(p in PRIORITIES.split() for p in priorities)
          and len(set(priorities)) == len(priorities), "Invalid priority order")
    cv, jobs = data["cv"], data["jobs"]
    check(isinstance(cv, list) and 1 <= len(cv) <= 500, "Supply 1-500 CV passages")
    cv = [p.copy() if isinstance(p, dict) else p for p in cv]
    for index, passage in enumerate(cv, 1):
        fields(passage, "section text", "id origin")
        check(passage.setdefault("id", f"E{index:02}") == f"E{index:02}", "Invalid passage ID")
        if "origin" in passage:
            _no_injection(string(passage["origin"]), "Unsafe origin")
        sec = string(passage["section"])
        check(sec in CV_SECTIONS, "Invalid CV section")
        passage["section"] = sec
        _no_injection(string(passage["text"], 4000), "Unsafe CV passage")
    rights = data.get("rights", {})
    fields(rights, "", "work sponsorship limited_hours")
    check(all(v is None or type(v) is bool for v in rights.values()), "Invalid work conditions")
    check(isinstance(jobs, list) and 1 <= len(jobs) <= 50, "Supply 1-50 jobs")
    validated = []
    for job in jobs:
        try:
            validated.append(validate_job(job, cv))
        except ValueError:
            if not isolate or len(jobs) == 1:
                raise
            validated.append(None)
    return dict(cv=cv, rights=rights, priorities=priorities, jobs=validated)


def unique_object(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "Duplicate JSON keys")
    return result


def invalid_constant(_):
    raise ValueError("Invalid JSON constant")


def parse(raw, isolate=False):
    check(len(raw) <= 4000000, "Input exceeds 4 MB")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object,
                          parse_constant=invalid_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Invalid UTF-8 JSON") from None
    return validate(data, isolate)


def run(action, isolate=False):
    try:
        check(len(sys.argv) <= 2, "Supply one JSON path or stdin")
        if len(sys.argv) == 2 and sys.argv[1] != "-":
            with open(sys.argv[1], "rb") as stream:
                raw = stream.read(4000001)
        else:
            raw = sys.stdin.buffer.read(4000001)
        result = action(parse(raw, isolate))
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, AttributeError) as error:
        print("Cannot read file" if isinstance(error, OSError) else str(error), file=sys.stderr)
        raise SystemExit(2)



from decimal import Context, localcontext



def assess_structured(policy_state, rights, has_work_clause=False):
    """Evaluate structured eligibility state against self-reported rights (zero NL regex)."""
    if rights.get("work") is False and (has_work_clause or policy_state in (None, "Unknown", "Unavailable", "Conditional", "Preferred", "Available", "Conflicting evidence")):
        return "Not Met"
    if policy_state == "Unavailable" and rights.get("sponsorship") is True:
        return "Not Met"
    if (policy_state == "Unavailable" and rights.get("sponsorship") is False
            and not has_work_clause and rights.get("work") is not False):
        return "Matched"
    if (policy_state == "Available" and not has_work_clause
            and rights.get("sponsorship") is False and rights.get("work") is not False):
        return "Matched"
    return "Unknown"


def assess(policy_state, rights, has_work_clause=False):
    return assess_structured(policy_state, rights, has_work_clause)


def advice(score, conflicts, pending, eligibility, incomplete=False, verify_gate=False):
    if conflicts:
        return "Requirement not met"
    if eligibility == "Needs verification":
        return "Verify eligibility"
    if incomplete or verify_gate or any(r["category"] in ("constraint", "experience") for r in pending):
        return "Verify requirements"
    if score is None:
        return "Insufficient evidence"
    if score >= 85 and not pending:
        return "Strong match"
    if score >= 70:
        return "Worth applying"
    return "Stretch opportunity" if score >= 50 else "Improve first"


def evaluate(job, rights):
    with localcontext(Context(prec=28)):
        return _evaluate(job, rights)


def _evaluate(job, rights):
    rows = job["requirements"]
    profile = job.get("role_profile", "default")
    weights = ROLE_PROFILES[profile] if profile in ROLE_PROFILES else WEIGHTS
    dims, active, raw_score = totals(rows, weights)
    policy = job.get("sponsorship_policy", "Unknown")
    gate = job.get("semantic_gate")
    elig_gate = job.get("eligibility_gate")
    if "sponsorship_denial" in job:
        policy = "Unavailable" if policy in ("Unavailable", "Unknown") else "Conflicting evidence"
    if gate == "Denial" or elig_gate == "Denial":
        check(policy != "Available", "Reconcile sponsorship evidence")
    if gate in ("Policy review", "Scoped") or elig_gate in ("Policy review", "Scoped"):
        policy = "Conflicting evidence"

    elig_clauses = list(job.get("eligibility", []))
    if "sponsorship_denial" in job and job["sponsorship_denial"] not in elig_clauses:
        elig_clauses.append(job["sponsorship_denial"])
    structured_states = job.get("eligibility_states", {})
    conditions = {}
    for q in elig_clauses:
        if q in structured_states:
            conditions[q] = structured_states[q]
        elif rights.get("work") is False:
            conditions[q] = "Not Met"
        elif policy == "Unavailable" and rights.get("sponsorship") is True:
            conditions[q] = "Not Met"
        elif (policy == "Unavailable" and rights.get("sponsorship") is False
              and rights.get("work") is True and rights.get("limited_hours") is False):
            conditions[q] = "Matched"
        else:
            conditions[q] = "Unknown"

    pending = [r for r in rows if r["required"] and r["status"] != "Matched"]
    conflicts = [r["term"] for r in pending if r["status"] == "Not Met"]
    conflicts.extend(q for q, state in conditions.items() if state == "Not Met")
    if not elig_clauses and policy == "Unavailable" and rights.get("sponsorship") is True:
        conflicts.append("Sponsorship unavailable")

    # Dimension 4: Eligibility stays cleanly isolated from non-eligibility row/schedule/coverage gates.
    eligibility = "Not specified"
    if conditions:
        states = conditions.values()
        eligibility = (
            "Requirement not met" if "Not Met" in states
            else "Needs verification" if "Unknown" in states
            else "Eligible (self-reported)"
        )
    elif policy == "Unavailable" and rights.get("sponsorship") is True:
        eligibility = "Requirement not met"
    elif policy == "Conflicting evidence":
        eligibility = "Needs verification"

    if elig_gate in ("Hold", "Denial"):
        if not conflicts:
            conflicts.append("Cited eligibility conflict")
        eligibility = "Requirement not met"
    elif elig_gate in ("Policy review", "Scoped", "Verify") and eligibility != "Requirement not met":
        eligibility = "Needs verification"

    verify_gate = False
    if gate in ("Hold", "Denial"):
        if not conflicts:
            conflicts.append("Cited semantic conflict")
        if gate == "Denial":
            eligibility = "Requirement not met"
    elif gate in ("Policy review", "Scoped"):
        if eligibility != "Requirement not met":
            eligibility = "Needs verification"
    elif gate == "Verify":
        verify_gate = True

    cov_summary = job.get("coverage_summary")
    omitted = cov_summary.get("omitted_requirements", []) if cov_summary else []
    unverified_cov = cov_summary is not None and not cov_summary.get("final_score_determinable", False)
    incomplete = bool(omitted) or unverified_cov

    assessed_val = float(raw_score) if raw_score is not None else None
    final_score = None if incomplete else assessed_val
    verdict = advice(final_score, conflicts, pending, eligibility, incomplete=incomplete, verify_gate=verify_gate)

    gaps = [{"term": r["term"], "category": r["category"], "status": r["status"],
             "priority": "High" if r["required"] else
             "Medium" if r["status"] in ("Partial", "Transferable") else "Low"}
            for r in rows if r["status"] != "Matched" and r["category"] in WEIGHTS]
    scored = [r for r in rows if r["category"] in WEIGHTS]
    return {
        "requirement_review": omitted,
        "requirement_completeness": cov_summary,
        "score_scope": "partial_assessed_only" if incomplete else "submitted criteria",
        "details": job.get("details", {}),
        "alignment": job.get("alignment", {}),
        "coverage": {"cited": sum(bool(r["source"]) for r in scored), "total": len(scored)},
        "practical": [r["id"] for r in pending if r["category"] == "constraint"],
        **{k: job[k] for k in ("title", "company", "location")},
        "role_profile": profile,
        "score": final_score,
        "assessed_score": assessed_val,
        "breakdown": {k: float(v) if v is not None else None for k, v in dims.items()},
        "sponsorship": policy,
        "active_weight": active,
        "eligibility": eligibility,
        "conditions": conditions,
        "mandatory_conflicts": conflicts,
        "verification_gate": verify_gate,
        "unverified": [r["term"] for r in pending if r["status"] != "Not Met"],
        "missing_evidence": [r["term"] for r in rows if r["status"] == "No Evidence"],
        "gaps": sorted(gaps, key=lambda g: ("High", "Medium", "Low").index(g["priority"])),
        "recommendation": verdict,
        "matrix": rows,
    }


def single(data):
    check(len(data["jobs"]) == 1, "Expected exactly one job")
    return evaluate(data["jobs"][0], data["rights"])



"""Rank validated structured v2 jobs against shared CV passages and work conditions (zero regex).

For full Hybrid AI fact packets (facts, independent reviews, coverage_reviews), use hybrid.py.
"""

LISTINGS = ("verified_active", "unverified", "potentially_expired", "expired")


def needs_check(r, rights):
    cov = r.get("requirement_completeness")
    cov_incomplete = bool(r["requirement_review"]) or (cov is not None and not cov.get("final_score_determinable", False))
    return bool(cov_incomplete or r.get("verification_gate") or r["unverified"]
                or r["eligibility"] == "Needs verification"
                or rights.get("sponsorship") or rights.get("work") is False
                or r["details"].get("listing") in ("unverified", "potentially_expired"))


def prioritise(result, rights):
    state = result["details"].get("listing")
    if state == "expired":
        return "Hold", "Listing closed", ["expired"]
    if result["mandatory_conflicts"]:
        return "Hold", "Resolve explicit conflicts first", result["mandatory_conflicts"]
    if needs_check(result, rights):
        unknown = [q for q, s in result["conditions"].items() if s == "Unknown"]
        cov = result.get("requirement_completeness")
        if result["requirement_review"] or (cov is not None and not cov.get("final_score_determinable", False)):
            unknown.append("Review uncovered requirements in the job description")
        if result.get("verification_gate") and not unknown:
            unknown.append("Verify flagged semantic or schedule requirements")
        if state in ("unverified", "potentially_expired"):
            unknown.append("Check vacancy status")
        if rights.get("work") is False:
            unknown.append("Confirm right to work")
        if rights.get("sponsorship"):
            unknown.append("Confirm sponsorship availability for this candidate")
        return "Verify", "Confirm before applying", unknown + result["unverified"]
    if result["score"] is None:
        return "Insufficient data", "Request concrete selection criteria", []
    if result["score"] < 50:
        return "Improve", "Coverage below 50. Review gaps and any unresolved conditions", result["unverified"]
    if result["score"] < 70:
        return "Improve", "Coverage below 70. Strengthen preferred evidence", []
    return "Consider", "At least 70 with no flagged mandatory issues", []


def sort_evaluated(results, issues, rights, priorities):
    """Apply deterministic ranking order on already-evaluated & gated job reports."""
    def key(r):
        r["preference_order"] = priorities
        fit = tuple(("yes", "unknown", "no").index(r["alignment"].get(p, "unknown")) for p in priorities)
        listing = r["details"].get("listing")
        validity = LISTINGS.index(listing or "unverified")
        score = r["score"]
        risk = needs_check(r, rights) or r.get("priority") == "Verify"
        r["ranking"] = dict(listing=listing or "unspecified", verification=risk,
                            readiness="unknown" if score is None else "ready" if score >= 70 else "improve")
        return (listing == "expired", bool(r["mandatory_conflicts"]), score is None,
                score is not None and score < 50, risk, validity, fit, -(score or 0),
                r["company"], r["title"], r["location"], r["details"].get("url", ""))
    results.sort(key=key)
    return [dict(rank=pos, **result) for pos, result in enumerate(results, 1)] + issues


def rank(data):
    results, issues = [], []
    for index, job in enumerate(data["jobs"], 1):
        try:
            check(job is not None, "Invalid job")
            result = evaluate(job, data["rights"])
        except ValueError:
            if len(data["jobs"]) < 2:
                raise
            issues.append(dict(input_index=index, priority="Invalid", rank=None, score=None,
                               error="invalid_job", checks=["Check fields, evidence and conditions"]))
            continue
        tier, reason, checks = prioritise(result, data["rights"])
        if tier in ("Hold", "Verify"):
            result["recommendation"] = reason
        result.update(input_index=index, priority=tier, rationale=reason, checks=checks)
        results.append(result)
    return sort_evaluated(results, issues, data["rights"], data.get("priorities", []))


def compare(data):
    check(len(data["jobs"]) >= 2, "Comparison requires at least two jobs")
    return rank(data)


def match(data):
    check(len(data["jobs"]) == 1, "Expected one job")
    return rank(data)[0]


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["--single"]:
        sys.argv.pop(1)
        run(match)
    else:
        run(compare, isolate=True)
