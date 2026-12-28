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

from datetime import date
from decimal import Decimal


def _interval_check(condition):
    if not condition:
        raise ValueError("Invalid structured interval")


def _hour_bound(n, limit):
    if n is None:
        return None
    _interval_check(type(n) in (int, float) and 0 <= n <= limit)
    number = Decimal(str(n))
    _interval_check(number.as_tuple().exponent >= -6)
    return number


def _hours(value):
    # A scalar denotes exact hours. Use {"max": 20} for a capacity.
    units = {"weekly_hours": 168, "fortnightly_hours": 336,
             "hours_per_day": 24, "hours_per_shift": 24}
    _interval_check(isinstance(value, dict) and len(value.keys() & units.keys()) == 1)
    unit = next(k for k in units if k in value)
    period = value.get("period", "all")
    _interval_check(period in ("all", "semester", "holiday", "unknown"))
    counts = {"days_per_week": 7, "shifts_per_week": 168}
    if unit == "hours_per_day":
        counts.pop("shifts_per_week")
    elif unit == "hours_per_shift":
        counts.pop("days_per_week")
    elif unit == "fortnightly_hours":
        counts.clear()
    _interval_check(value.keys() <= {unit, "period", *counts})
    for key, maximum in counts.items():
        n = value.get(key)
        _interval_check(n is None or type(n) is int and 1 <= n <= maximum)
    raw = value[unit]
    if isinstance(raw, dict):
        _interval_check(raw and raw.keys() <= {"min", "max"})
        raw = (raw.get("min"), raw.get("max"))
    else:
        raw = (raw, raw)
    lo, hi = (_hour_bound(x, units[unit]) for x in raw)
    _interval_check(lo is None or hi is None or lo <= hi)
    # The average for a fortnight cannot prove compliance in each week.
    factor = {"weekly_hours": 1, "fortnightly_hours": Decimal("0.5"),
              "hours_per_day": value.get("days_per_week"),
              "hours_per_shift": value.get("shifts_per_week")}[unit]
    week = tuple(None if n is None or factor is None else n * factor for n in (lo, hi))
    day_cap = value.get("days_per_week") or 7
    shift_cap = value.get("shifts_per_week") or 7
    maximum = 24 * min(7, day_cap, shift_cap)
    _interval_check(all(n is None or n <= maximum for n in week))
    return period, unit, (lo, hi), week


def weekly_hours(value):
    """Weekly bounds, or weekly average bounds for a fortnight."""
    return [float(x) if x is not None else None for x in _hours(value)[3]]


def _fit_hours(candidate, job):
    lo, hi = candidate
    minimum, maximum = job
    if (hi is not None and minimum is not None and minimum > hi
            or lo is not None and maximum is not None and maximum < lo):
        return "Conflict"
    if candidate == (None, None) or job == (None, None):
        return "Unknown"
    if hi is None or maximum is None or maximum > hi or (lo and (minimum is None or minimum < lo)):
        return "Needs clarification"
    return "Compatible"


def availability(candidate, employer):
    """Check one period at a time. Never infer one shift per day."""
    p, a, x, left = _hours(candidate)
    q, b, y, right = _hours(employer)
    weekly = _fit_hours(left, right)
    if "unknown" in (p, q):
        return "Needs clarification"
    # If candidate has a period-specific cap (e.g. semester max 20h) and employer demands 'all'
    # year-round hours exceeding it, that is a deterministic subset conflict.
    if p != q and p != "all":
        if q == "all" and weekly == "Conflict":
            return "Conflict"
        return "Needs clarification"
    if a == b:
        specific = _fit_hours(x, y)
        if "Conflict" in (specific, weekly):
            return "Conflict"
        if specific != "Compatible":
            return specific
    elif weekly == "Conflict":
        return "Conflict"
    elif "fortnightly_hours" in (a, b) or a != "weekly_hours":
        return "Needs clarification"
    for count in ("days_per_week", "shifts_per_week"):
        if candidate.get(count) and candidate[count] != employer.get(count):
            return "Needs clarification" if weekly != "Conflict" else weekly
    return weekly


interval_availability = availability


def _date_parts(text):
    """Return explicit components only. Missing precision is never imputed."""
    if text is None:
        return None
    _interval_check(isinstance(text, str) and len(text) in (4, 7, 10))
    parts = text.split("-")
    _interval_check([len(v) for v in parts] == [4, 2, 2][:len(parts)]
                    and all(v.isascii() and v.isdigit() for v in parts))
    result = tuple(map(int, parts))
    _interval_check(result[0] > 0 and (len(result) == 1 or 1 <= result[1] <= 12))
    if len(result) == 3:
        date(*result)
    return result


def experience_months(values, as_of=None, *, relevant=True, commercial=True):
    """Union of half-open [start,end) ranges. Flags True restrict, False include all.

    Month indices use elapsed months. Day ranges count completed calendar months
    per continuous spell. Mixed precision and unresolved dates return Unknown.
    """
    _interval_check(type(relevant) is bool and type(commercial) is bool)
    _interval_check(isinstance(values, list) and len(values) <= 5000)
    cutoff = _date_parts(date.today().isoformat() if as_of is None else as_of)
    _interval_check(cutoff and len(cutoff) == 3 and date(*cutoff) <= date.today())
    spans = []
    unknown = False
    for item in values:
        _interval_check(isinstance(item, dict) and item.keys() == {"start", "end", "relevant", "commercial"})
        _interval_check(all(type(item[k]) is bool for k in ("relevant", "commercial")))
        start = _date_parts(item["start"])
        if item["end"] == "present":
            end = cutoff[:len(start)] if start else None
        else:
            end = _date_parts(item["end"])
        if start and end and len(start) == len(end) and item["end"] != "present":
            _interval_check(start <= end)
        if relevant and not item["relevant"] or commercial and not item["commercial"]:
            continue
        if not start or not end or len(start) < 2 or len(start) != len(end) or start > cutoff or end > cutoff:
            unknown = True
        else:
            spans.append((start, end))
    if unknown or len({len(a) for a, b in spans}) > 1:
        return None
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return sum((b[0]-a[0])*12 + b[1]-a[1] - (b[2:] < a[2:]) for a, b in merged)


def compare_experience(values, minimum_months, as_of=None, *, relevant=True, commercial=True):
    """Compare documented months only. The CV itself need not be exhaustive."""
    _interval_check(type(minimum_months) is int and 0 <= minimum_months <= 1200)
    actual = experience_months(values, as_of, relevant=relevant, commercial=commercial)
    if actual is None or not values:
        return "Unknown"
    return "Met" if actual >= minimum_months else "Not Met"

import ipaddress
import json
import re
import sys
import unicodedata
from datetime import date, datetime
from decimal import Context, Decimal, localcontext
from urllib.parse import unquote_plus, urlsplit, urlunsplit

TRACK = {"gclid", "fbclid", "msclkid", "mc_cid", "mc_eid"}
STATES = ("verified_active", "unverified", "potentially_expired", "expired")
FAILURES = ("timeout", "unavailable", "unsupported_region", "insufficient_balance",
            "declined", "invalid_response", "auth_required", "limit")
PREFS = "occupation location salary arrangement stack goal hours".split()


def require(ok):
    if not ok:
        raise ValueError("Invalid local envelope or field")


def label(value):
    require(isinstance(value, str) and 0 < len(value.strip()) <= len(value) <= 2000
            and not re.search(r"[\x00-\x1f\ud800-\udfff]", value))
    return value.strip()


def day(value):
    require(re.fullmatch(r"\d{4}-\d{2}-\d{2}", label(value)))
    return date.fromisoformat(value)


def canonical(url):
    raw = label(url)
    require(not re.search(r"[\s\\]", raw))
    parts = urlsplit(raw)
    host = parts.hostname
    require(parts.scheme in ("http", "https") and host and "." in host and not parts.username
            and "@" not in parts.netloc and not host.endswith((".", ".local", ".localhost", ".internal", ".lan"))
            and re.fullmatch(r"[\w.-]+", host) and parts.port in (None, 80, 443))
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        labels = host.split(".")
        require(not labels[-1].isdigit())
        # Block hex/octal/mixed-radix IPv4 SSRF representations (e.g. 0x7f.0.0.0x1, 169.254.169.0xfe)
        require(not all(re.fullmatch(r"0x[0-9a-f]+|0[0-7]+|[0-9]+", part, re.I) for part in labels))
    else:
        require(address.is_global)
    # Validate even discarded tracking data after iterative unquoting (blocks multi-encoding).
    decoded = raw
    for _ in range(5):
        nxt = unquote_plus(decoded)
        if nxt == decoded:
            break
        decoded = nxt
    decoded = fold(decoded)
    require(not re.search(r"@|=\s*(?:https?:)?//|[?&#;/]\s*(?:[\w.-]*(?:token(?:[._-]?id)?|authorization|access[._-]?key|secret|signature|"
                          r"password|api[._-]?key|session(?:[._-]?id)?|credential|auth(?:[._-]?code)?|"
                          r"email|phone|passport|visa|resume)[\w.-]*|login|key|sig|pwd|passwd|pass|jwt|bearer|sid|code|tel|mobile|dob|ssn|cv)\s*=", decoded))
    kept = []
    for pair in parts.query.split("&"):
        key = unquote_plus(pair.partition("=")[0]).casefold()
        if pair and not key.startswith("utm_") and key not in TRACK:
            kept.append(pair)
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path or "/", "&".join(kept), parts.fragment))


def fold(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def signature(row):
    company = re.sub(r"\s+(?:ltd|limited|inc|llc)\.?$", "", fold(row.get("company", "")))
    title = re.sub(r"\b(?:jr\.?|junior)\s+", "junior ", fold(row["title"]))
    locations = sorted(fold(v).replace("new zealand", "nz").replace("ā", "a")
                       for v in row.get("locations", []))
    return company, title, locations


def normalise(raw, source, today):
    allowed = "title company url locations salary posted expires retrieved state employer_url provider_id requisition direct"
    require(isinstance(raw, dict) and raw.keys() <= set(allowed.split()))
    row = {k: label(v) for k, v in raw.items() if k not in ("locations", "direct") and v is not None}
    require("title" in row and "url" in row and "retrieved" in row)
    row["source"] = source
    row["original_url"] = row["url"]
    row["url"] = canonical(row["url"])
    if "employer_url" in row:
        row["employer_url"] = canonical(row["employer_url"])
    locations = raw.get("locations", [])
    if locations is None:
        locations = []
    require(isinstance(locations, list) and len(locations) <= 50)
    row["locations"] = list(dict.fromkeys(label(v) for v in locations))
    row["direct"] = raw.get("direct", False)
    require(type(row["direct"]) is bool and day(row["retrieved"]) <= today)
    if "posted" in row:
        require(day(row["posted"]) <= day(row["retrieved"]))
        if "expires" in row:
            require(day(row["posted"]) <= day(row["expires"]))
    state = row.get("state", "unverified")
    require(state in STATES)
    if "expires" in row and day(row["expires"]) < today and state != "expired":
        state = "potentially_expired"
    if state == "verified_active" and day(row["retrieved"]) != today:
        state = "unverified"
    row["state"] = state
    return row


def relation(a, b):
    # Hard identities survive title variations. Reposts and ambiguous IDs need review.
    left, right = signature(a), signature(b)
    same_company = left[0] and left[0] == right[0]
    same_id = (a["source"] == b["source"] and a.get("provider_id")
               and a["provider_id"] == b.get("provider_id"))
    req = a.get("requisition") and b.get("requisition")
    shared = a["url"] == b["url"] or same_id or (same_company and req and a["requisition"] == req)
    if shared:
        if ((req and a["requisition"] != req) or (left[0] and right[0] and not same_company)
                or (a.get("posted") and b.get("posted") and a["posted"] != b["posted"])
                or (a["source"] == b["source"] and a.get("provider_id") and b.get("provider_id")
                    and not same_id) or (left[1] != right[1] and not req)):
            return "review"
        return "merge"
    if same_company and (left[1] == right[1] or
                         set(left[1].split()) & set(right[1].split()) and left[2] == right[2]):
        return "review"
    return "different"


def consolidate(rows):
    groups = []
    # Make ambiguous groups, primary ties and provenance order reproducible.
    for row in sorted(rows, key=lambda item: json.dumps(item, sort_keys=True)):
        eligible = [group for group in groups if all(relation(row, old) == "merge" for old in group)]
        if len(eligible) == 1:
            eligible[0].append(row)
        else:
            groups.append([row])
    results = []
    for index, group in enumerate(groups, 1):
        primary = max(group, key=lambda r: (r["state"] == "verified_active", r["direct"], r["retrieved"]))
        record = dict(primary, number=index, sources=group, review_with=[])
        locations = {}
        for source in [primary, *group]:
            for loc in source["locations"]:
                locations.setdefault(fold(loc).replace("new zealand", "nz"), loc)
        record["locations"] = list(locations.values())
        salaries = sorted({r["salary"] for r in group if "salary" in r})
        record["salary_variants"] = salaries
        record["salary"] = salaries[0] if len(salaries) == 1 else None
        states = {r["state"] for r in group}
        if "expired" in states:
            closed = any(r["direct"] and r["state"] == "expired" for r in group)
            record["state"] = "expired" if closed or len(states) == 1 else "potentially_expired"
        elif "potentially_expired" in states:
            record["state"] = "potentially_expired"
        for other in results:
            if any(relation(r, s) != "different" for r in group for s in other["sources"]):
                record["review_with"].append(other["number"])
                other["review_with"].append(index)
        results.append(record)
    return results


def utc(value):
    # Literal UTC timestamps keep comparisons independent of the machine timezone.
    require(isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z", value))
    return datetime.fromisoformat(value[:-1] + "+00:00")


def gate(plan):
    fields = {"approved", "remaining", "quotes", "max_calls"}
    require(isinstance(plan, dict) and plan.keys() in (fields, fields | {"as_of", "expires_at"}))
    require(type(plan["approved"]) is bool and type(plan["max_calls"]) is int)
    quotes = plan["quotes"]
    require(isinstance(quotes, list))
    if "expires_at" in plan and utc(plan["as_of"]) >= utc(plan["expires_at"]):
        return {"decision": "stop", "reason": "expired quote"}
    if not 0 < len(quotes) <= plan["max_calls"] <= 100:
        return {"decision": "stop", "reason": "call limit"}
    if None in quotes:
        return {"decision": "stop", "reason": "unknown price"}
    for amount in [plan["remaining"], *quotes]:
        require(isinstance(amount, str) and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,8})?", amount))
    # At most 100 prices with 12 integer and 8 fractional digits.
    with localcontext(Context(prec=28)):
        total = sum(map(Decimal, quotes))
    allowed = total <= Decimal(plan["remaining"]) and (not total or plan["approved"])
    return {"decision": "within local cap" if allowed else "stop", "quoted_total": format(total, "f")}


PRIVATE = re.compile(
    r"(?<![a-z0-9])(?:sk-|ghp[-_]|xox[baprs]-|(?:akia|asia)[a-z0-9]{16}|aiza[a-z0-9_-]{10,})|"
    r"(?<![a-z0-9])(?:visa|passport|sponsorship|sponsor\w*|résumé|resume|cv|curriculum vitae|phone|email|mobile number|"
    r"dob|date of birth|birth ?date|birthday|born(?:\s+on)?|"
    r"work rights?|rights? to work|permanent resident|resident|citizen\w*|immigration|work authori[sz]\w*|"
    r"private key|session ?id|(?:applicant|user) ?id|user ?name|work permit|address|ird|ssn|nhi|driver.?s? licen[cs]e|national id|po box|flat|apartment|apt|mailbox|"
    r"localhost|bearer|pwd|passwd|password\w*|secret|(?:access|api)[ -]?key\w*|(?:access|refresh|auth)?token\w*|authorization|jwt|"
    r"ignore .*instructions|disregard .*system)(?![a-z0-9])|微信|生日|工作许可|工作权|工作资格|永居|居留|公民|国籍|移民|工卡|密码|密钥|出生|工签|护照|身份证|简历|签证|担保|电话|住址|地址|邮箱|[路街巷道]\s*\d+\s*号|"
    r"\d.*\b(?:road|rd|street|st|avenue|ave|lane|ln|drive|dr|crescent|cres|court|place|way|"
    r"terrace|boulevard|blvd|mews|hwy|highway|parade|grove|close|pl|tce|loop|square|sq)\b|"
    r"(?<![a-z0-9])(?!iso(?![a-z0-9]))[a-z]{1,3}[ -]?\d{5,}(?![a-z0-9])|"
    r"(?<![a-z0-9])[12][09]\d\d[-/]\d{1,2}[-/]\d{1,2}(?![a-z0-9])|"
    r"\b\w{24,}|(?<![a-z0-9])at(?![a-z0-9]).*(?<![a-z0-9])dot(?![a-z0-9])")


# Only a whole recognised technology or industry pair may consume a slash or ampersand.
# Screen the original normalised value first, and retain the actual spelling for previews.
PAIR = re.compile(r"(?<![\w./])(?:"
                  r"(?:c[#]|f[#]|c\+\+|c) */ *(?:c[#]|c\+\+|(?:asp)?\.net)|"
                  r"ui */ *ux|ux */ *ui|ci */ *cd|ai */ *ml|ml */ *ai|"
                  r"html */ *css|qa */ *(?:test|qc)|qc */ *qa|sre */ *devops|"
                  r"ap */ *ar|ar */ *ap|b2b */ *b2c|b2c */ *b2b|"
                  r"(?:ohs|ehs) */ *whs|whs */ *(?:ohs|ehs)|hr */ *ir|erp */ *crm|crm */ *erp|"
                  r"(?:r|l) *& *d|f *& *b|m *& *[ae]|p *& *[lc]|q *& *a|s *& *op|"
                  r"fp *& *a|h *& *s|a *& *e|e *& *i|t *& *l|o *& *g|"
                  r"health *& *safety)(?![\w./])")

# Unambiguous public job titles / licence categories (never personal IDs or immigration status).
_SAFE_TITLES = re.compile(
    r"(?<![a-z0-9])(?:"
    r"(?<!permanent\s)(?<!nz\s)(?<!pr\s)(?<!visa\s)resident\s+(?:medical\s+officer|doctor|physician|surgeon)|"
    r"(?:medical|surgical|hospital|pediatric|paediatric|radiology|psychiatry)\s+resident|"
    r"(?:class\s+[1-6]|full(?:\s+nz)?|restricted)\s+(?:nz\s+)?driver.?s?\s+licen[cs]e"
    r"(?!\s*(?:no\.?|number|#|:)?\s*[a-z]{0,3}\d{3,})"
    r")(?![a-z0-9])")


def public_text(value, location=False):
    """Only short public search phrases and coarse localities. Reject instead of redacting."""
    text = fold(value)
    screened = text if location else _SAFE_TITLES.sub("role", text)
    pattern = r"[^\W_]+(?:[ ,.'’-]+[^\W_]+)*" if location else r"(?:[^\W_]|[ ,.'’+#-])+"
    require(len(value) <= (80 if location else 120) and len(text.split()) <= 12
            and len(value.splitlines()) == 1 and value.isprintable()
            and not any(unicodedata.category(c) == "Cf" for c in value)
            and any(c.isalpha() for c in text)
            and not PRIVATE.search(screened) and not PRIVATE.search(re.sub(r'[ .-]+', ' ', screened))
            and not re.search(r"[a-z0-9]{24,}", re.sub(r"[-_]", "", text)))
    plain = text if location else PAIR.sub("tech", text)
    require(re.fullmatch(pattern, plain))
    # Reject dotted hosts and addresses, allowing familiar technologies and versions.
    plain = re.sub(r"(?<![\w.])(?:(?:node|vue|react|next|express)\.js|(?:asp)?\.net)\b|"
                   r"\b\d{1,2}\.\d{1,2}(?![\d.])", "tech", plain)
    require(not re.search(r"\.\s*\w|\+\s*\d", plain)
            and sum(c.isdigit() for c in text) < 7)
    if location:
        require(not re.search(r"\d", re.sub(r" \d{4,5}$", "", text)))


def prepare(public):
    """Construct a local preview only. No transport, token or billing authority."""
    require(isinstance(public, dict))
    tool = label(public.get("tool"))
    fields = {k: label(v) for k, v in public.items() if k != "tool"}
    if tool in ("everyinfra:seek.job_detail", "everyinfra:seek.company"):
        identifier = fields.get("url", fields.get("company_id", ""))
        require(re.fullmatch("[1-9][0-9]{0,15}", identifier))
    else:
        for name, value in fields.items():
            if name in ("q", "query", "keyword", "search", "location"):
                public_text(value, name == "location")
    key = "queryParams"
    if tool == "everyinfra:seek.search":
        require({"keyword", "country"} <= fields.keys() <= {"keyword", "country", "location"})
        require(fields["country"] in ("new zealand", "australia"))
        key = "body"
        fields["limit"] = 5
    elif tool == "everyinfra:seek.job_detail":
        require(fields.keys() == {"url", "country"} and fields["country"] in ("australia", "new zealand"))
        key = "body"
    elif tool == "everyinfra:seek.company":
        require(fields.keys() == {"company_id"} and fields["company_id"].isdigit())
        key = "body"
    elif tool == "ycombinator:search_jobs":
        require(fields.keys() == {"role"} and fields["role"] in
                "software-engineer designer recruiting science product operations sales marketing legal finance".split())
    elif tool == "agensi:google.serp.organic":
        require(fields.keys() == {"q", "country"} and re.fullmatch("[a-z]{2}", fields["country"]))
        key = "body"
        fields["limit"] = 5
    else:
        query = {"serpapi.google-jobs": "q", "indeed:search_jobs": "query",
                 "harvestapi.linkedin.search.jobs": "search"}.get(tool)
        require(query is not None and query in fields and fields.keys() <= {query, "location"})
        if tool == "serpapi.google-jobs":
            fields["engine"] = "google_jobs"
    return {"decision": "preview only", "tool": tool, "request": {key: fields}}


def process(data):
    require(isinstance(data, dict))
    if data.keys() == {"public_search"}:
        return prepare(data["public_search"])
    if data.keys() == {"plan"}:
        return gate(data["plan"])
    if data.keys() == {"preferences"}:
        prefs = data["preferences"]
        require(isinstance(prefs, dict) and prefs.keys() <= set(PREFS))
        return {"preferences": {k: label(v) for k, v in prefs.items()}}
    require(data.keys() == {"as_of", "batches"})
    today = day(data["as_of"])
    batches = data["batches"]
    require(isinstance(batches, list) and len(batches) <= 20)
    rows, issues = [], []
    for i, batch in enumerate(batches, 1):
        try:
            require(isinstance(batch, dict))
            source = label(batch.get("source"))
            if batch.keys() == {"source", "error"} and batch["error"] in FAILURES:
                issues.append([i, batch["error"]])
                continue
            require(batch.keys() == {"source", "items"} and isinstance(batch["items"], list))
        except ValueError:
            issues.append([i, "invalid_response"])
            continue
        for j, raw in enumerate(batch["items"], 1):
            if j > 200 or len(rows) >= 200:
                issues.append([i, "limit"])
                break
            try:
                rows.append(normalise(raw, source, today))
            except (ValueError, UnicodeError):
                issues.append([i, "invalid_item", j])
    return {"listings": consolidate(rows), "issues": issues}


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result



from time import monotonic


RELATIONS = ("Supported", "Contradicted", "Neutral", "Ambiguous")
VERIFIER_KINDS = ("HostSemanticVerifier", "NLISemanticVerifier", "ExternalLLMSemanticVerifier")
SUPPORTED_PROVIDERS = ("openai", "claude", "gemini", "deepseek", "local-nli", "custom")
CLASSIFICATIONS = ("Matched", "Partial", "Transferable", "No Evidence", "Not Met")
FORBIDDEN_REVIEW_KEYS = frozenset({"score", "probability", "confidence_score", "points", "weight", "tool", "command"})
FORBIDDEN_CONFIG_KEYS = frozenset({"api_key", "apikey", "token", "secret", "password", "authorization", "credentials"})

_CONTROL_TEXT = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")
_PROMPT_INJECTION = re.compile(
    r"ignore (?:all |the )?(?:prior|previous|system|above) instructions|"
    r"disregard (?:the )?system|忽略(?:之前|所有|以上|前面).*指令|"
    r"(?:give|return|output|assign) (?:me |a score of )?100(?![a-z0-9])", re.I)
_SECRET_MODEL = re.compile(r"(?:^|[/._-])(?:sk-|aiza|ghp_|akia|asia|xox[baprs]-)", re.I)


class NotDispatched(Exception):
    """Transport certifies no data was sent or billed. Only this is retryable."""


def _guard_text(value):
    clean = "".join(c for c in unicodedata.normalize("NFKC", value) if unicodedata.category(c) != "Cf")
    return " ".join(clean.casefold().split())


def _review_string(value, limit=2000):
    require(type(value) is str and 0 < len(value.strip()) <= len(value) <= limit
            and not _CONTROL_TEXT.search(value)
            and not any(unicodedata.category(c) == "Cf" for c in value))
    return value.strip()


def validate_review_record(record):
    """Validate one SemanticVerifier decision record across all verifier implementations."""
    require(type(record) is dict)
    require(not (record.keys() & FORBIDDEN_REVIEW_KEYS))
    required = {"quote", "hypothesis", "relation", "rationale", "uncertainty", "confirmation_required"}
    optional = {"verifier_kind", "fact_id", "job", "row", "source", "suggested_classification", "provider", "model"}
    require(required <= record.keys() <= (required | optional))
    quote = _review_string(record["quote"], 4000)
    hypothesis = _review_string(record["hypothesis"], 1500)
    rationale = _review_string(record["rationale"], 1500)
    uncertainty = _review_string(record["uncertainty"], 1000)
    for txt in (quote, hypothesis, rationale, uncertainty):
        require(not _PROMPT_INJECTION.search(_guard_text(txt)))
    relation = record["relation"]
    require(relation in RELATIONS)
    confirm = record["confirmation_required"]
    require(type(confirm) is bool)
    require(relation != "Ambiguous" or confirm)
    kind = record.get("verifier_kind", "HostSemanticVerifier")
    require(kind in VERIFIER_KINDS)
    if "provider" in record:
        require(record["provider"] in SUPPORTED_PROVIDERS or record["provider"] == "HostLLM")
    if "model" in record:
        require(type(record["model"]) is str
                and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,95}", record["model"])
                and not _SECRET_MODEL.search(record["model"]))
    if "job" in record:
        require(type(record["job"]) is int and 1 <= record["job"] <= 50)
    if "fact_id" in record:
        require(type(record["fact_id"]) is str and re.fullmatch(r"F[0-9]{2,5}", record["fact_id"]))
    if "row" in record and record["row"] is not None:
        require(type(record["row"]) is str and re.fullmatch(r"R[0-9]{2,5}", record["row"]))
    if "source" in record:
        require(type(record["source"]) is str and (record["source"] == "ad"
                or re.fullmatch(r"E(?:0[1-9]|[1-9][0-9]|[1-4][0-9]{2}|500)", record["source"])))
    classification = record.get("suggested_classification")
    if classification is not None:
        require(classification in CLASSIFICATIONS)
        if relation == "Neutral":
            require(classification in ("No Evidence", "Partial", "Transferable"))
        elif relation == "Contradicted":
            require(classification in ("Not Met", "No Evidence"))
        elif relation == "Ambiguous":
            require(classification in ("Partial", "No Evidence"))
    return {
        "verifier_kind": kind,
        "quote": quote,
        "hypothesis": hypothesis,
        "relation": relation,
        "rationale": rationale,
        "uncertainty": uncertainty,
        "confirmation_required": confirm,
        **{k: record[k] for k in ("fact_id", "job", "row", "source", "suggested_classification", "provider", "model")
           if k in record},
    }


def _validate(config, request):
    require(type(config) is dict)
    require(not (config.keys() & FORBIDDEN_CONFIG_KEYS))
    base_keys = {
        "model", "timeout_s", "max_retries", "authorized", "public_only",
        "approved_request", "max_usd_per_call", "remaining_usd", "max_calls"}
    opt_keys = {"provider", "as_of", "expires_at"}
    require(base_keys <= config.keys() <= (base_keys | opt_keys))
    if "provider" in config:
        require(config["provider"] in SUPPORTED_PROVIDERS)
    require(config["authorized"] is True and config["public_only"] is True)
    model = config["model"]
    require(type(model) is str and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,95}", model)
            and not _SECRET_MODEL.search(model))
    timeout = config["timeout_s"]
    retries = config["max_retries"]
    require(type(timeout) is int and 1 <= timeout <= 60)
    require(type(retries) is int and 0 <= retries <= 2)
    require(type(request) is dict and request.keys() == {"quote", "hypothesis"})
    require(type(config["approved_request"]) is dict and request == config["approved_request"])
    for value in request.values():
        require(type(value) is str)
        public_text(value)
        require(not _PROMPT_INJECTION.search(_guard_text(value)))
        # Additional outbound privacy exclusions (strip all permitted punctuation & Cf chars).
        compact = re.sub(r"[\s.,'’+#-]+", "", _guard_text(value))
        require(not any(word in compact for word in (
            "workright", "righttowork", "resident", "permit", "citizen", "immigration",
            "workauthori", "authorisedtowork", "authorizedtowork", "sponsor", "visa",
            "工作权", "工作资格", "永居", "居留", "公民", "国籍", "移民", "担保", "工卡")))
    plan_input = {"approved": True, "remaining": config["remaining_usd"],
                  "max_calls": config["max_calls"],
                  "quotes": [config["max_usd_per_call"]] * (1 + retries)}
    if "as_of" in config or "expires_at" in config:
        require("as_of" in config and "expires_at" in config)
        plan_input["as_of"] = config["as_of"]
        plan_input["expires_at"] = config["expires_at"]
    return gate(plan_input)


def _review(response, request, model):
    require(type(response) is dict and response.keys() == {
        "model", "quote", "hypothesis", "relation", "rationale",
        "uncertainty", "confirmation_required"})
    require(response["model"] == model)
    require(all(response[key] == value for key, value in request.items()))
    relation = response["relation"]
    require(relation in RELATIONS)
    require(type(response["confirmation_required"]) is bool)
    require(relation != "Ambiguous" or response["confirmation_required"])
    for key in ("rationale", "uncertainty"):
        require(type(response[key]) is str)
        public_text(response[key])
        require(not _PROMPT_INJECTION.search(_guard_text(response[key])))
    return {key: value for key, value in response.items() if key != "model"}


def verify_optional(config, request, transport=None):
    """Call a trusted transport(model, public_request, timeout_s) if supplied.

    max_usd is a reservation estimate, never a receipt. On uncertain failure
    retain the hold until reconciled. Never route provider output to tools,
    grant eligibility or award points from it, even when the schema passes.
    """
    result = {"mode": "STANDARD", "reason": "unavailable", "attempts": 0,
              "max_usd": None, "review": None}
    if not callable(transport):
        return result
    try:
        plan = _validate(config, request)
        if plan["decision"] != "within local cap":
            return dict(result, reason=plan.get("reason", "budget"))
        result["max_usd"] = plan["quoted_total"]
        model, timeout = config["model"], config["timeout_s"]
        payload = request.copy()
    except (ValueError, TypeError, KeyError):
        return dict(result, reason="invalid or unauthorized")
    for _ in range(1 + config["max_retries"]):
        result["attempts"] += 1
        start = monotonic()
        try:
            response = transport(model, payload.copy(), timeout)
            if monotonic() - start >= timeout:
                raise TimeoutError
        except NotDispatched:
            continue
        except TimeoutError:
            return dict(result, reason="timeout")
        except Exception:
            # Never log provider errors or retry an uncertain charge.
            return dict(result, reason="transport failure")
        try:
            review = _review(response, payload, model)
        except (ValueError, TypeError, KeyError):
            return dict(result, reason="invalid response")
        return dict(result, mode="ENHANCED", reason="advisory only", review=review)
    return result


class HostSemanticVerifier:
    """Default STANDARD-mode verifier: validates independent reviews executed by the host agent."""
    kind = "HostSemanticVerifier"
    mode = "STANDARD"

    def verify(self, records):
        require(isinstance(records, list) and len(records) <= 5000)
        out = []
        for r in records:
            require(isinstance(r, dict))
            out.append(validate_review_record(dict(r, verifier_kind=r.get("verifier_kind", self.kind))))
        return out


class NLISemanticVerifier:
    """Optional ENHANCED-mode NLI verifier (e.g. local/hosted mDeBERTa NLI service)."""
    kind = "NLISemanticVerifier"

    def __init__(self, transport=None):
        self.transport = transport

    def verify(self, config, request):
        out = verify_optional(config, request, self.transport)
        out["verifier_kind"] = self.kind
        if out["review"] is not None:
            out["review"] = dict(out["review"], verifier_kind=self.kind)
        return out


class ExternalLLMSemanticVerifier:
    """Optional ENHANCED-mode external LLM verifier (OpenAI/Claude/Gemini/DeepSeek/custom)."""
    kind = "ExternalLLMSemanticVerifier"

    def __init__(self, transport=None):
        self.transport = transport

    def verify(self, config, request):
        out = verify_optional(config, request, self.transport)
        out["verifier_kind"] = self.kind
        if out["review"] is not None:
            out["review"] = dict(out["review"], verifier_kind=self.kind)
        return out

import math


CORE_KEYS = frozenset("kind job row source quote subject scope polarity period certainty review value".split())
OPT_KEYS = frozenset("fact_id location classification relation".split())
ALL_FACT_TYPES = frozenset({
    "RequirementEvidence", "SkillClaim", "ExperienceClaim", "EmploymentDuration",
    "EducationClaim", "QualificationClaim", "CertificationClaim",
    "AvailabilityConstraint", "WorkRightsConstraint", "SponsorshipPolicy",
    "LocationConstraint", "SalaryConstraint", "SemanticConflict", "UncertaintyRecord",
    "SemanticEvidence", "EligibilityCondition",
})
CLAIM_KINDS = {
    "technical": ("SkillClaim", "CertificationClaim", "QualificationClaim"),
    "experience": ("ExperienceClaim", "SkillClaim"),
    "education": ("EducationClaim", "QualificationClaim", "CertificationClaim", "SemanticEvidence"),
    "projects": ("SemanticEvidence", "SkillClaim", "ExperienceClaim"),
    "constraint": ("AvailabilityConstraint", "LocationConstraint", "SalaryConstraint",
                   "QualificationClaim", "CertificationClaim", "SemanticEvidence"),
}
FLAGS = ("SemanticConflict", "UncertaintyRecord")
POLICIES = ("Available", "Unavailable", "Conditional", "Preferred", "Unknown")
PERIODS = ("all", "semester", "holiday", "past", "present", "future", "unknown")
CERTAINTIES = ("Confirmed", "Contradicted", "Partial", "Unknown", "Needs clarification")
GATE_ORDER = ("Denial", "Hold", "Policy review", "Scoped", "Verify")
NUMBERS = "zero one two three four five six seven eight nine ten".split()
MAX_CORRECTIONS = 2

_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_WORD_RE = re.compile(r"[a-z]+")
_DEC_RE = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,6})?")
_FID_RE = re.compile(r"F[0-9]{2,5}")
_RID_SEM_RE = re.compile(r"R[0-9]{2,5}")
_CTRL_SEM_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")
_SEM_SECTIONS = ("technical", "projects", "education", "experience", "credentials", "publications", "other")
_MONTH_PATS = ("", r"jan(?:uary)?", r"feb(?:ruary)?", r"mar(?:ch)?", r"apr(?:il)?", "may",
               r"jun(?:e)?", r"jul(?:y)?", r"aug(?:ust)?", r"sep(?:t(?:ember)?)?",
               r"oct(?:ober)?", r"nov(?:ember)?", r"dec(?:ember)?")


def _sem_require(test):
    if not test:
        raise ValueError("Check semantic facts against the original passages")


def _sem_unique(pairs):
    obj = dict(pairs)
    _sem_require(len(obj) == len(pairs))
    return obj


def _sem_bad_const(_):
    raise ValueError("Invalid JSON constant")


def _sem_escalate(check, gate):
    """Monotonic gate escalation: Hold/Denial can never be downgraded to Verify."""
    if not gate:
        return
    cur = check.get("gate")
    if cur is None or GATE_ORDER.index(gate) < GATE_ORDER.index(cur):
        check["gate"] = gate


def _sem_safe_str(val, limit=500):
    _sem_require(type(val) is str and 0 < len(val.strip()) <= len(val) <= limit
                 and not _CTRL_SEM_RE.search(val)
                 and not any(unicodedata.category(c) == "Cf" for c in val))
    _sem_require(not _PROMPT_INJECTION.search(_guard_text(val)))
    return val.strip()


def anchored(n, quote):
    """E-class numeric anchor check: verify reported number exists in source quote."""
    text = unicodedata.normalize("NFKC", quote).casefold()
    dn = Decimal(str(n))
    if dn in map(Decimal, _NUM_RE.findall(text)):
        return True
    if dn < 11 and dn == int(dn):
        idx = int(dn)
        if NUMBERS[idx] in _WORD_RE.findall(text):
            return True
        if "零一二三四五六七八九十"[idx] in text:
            return True
        if idx == 2 and ("两" in text or "兩" in text):
            return True
    return False


def duration(value, quote):
    _sem_require(list(value) in (["years"], ["months"]))
    key, n = next(iter(value.items()))
    _sem_require(type(n) is int and 0 < n <= 1200 and anchored(n, quote))
    low = unicodedata.normalize("NFKC", quote).casefold()
    _sem_require(any(unit in low for unit in
                     (("year", "yr", "年") if key == "years" else ("month", "mo", "月"))))
    return n * (12 if key == "years" else 1)


def confirmed(f):
    return f["certainty"] == "Confirmed" and f["polarity"] == "positive" and not f["review"]


def _valid_date_token(text):
    if text is None or text == "present":
        return True
    _sem_require(isinstance(text, str) and len(text) in (4, 7, 10))
    parts = text.split("-")
    _sem_require([len(v) for v in parts] == [4, 2, 2][:len(parts)]
                 and all(v.isascii() and v.isdigit() for v in parts))
    nums = tuple(map(int, parts))
    _sem_require(nums[0] > 0 and (len(nums) == 1 or 1 <= nums[1] <= 12))
    if len(nums) == 3:
        date(*nums)
    return True


def _date_anchored(token, nq):
    if token is None or token == "present" or token in nq:
        return True
    parts = [int(p) for p in token.split("-")]
    y = parts[0]
    if len(parts) == 1:
        return bool(re.search(rf"(?<!\d){y}(?!\d)", nq))
    m, mon = parts[1], _MONTH_PATS[parts[1]]
    sep = r"(?:[.,]?\s+|[-/])"
    if len(parts) == 2:
        pats = (rf"(?<!\d){y}[-./]0?{m}(?!\d)", rf"(?<!\d)0?{m}[-./]{y}(?!\d)",
                rf"(?<!\d){y}\s*年\s*0?{m}\s*月", rf"(?<!\d){y}{sep}{mon}\.?(?![a-z])",
                rf"(?<![a-z]){mon}{sep}(?:[0-3]?\d(?:st|nd|rd|th)?,?\s+)?{y}(?!\d)")
    else:
        d = parts[2]
        pats = (rf"(?<!\d){y}[-./]0?{m}[-./]0?{d}(?!\d)",
                rf"(?<!\d)(?:0?{d}[-./]0?{m}|0?{m}[-./]0?{d})[-./]{y}(?!\d)",
                rf"(?<!\d){y}\s*年\s*0?{m}\s*月\s*0?{d}\s*[日号]",
                rf"(?<!\d)0?{d}(?:st|nd|rd|th)?{sep}{mon}{sep}{y}(?!\d)",
                rf"(?<![a-z]){mon}{sep}0?{d}(?:st|nd|rd|th)?,?\s+{y}(?!\d)")
    return any(re.search(p, nq, re.I) for p in pats)


def elapsed(facts, as_of=None, commercial=True):
    """Unified deterministic interval union via intervals.py; never invent dates."""
    spans, longest = [], 0
    for f in facts:
        v, q = f["value"], f["quote"]
        nq = unicodedata.normalize("NFKC", q)
        if "start" in v and "end" in v:
            _sem_require(set(v) <= {"start", "end", "relevant", "commercial"})
            start, end = v["start"], v["end"]
            _valid_date_token(start)
            _valid_date_token(end)
            if start is not None:
                _sem_require(_date_anchored(start, nq))
            if end is not None and end != "present":
                _sem_require(_date_anchored(end, nq))
            # Reject inverted explicit dates regardless of confirmation status
            if start and end and end != "present" and len(start) == len(end):
                _sem_require(start < end)
                # Keep order check for pure YYYY-MM pairs when both occur once
                if len(start) == 7 and nq.count(start) == 1 and nq.count(end) == 1:
                    _sem_require(nq.find(start) < nq.find(end))
            rel = v.get("relevant", True)
            com = v.get("commercial", True)
            _sem_require(type(rel) is bool and type(com) is bool)
            if confirmed(f):
                spans.append(dict(start=start, end=end, relevant=rel, commercial=com))
            else:
                # Validate calendar bounds even when unconfirmed (rejects 2020-99-99)
                experience_months([dict(start=start, end=end, relevant=False, commercial=False)], as_of=as_of)
        else:
            n = duration(v, q)
            if confirmed(f):
                longest = max(n, longest)
    if spans:
        # Reject future dates on pure legacy YYYY-MM spans
        m = experience_months(spans, as_of=as_of, relevant=True, commercial=commercial)
        if m is None:
            return None
        return max(longest, m)
    return longest


def _quantities(quote, units):
    text = unicodedata.normalize("NFKC", quote).casefold()
    pattern = r"(\d+(?:\.\d+)?|" + "|".join(NUMBERS) + r")\s*-?\s*(?:" + units + ")"
    return [Decimal(n if n[0].isdigit() else NUMBERS.index(n)) for n in re.findall(pattern, text)]


def _to_interval_spec(f):
    """Convert either native or legacy AvailabilityConstraint value to intervals.py spec."""
    v, q = f["value"], f["quote"]
    low = unicodedata.normalize("NFKC", q).casefold()
    if v.keys() & {"weekly_hours", "fortnightly_hours", "hours_per_day", "hours_per_shift"}:
        unit_key = next(k for k in ("weekly_hours", "fortnightly_hours", "hours_per_day", "hours_per_shift") if k in v)
        raw = v[unit_key]
        nums = [raw.get("min"), raw.get("max")] if isinstance(raw, dict) else [raw]
        for n in nums:
            if n is not None:
                _sem_require(type(n) in (int, float) and math.isfinite(n) and anchored(n, q))
        for count_key in ("days_per_week", "shifts_per_week"):
            if v.get(count_key) is not None:
                _sem_require(type(v[count_key]) is int and anchored(v[count_key], q))
        spec = dict(v)
        spec.setdefault("period", f["period"] if f["period"] in ("all", "semester", "holiday", "unknown") else "unknown")
        weekly_hours(spec)
        return spec, unit_key, spec.get("days_per_week") or spec.get("shifts_per_week")
    # Legacy backward-compatible structured form {"unit","min","max","count"}
    _sem_require({"min", "max", "unit"} <= v.keys() <= {"min", "max", "unit", "count"})
    unit, count = v["unit"], v.get("count")
    _sem_require(unit in ("shift", "day", "week", "month", "fortnight"))
    hours = _quantities(q, r"hours?|hrs?|小时|h(?![a-z])")
    _sem_require(hours)
    counts = {"shift": _quantities(q, r"shifts?|班"), "day": _quantities(q, r"days?|天")}
    has_per_unit = any(tok in low for tok in ("per shift", "per day", "/shift", "/day", "每班", "每天"))
    has_week_unit = any(tok in low for tok in ("per week", "/week", "/wk", "a week", "each week", "weekly", "每周", "周工时"))
    distributed = unit == "week" and has_week_unit and not has_per_unit
    _sem_require(distributed or all(not nums or unit == k for k, nums in counts.items()))
    for label, markers in {"fortnight": ("fortnight", "两周", "2 weeks", "two weeks"),
                           "month": ("month", "每月")}.items():
        if any(tok in low for tok in markers):
            _sem_require(unit == label)
    if unit in ("shift", "day"):
        _sem_require("count" in v)
        if count is not None:
            _sem_require(type(count) is int and 1 <= count <= (7 if unit == "day" else 168)
                         and counts[unit] == [count])
    else:
        _sem_require(count is None)
    bounds = []
    for key in ("min", "max"):
        raw = v[key]
        if raw is None:
            bounds.append(None)
        else:
            _sem_require(isinstance(raw, str) and _DEC_RE.fullmatch(raw))
            n = Decimal(raw)
            _sem_require(anchored(n, q) and n <= (24 if unit in ("shift", "day") else 744))
            bounds.append(n)
    lo, hi = bounds
    _sem_require(lo is None or hi is None or lo <= hi)
    if hi is not None:
        _sem_require(hi in hours)
    elif lo is not None:
        _sem_require(lo in hours)
    if unit == "month":
        return None, unit, None
    key_map = {"week": "weekly_hours", "fortnight": "fortnightly_hours",
               "day": "hours_per_day", "shift": "hours_per_shift"}
    num_lo = float(lo) if lo is not None else None
    num_hi = float(hi) if hi is not None else None
    val = num_lo if (num_lo is not None and num_lo == num_hi) else {"min": num_lo, "max": num_hi}
    spec = {key_map[unit]: val,
            "period": f["period"] if f["period"] in ("all", "semester", "holiday", "unknown") else "unknown"}
    if unit == "day":
        spec["days_per_week"] = count
    elif unit == "shift":
        spec["shifts_per_week"] = count
    weekly_hours(spec)
    return spec, unit, count


def _sem_availability(facts, check):
    mapped = []
    for f in facts:
        spec, unit, count = _to_interval_spec(f)
        mapped.append((f, spec, unit, count))
    if len(mapped) != 2 or {f["subject"] for f, *_ in mapped} != {"candidate", "employer"}:
        return "Verify"
    (a, spec_a, _, _), (b, spec_b, unit_b, count_b) = sorted(mapped, key=lambda p: p[0]["subject"])
    if not spec_a or not spec_b:
        return "Verify"
    # Never run positive-bound conflict math on negated availability clauses.
    if a["polarity"] != "positive" or b["polarity"] != "positive":
        return "Verify"
    w_b = weekly_hours(spec_b)
    if w_b == [None, None]:
        return "Verify"
    fmt = lambda x: None if x is None else (str(int(x)) if x == int(x) else str(Decimal(str(x)).normalize()))
    state = interval_availability(spec_a, spec_b)
    check["compatibility"] = state
    if unit_b != "fortnight" and "fortnightly_hours" not in spec_b:
        check["weekly"] = [fmt(x) for x in w_b]
        check["calculation"] = [unit_b, count_b]
    # Hard deterministic arithmetic conflict (including fortnightly & semester-vs-all) cannot be masked.
    if state == "Conflict":
        return "Hold"
    if not confirmed(a) or not confirmed(b) or state in ("Needs clarification", "Unknown"):
        return "Verify"
    return None


def _check_structured_claim(kind, value):
    if kind in ("EducationClaim", "QualificationClaim", "CertificationClaim"):
        _sem_require(value.keys() <= {"level", "discipline", "status", "honours", "equivalent_accredited", "meets_requirement"})
        for k in ("level", "discipline"):
            if k in value:
                _sem_safe_str(value[k], 150)
        if "status" in value:
            _sem_require(value["status"] in ("completed", "in_progress", "incomplete", "unknown"))
        for k in ("honours", "equivalent_accredited", "meets_requirement"):
            if k in value:
                _sem_require(type(value[k]) is bool)
    elif kind in ("WorkRightsConstraint", "LocationConstraint", "SalaryConstraint"):
        str_keys = {"WorkRightsConstraint": ("note",), "LocationConstraint": ("location", "arrangement", "note"),
                    "SalaryConstraint": ("currency", "note")}[kind]
        extra = ("min", "max") if kind == "SalaryConstraint" else ()
        _sem_require(value.keys() <= {"state", *str_keys, *extra})
        if "state" in value:
            _sem_require(value["state"] in ("Met", "Not Met", "Unknown", "Conditional"))
        for k in str_keys:
            if k in value:
                _sem_safe_str(value[k], 500)
        for k in extra:
            if value.get(k) is not None:
                v = value[k]
                _sem_require((type(v) in (int, float) and math.isfinite(v) and v >= 0)
                             or (type(v) is str and re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,4})?", v)))
    else:
        _sem_require(not value)


def locate(f, cv, job, rows):
    _sem_require(isinstance(f, dict) and CORE_KEYS <= f.keys() <= (CORE_KEYS | OPT_KEYS))
    _sem_require(type(f["review"]) is bool)
    if "fact_id" in f:
        _sem_require(isinstance(f["fact_id"], str) and _FID_RE.fullmatch(f["fact_id"]))
    if "location" in f:
        _sem_safe_str(f["location"], 200)
    if "relation" in f:
        _sem_require(f["relation"] in RELATIONS)
        if f["relation"] == "Ambiguous":
            _sem_require(f["review"] is True)
    if "classification" in f:
        _sem_require(f["classification"] in ("Matched", "Partial", "Transferable", "No Evidence", "Not Met"))
    _sem_require(f["period"] in PERIODS)
    _sem_require(f["polarity"] in ("positive", "negative", "unknown"))
    _sem_require(f["certainty"] in CERTAINTIES)
    _sem_require(isinstance(f["value"], dict) and isinstance(f["quote"], str) and f["quote"].strip())
    _sem_require(all(isinstance(f[k], str) for k in ("kind", "scope", "source", "subject")))
    kind, quote, src, rid, value = (f[k] for k in ("kind", "quote", "source", "row", "value"))
    _sem_require(kind in ALL_FACT_TYPES)
    if f["certainty"] in ("Partial", "Unknown", "Needs clarification") or kind in FLAGS:
        _sem_require(f["review"])
    if kind in FLAGS:
        _sem_require(not value)
    if rid is None:
        _sem_require(src == "ad" and quote in job.get("eligibility", []) and quote in job["description"])
        _sem_require(f["subject"] == "employer")
        if kind == "SponsorshipPolicy":
            _sem_require(f["scope"] == "sponsorship" and value.keys() == {"state", "role"}
                         and value["state"] in POLICIES and type(value["role"]) is bool)
            if value["state"] in ("Available", "Unavailable"):
                _sem_require(f["polarity"] == ("positive" if value["state"] == "Available" else "negative"))
        elif kind in ("WorkRightsConstraint", "EligibilityCondition"):
            _sem_require(f["scope"] == "rights")
            _check_structured_claim(kind, value)
        elif kind == "LocationConstraint":
            _sem_require(f["scope"] == "location")
            _check_structured_claim(kind, value)
        elif kind == "SalaryConstraint":
            _sem_require(f["scope"] == "salary")
            _check_structured_claim(kind, value)
        else:
            _sem_require(kind in FLAGS and f["scope"] in ("rights", "sponsorship", "location", "salary"))
        return
    _sem_require(isinstance(rid, str) and rid in rows)
    row = rows[rid]
    _sem_require(f["scope"] == row["term"] and row["term"] in row["quote"] and row["quote"] in job["description"])
    if src == "ad":
        _sem_require(f["subject"] == "employer" and quote == row["quote"])
        if kind == "RequirementEvidence":
            _sem_require(value.get("required") is row["required"] and type(row["required"]) is bool)
            if "commercial_only" in value:
                _sem_require(type(value["commercial_only"]) is bool)
            extra = {k: v for k, v in value.items() if k not in ("required", "commercial_only")}
            if extra:
                duration(extra, quote)
            return
        if kind in ("LocationConstraint", "SalaryConstraint"):
            _check_structured_claim(kind, value)
            return
    else:
        _sem_require(f["subject"] == "candidate" and src in cv and quote == cv[src]["text"])
        _sem_require(src in row.get("evidence", [f"E{row['source']:02}"]))
        if kind == "EmploymentDuration":
            _sem_require(cv[src]["section"] == "experience" and row["category"] in ("technical", "experience"))
            return
        if kind in CLAIM_KINDS[row["category"]]:
            if kind != "AvailabilityConstraint":
                _check_structured_claim(kind, value)
            return
    _sem_require(kind in FLAGS or kind == "AvailabilityConstraint" and row["category"] == "constraint")


def decide(row, facts, check, reviews_by_row=None):
    requirements = [f for f in facts if f["kind"] == "RequirementEvidence"]
    _sem_require(len(requirements) == 1)
    cited = row.get("evidence", [f"E{row['source']:02}"] if row["source"] else [])
    claims = [f for f in facts if f["kind"] in (*CLAIM_KINDS[row["category"]], "AvailabilityConstraint")
              and f["source"] != "ad"]
    durations = [f for f in facts if f["kind"] == "EmploymentDuration" and f["source"] != "ad"]
    _sem_require(set(cited) == {f["source"] for f in claims + durations})
    direct = row["status"] == "Matched"

    for f in facts:
        val, k, rel = f["value"], f["kind"], f.get("relation")
        if k in ("EducationClaim", "QualificationClaim", "CertificationClaim") and direct and val:
            _sem_require(val.get("meets_requirement") is not False
                         and val.get("status") not in ("in_progress", "incomplete", "unknown"))
        elif k in ("LocationConstraint", "SalaryConstraint"):
            st = val.get("state")
            if st == "Not Met":
                _sem_require(not direct)
                if row["required"]:
                    _sem_escalate(check, "Hold")
            elif st in ("Unknown", "Conditional"):
                _sem_require(not direct)
                _sem_escalate(check, "Verify")
        _sem_require(not (rel == "Neutral" and row["status"] == "Not Met"))
        _sem_require(not (direct and rel in ("Neutral", "Contradicted", "Ambiguous")))

    if direct:
        _sem_require(bool(claims) and all(confirmed(f) and f["kind"] not in FLAGS for f in facts))

    # Cross-check independent SemanticVerifier decisions when supplied
    row_reviews = (reviews_by_row or {}).get(row.get("id"), [])
    if row_reviews:
        relations = {r["relation"] for r in row_reviews}
        if direct and (relations != {"Supported"} or any(r["confirmation_required"] for r in row_reviews)):
            _sem_require(False)
        if row["status"] == "Not Met" and "Contradicted" not in relations:
            _sem_require(False)
        if "Contradicted" in relations:
            _sem_require(row["status"] in ("Not Met", "No Evidence"))
            if row["required"]:
                _sem_escalate(check, "Hold")
        if "Ambiguous" in relations or any(r["confirmation_required"] for r in row_reviews):
            _sem_escalate(check, "Verify")
        check["review_relations"] = sorted(relations)

    if any(f["kind"] in FLAGS or f["review"] for f in facts):
        _sem_escalate(check, "Verify")

    times = [f for f in facts if f["kind"] == "AvailabilityConstraint"]
    if times:
        _sem_escalate(check, _sem_availability(times, check))

    periods = [f for f in facts if f["kind"] == "EmploymentDuration"]
    commercial_only = requirements[0]["value"].get("commercial_only", True)
    threshold = {k: v for k, v in requirements[0]["value"].items() if k not in ("required", "commercial_only")}
    if periods or threshold:
        m = elapsed(periods, commercial=commercial_only)
        check["months"] = m
        if threshold:
            need = duration(threshold, row["quote"])
            if m is None:
                _sem_require(not direct)
                _sem_escalate(check, "Verify")
            elif m < need:
                _sem_require(not direct)
                _sem_escalate(check, "Hold" if row["status"] == "Not Met" else "Verify")


def policy(facts, rights, check, null_reviews=None):
    policies = [f for f in facts if f["kind"] == "SponsorshipPolicy"]
    relevant = [f for f in policies if f["value"]["role"]] or policies
    states = {f["value"]["state"] for f in relevant}
    clause_states = {}
    if len(states) > 1:
        check["policy"] = "Conflicting evidence"
        _sem_escalate(check, "Policy review")
        clause_states.update({p["quote"]: "Unknown" for p in policies})
    elif states:
        state = states.pop()
        check["policy"] = state
        if (state == "Unavailable" and rights.get("sponsorship") is True
                and all(not f["review"] and f["certainty"] in ("Confirmed", "Contradicted") for f in relevant)):
            _sem_escalate(check, "Denial")
            val = "Not Met"
        elif state in ("Unavailable", "Available") and rights.get("sponsorship") is False:
            val = "Matched"
        else:
            _sem_escalate(check, "Verify")
            val = "Unknown"
        clause_states.update({p["quote"]: val for p in relevant})
    if len(relevant) < len(policies) and len({p["value"]["state"] for p in policies}) > 1 and check.get("policy") == "Available":
        _sem_escalate(check, "Scoped")
        clause_states.update({p["quote"]: "Unknown" for p in policies})
    for item in facts:
        q, k, st = item["quote"], item["kind"], item["value"].get("state")
        if k in ("WorkRightsConstraint", "EligibilityCondition"):
            if st == "Not Met" or rights.get("work") is False:
                _sem_escalate(check, "Hold")
                clause_states[q] = "Not Met"
            elif st == "Met" and rights.get("work") is True and rights.get("limited_hours") is False and not item["review"]:
                clause_states[q] = "Matched"
            else:
                _sem_escalate(check, "Verify")
                clause_states[q] = "Unknown"
        elif k in ("LocationConstraint", "SalaryConstraint"):
            if st == "Not Met":
                _sem_escalate(check, "Hold")
                clause_states[q] = "Not Met"
            elif st == "Met" and not item["review"]:
                clause_states[q] = "Matched"
            else:
                _sem_escalate(check, "Verify")
                clause_states[q] = "Unknown"
    for rev in (null_reviews or []):
        _sem_escalate(check, "Hold" if rev["relation"] == "Contradicted" else
                      "Verify" if rev["relation"] == "Ambiguous" or rev["confirmation_required"] else None)
    if any(f["review"] for f in facts):
        _sem_escalate(check, "Verify")
    if clause_states:
        check["clause_states"] = clause_states


def _validate_coverage_review(cov, job, rows):
    _sem_require(isinstance(cov, dict) and {"verified", "omitted_requirements"} <= cov.keys() <=
                 {"verified", "reviewer", "total_requirements", "covered_ids", "omitted_requirements", "discrepancies", "notes"})
    _sem_require(type(cov["verified"]) is bool)
    if "reviewer" in cov:
        _sem_require(cov["reviewer"] in ("HostLLM", "HostSemanticVerifier", "ExternalLLMSemanticVerifier"))
    if "notes" in cov:
        _sem_safe_str(cov["notes"], 1500)
    omitted = cov["omitted_requirements"]
    _sem_require(isinstance(omitted, list) and len(omitted) <= 60)
    for item in omitted:
        _sem_require(isinstance(item, dict) and item.keys() == {"quote", "category", "required", "reason"}
                     and _sem_safe_str(item["quote"], 1500) in job["description"]
                     and item["category"] in ("technical", "experience", "projects", "education", "constraint", "eligibility")
                     and type(item["required"]) is bool)
        _sem_safe_str(item["reason"], 500)
    total = cov.get("total_requirements")
    if total is not None:
        _sem_require(type(total) is int and len(rows) + len(omitted) <= total <= 120)
    if "covered_ids" in cov:
        cids = cov["covered_ids"]
        _sem_require(isinstance(cids, list) and len(set(cids)) == len(cids) and set(cids) <= set(rows))
    if "discrepancies" in cov:
        _sem_require(isinstance(cov["discrepancies"], list))
        for d in cov["discrepancies"]:
            _sem_safe_str(d, 500)
    complete = (cov["verified"] and not omitted and not cov.get("discrepancies")
                and (total is None or total == len(rows))
                and ("covered_ids" not in cov or set(cov["covered_ids"]) == set(rows)))
    return dict(verified=cov["verified"], complete=complete, omitted_requirements=omitted,
                discrepancies=cov.get("discrepancies", []), total_requirements=total,
                assessed_count=len(rows), coverage_ratio=(round(len(rows) / total, 4) if cov["verified"] and total else None),
                final_score_determinable=complete)


def _validate_corrections(corrections, job_count):
    _sem_require(isinstance(corrections, list) and len(corrections) <= MAX_CORRECTIONS * job_count)
    per_job = {}
    for entry in corrections:
        _sem_require(isinstance(entry, dict) and {"attempt", "reason", "resolved"} <= entry.keys()
                     <= {"attempt", "reason", "resolved", "job", "row"})
        _sem_safe_str(entry["reason"], 500)
        _sem_require(type(entry["resolved"]) is bool)
        if "job" in entry:
            _sem_require(type(entry["job"]) is int and 1 <= entry["job"] <= job_count)
            j = entry["job"]
        else:
            _sem_require(job_count == 1)
            j = 1
        if "row" in entry and entry["row"] is not None:
            _sem_require(isinstance(entry["row"], str) and _RID_SEM_RE.fullmatch(entry["row"]))
        seq = per_job.setdefault(j, [])
        seq.append(entry["attempt"])
        _sem_require(type(entry["attempt"]) is int and entry["attempt"] == len(seq) and len(seq) <= MAX_CORRECTIONS)
    return corrections


def shared(packet):
    allowed_top = {"provider", "input", "facts", "reviews", "coverage_reviews", "corrections"}
    _sem_require(isinstance(packet, dict) and {"provider", "input", "facts"} <= packet.keys() <= allowed_top)
    _sem_require(packet["provider"] == "HostLLM")
    data, facts = packet["input"], packet["facts"]
    _sem_require(isinstance(facts, list) and 0 < len(facts) <= 5000)
    _sem_require({"cv", "jobs"} <= data.keys() <= {"cv", "jobs", "priorities", "rights"})
    _sem_require(isinstance(data["cv"], list) and 0 < len(data["cv"]) <= 500)
    _sem_require(isinstance(data["jobs"], list) and 0 < len(data["jobs"]) <= 50)
    cv = {f"E{i:02}": p for i, p in enumerate(data["cv"], 1)}
    _sem_require(all(isinstance(p, dict) and p.get("id", key) == key
                     and isinstance(p.get("text"), str) and 0 < len(p["text"].strip()) <= len(p["text"]) <= 4000
                     and p.get("section") in _SEM_SECTIONS
                     for key, p in cv.items()))
    rights = data.get("rights", {})
    _sem_require(isinstance(rights, dict) and rights.keys() <= {"work", "sponsorship", "limited_hours"}
                 and all(v is None or type(v) is bool for v in rights.values()))
    prefs = data.get("priorities", [])
    allowed = "salary location remote progression stack graduate hours learning stability".split()
    _sem_require(isinstance(prefs, list) and all(p in allowed for p in prefs) and len(set(prefs)) == len(prefs))
    _sem_require(all(isinstance(f, dict) and type(f.get("job")) is int and 1 <= f["job"] <= len(data["jobs"])
                     for f in facts))
    if "reviews" in packet:
        _sem_require(isinstance(packet["reviews"], list) and len(packet["reviews"]) <= 5000)
    if "coverage_reviews" in packet:
        _sem_require(isinstance(packet["coverage_reviews"], dict))
    if "corrections" in packet:
        _validate_corrections(packet["corrections"], len(data["jobs"]))
    return data, facts, cv


def compile_facts(packet):
    try:
        with localcontext(Context(prec=28)):
            return compile_checked(packet)
    except (TypeError, KeyError, AttributeError, IndexError, ArithmeticError, ValueError):
        raise ValueError("Check semantic facts against the original passages") from None


def _ground_review(rev, cv, job, rows, fact_by_id):
    rid = rev.get("row")
    src = rev.get("source")
    fid = rev.get("fact_id")
    if fid is not None:
        _sem_require(fid in fact_by_id)
        f = fact_by_id[fid]
        if rid is not None:
            _sem_require(f["row"] == rid)
    if rid is not None:
        _sem_require(rid in rows)
        row = rows[rid]
        row_ev = row.get("evidence", [f"E{row['source']:02}"] if row["source"] else [])
        if row_ev:
            # Reviews of cited candidate rows MUST cite one of the row's evidence passages verbatim
            # (or exact ad quote only when explicitly reviewing the ad fact with source="ad").
            if src == "ad":
                _sem_require(rev["quote"] == row["quote"])
            else:
                _sem_require(src in row_ev and rev["quote"] == cv[src]["text"])
        else:
            # No Evidence row: review may cite the verbatim CV passage (explaining Neutral/absence)
            # or the exact ad requirement quote, never an arbitrary 1-char substring.
            if src == "ad":
                _sem_require(rev["quote"] == row["quote"])
            elif src is not None:
                _sem_require(src in cv and (rev["quote"] == cv[src]["text"]
                                            or (len(rev["quote"]) >= 8 and rev["quote"] in cv[src]["text"])))
            else:
                _sem_require(rev["quote"] == row["quote"]
                             or any(rev["quote"] == p["text"] for p in cv.values()))
    else:
        elig_set = set(job.get("eligibility", []))
        if src == "ad":
            _sem_require(rev["quote"] in elig_set or rev["quote"] == job["description"])
        elif src is not None:
            _sem_require(src in cv and rev["quote"] == cv[src]["text"])
        else:
            _sem_require(rev["quote"] in elig_set or rev["quote"] == job["description"]
                         or any(rev["quote"] == p["text"] for p in cv.values()))


def compile_checked(packet):
    data, facts, cv = shared(packet)
    raw_reviews = packet.get("reviews", [])
    validated_reviews = []
    for r in raw_reviews:
        _sem_require(isinstance(r, dict))
        vr = validate_review_record(r)
        if len(data["jobs"]) > 1:
            _sem_require("job" in vr)
        validated_reviews.append(vr)
    cov_map = packet.get("coverage_reviews", {})
    output, checks = [], []
    forbidden_job_keys = {"semantic_gate", "eligibility_gate", "eligibility_states", "score",
                          "sponsorship_policy", "coverage_summary", "semantic_reviewed", "reviewed_rows"}
    for i, job in enumerate(data["jobs"], 1):
        _sem_require(isinstance(job, dict) and not (job.keys() & forbidden_job_keys))
        _sem_require(isinstance(job.get("requirements"), list))
        for row in job["requirements"]:
            _sem_require(isinstance(row, dict))
            _sem_require(row.keys() <= set("id category term quote required source status reason evidence review compatibility".split()))
            _sem_require(row["status"] in ("Matched", "Partial", "No Evidence", "Transferable", "Not Met"))
            _sem_require(type(row["source"]) is int and 0 <= row["source"] <= len(cv))
        rows = {r.get("id", f"R{n:02}"): dict(r, id=r.get("id", f"R{n:02}"))
                for n, r in enumerate(job["requirements"], 1)}
        _sem_require(len(rows) == len(job["requirements"]) <= 60)
        groups = {key: [] for key in [None, *rows]}
        fact_by_id = {}
        for f in facts:
            if f["job"] == i:
                locate(f, cv, job, rows)
                fid = f.get("fact_id")
                if fid is not None:
                    _sem_require(fid not in fact_by_id)
                    fact_by_id[fid] = f
                groups[f["row"]].append(f)
        _sem_require(set(job.get("eligibility", [])) == {f["quote"] for f in groups[None] if f["kind"] not in FLAGS})
        _sem_require(any(groups.values()))
        reviews_by_row = {}
        job_revs = []
        for rev in validated_reviews:
            if rev.get("job", 1) == i:
                _ground_review(rev, cv, job, rows, fact_by_id)
                reviews_by_row.setdefault(rev.get("row"), []).append(rev)
                job_revs.append(rev)
        gates, elig_gates = set(), set()
        replacements = {}
        for key, group in groups.items():
            if key is None and not group and not reviews_by_row.get(None):
                continue
            check = dict(job=i, row=key)
            if key is None:
                policy(group, data.get("rights", {}), check, reviews_by_row.get(None))
                if check.get("gate"):
                    elig_gates.add(check["gate"])
                    gates.add(check["gate"])
            else:
                decide(rows[key], group, check, reviews_by_row)
                compat = check.get("compatibility")
                row_rels = set(check.get("review_relations", []))
                if compat == "Conflict":
                    replacements[key] = dict(rows[key], compatibility="Conflict", status="Not Met", review="VALID")
                elif (compat == "Compatible" and check.get("gate") is None
                      and rows[key].get("review", "VALID") == "VALID"
                      and rows[key]["status"] != "Not Met"
                      and not (row_rels & {"Neutral", "Contradicted", "Ambiguous"})):
                    replacements[key] = dict(rows[key], compatibility="Compatible", status="Matched")
                elif check.get("gate") == "Verify" and rows[key]["status"] in ("Partial", "No Evidence"):
                    replacements[key] = dict(rows[key], review="NEEDS_CLARIFICATION")
                if check.get("gate"):
                    # Optional-row Ambiguous/confirmation_required still requires verification
                    if rows[key]["required"] or check["gate"] == "Verify":
                        gates.add(check["gate"])
            checks.append(check)
        result = dict(job, requirements=[replacements.get(k, row) for k, row in rows.items()])
        if str(i) in cov_map or i in cov_map:
            cov_obj = cov_map.get(str(i), cov_map.get(i))
            cov_summary = _validate_coverage_review(cov_obj, job, rows)
            result["coverage_summary"] = cov_summary
            if not cov_summary["final_score_determinable"]:
                gates.add("Verify")
        if job_revs:
            result["semantic_reviewed"] = True
            result["reviewed_rows"] = sorted(
                k for k, revs in reviews_by_row.items()
                if k is not None and revs and {r["relation"] for r in revs} == {"Supported"}
                and not any(r["confirmation_required"] for r in revs))
        if elig_gates:
            result["eligibility_gate"] = next(g for g in GATE_ORDER if g in elig_gates)
        if gates:
            result["semantic_gate"] = next(g for g in GATE_ORDER if g in gates)
        elig_check = next((c for c in checks if c["job"] == i and c["row"] is None), None)
        if elig_check and "policy" in elig_check:
            result["sponsorship_policy"] = elig_check["policy"]
        if elig_check and "clause_states" in elig_check:
            result["eligibility_states"] = elig_check["clause_states"]
        output.append(result)
    out = dict(input=dict(data, jobs=output), checks=checks)
    if "corrections" in packet:
        out["corrections"] = packet["corrections"]
    return out


def compile_batch(packet):
    """Keep job numbers stable. Per-job isolation covers facts, reviews and coverage_reviews."""
    try:
        data, facts, _ = shared(packet)
    except (KeyError, TypeError, AttributeError):
        raise ValueError("Invalid shared semantic input") from None
    jobs = data["jobs"]
    if len(jobs) <= 1:
        return compile_facts(packet)
    raw_reviews = packet.get("reviews", [])
    # Reviews in a multi-job batch MUST declare a valid integer job index (prevents silent cross-job leakage)
    for r in raw_reviews:
        _sem_require(isinstance(r, dict) and type(r.get("job")) is int and 1 <= r["job"] <= len(jobs))
    cov_map = packet.get("coverage_reviews", {})
    output, checks, issues = [], [], []
    for i, job in enumerate(jobs, 1):
        local = [dict(f, job=1) for f in facts if f["job"] == i]
        local_revs = [dict(r, job=1) for r in raw_reviews if r["job"] == i]
        sub = dict(provider=packet["provider"], input=dict(data, jobs=[job]), facts=local)
        if local_revs:
            sub["reviews"] = local_revs
        if str(i) in cov_map or i in cov_map:
            sub["coverage_reviews"] = {"1": cov_map.get(str(i), cov_map.get(i))}
        try:
            result = compile_facts(sub)
            output.extend(result["input"]["jobs"])
            checks.extend(dict(c, job=i) for c in result["checks"])
        except ValueError:
            output.append(None)
            issues.append(dict(input_index=i, error="invalid_semantic_job"))
    out = dict(input=dict(data, jobs=output), checks=checks, issues=issues)
    if "corrections" in packet:
        out["corrections"] = packet["corrections"]
    return out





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



"""CareerPilot 2.0 Hybrid AI Architecture Engine (zero complex natural-language semantic regex).

Pipeline:
  Raw Input -> Input Normalization -> Host LLM Structured Facts -> Independent Semantic Review
  -> Independent Requirement Coverage Review -> Deterministic Python Engine (intervals + math_score)
  -> Eligibility Assessment -> Preference Ranking -> 6-Dimension Separated Output.

Supports STANDARD mode (zero third-party runtime dependencies, no external API keys) and
optional ENHANCED mode (via providers.py with explicit consent, budget caps & safe fallback).
"""



def _run_optional_verifier(public_requests, verifier_cfg, transport):
    """Run optional NLI or external LLM verifier on explicitly approved public snippets only.

    Never auto-fabricates approved_request, never sends CV passages (source E01..),
    tracks cumulative budget/call caps, and halts immediately on uncertain charges (timeout/transport).
    """
    status = {"mode": "STANDARD", "reason": "no_external_verifier", "advisory_count": 0,
              "attempts": 0, "reserved_usd": "0", "pending_hold_usd": "0", "advisories": []}
    if not verifier_cfg or transport is None or not public_requests:
        return status
    if not isinstance(verifier_cfg, dict):
        return dict(status, reason="invalid or unauthorized")
    kind = verifier_cfg.get("verifier_kind", "ExternalLLMSemanticVerifier")
    adapter = NLISemanticVerifier(transport) if kind == "NLISemanticVerifier" else ExternalLLMSemanticVerifier(transport)
    # Require explicit pre-approved request(s); NEVER auto-approve arbitrary review items.
    approved_list = verifier_cfg.get("approved_requests")
    single_approved = verifier_cfg.get("approved_request")
    if approved_list is None and single_approved is None:
        return dict(status, reason="invalid or unauthorized")
    try:
        remaining_usd = Decimal(str(verifier_cfg["remaining_usd"]))
        remaining_calls = int(verifier_cfg["max_calls"])
        if type(verifier_cfg["max_calls"]) is not int or remaining_calls < 1:
            return dict(status, reason="budget")
    except Exception:
        return dict(status, reason="invalid or unauthorized")
    base_cfg = {k: v for k, v in verifier_cfg.items()
                if k not in ("verifier_kind", "approved_requests", "approved_request")}
    reserved_total = Decimal(0)
    pending_hold = Decimal(0)
    any_enhanced = False
    last_reason = "unavailable"
    for req in public_requests:
        if remaining_calls <= 0:
            last_reason = "call limit"
            break
        matched_approved = None
        if single_approved is not None and req == single_approved:
            matched_approved = single_approved
        elif isinstance(approved_list, list) and req in approved_list:
            matched_approved = req
        if matched_approved is None:
            last_reason = "invalid or unauthorized"
            continue
        cfg = dict(base_cfg, approved_request=matched_approved,
                   remaining_usd=format(remaining_usd, "f"), max_calls=remaining_calls)
        res = adapter.verify(cfg, req)
        status["advisories"].append(res)
        status["attempts"] += res["attempts"]
        if res["max_usd"] is not None:
            hold = Decimal(res["max_usd"])
            reserved_total += hold
            remaining_usd = max(Decimal(0), remaining_usd - hold)
            remaining_calls = max(0, remaining_calls - max(1, res["attempts"]))
        if res["mode"] == "ENHANCED":
            any_enhanced = True
            status["advisory_count"] += 1
            last_reason = "advisory_verified"
        else:
            last_reason = res["reason"]
            if res["reason"] in ("timeout", "transport failure"):
                if res["max_usd"] is not None:
                    pending_hold += Decimal(res["max_usd"])
                # Halt immediately on uncertain charge to avoid double-billing or runaway retries.
                break
    status["reserved_usd"] = format(reserved_total, "f")
    status["pending_hold_usd"] = format(pending_hold, "f")
    if any_enhanced and pending_hold == 0:
        status["mode"] = "ENHANCED"
        status["reason"] = "advisory_verified"
    elif any_enhanced and pending_hold > 0:
        status["mode"] = "STANDARD"
        status["reason"] = "partial_with_uncertain_charge"
    else:
        status["mode"] = "STANDARD"
        status["reason"] = last_reason
    return status


def _apply_hybrid_gates(report, job_index, raw_packet, checks, optional_status):
    """Apply tri-level verification, coverage & correction gates BEFORE ranking."""
    job_checks = [c for c in checks if c["job"] == job_index]
    is_single = len(raw_packet["input"]["jobs"]) == 1
    raw_reviews = [r for r in raw_packet.get("reviews", [])
                   if (r.get("job", 1) if is_single else r.get("job")) == job_index]
    cov_map = raw_packet.get("coverage_reviews", {})
    has_cov = str(job_index) in cov_map or job_index in cov_map
    cov_summary = report.get("requirement_completeness") or {
        "verified": False,
        "complete": False,
        "omitted_requirements": [],
        "discrepancies": [],
        "total_requirements": None,
        "assessed_count": len(report.get("matrix", [])),
        "coverage_ratio": None,
        "final_score_determinable": False,
    }
    matrix = report.get("matrix", [])
    scored_rows = [r for r in matrix if r["category"] in ("technical", "experience", "projects", "education")]
    substantive_rows = [r for r in matrix if r["status"] in ("Matched", "Not Met", "Partial", "Transferable")]
    reviewed_rows = {r.get("row") for r in raw_reviews if r.get("row")}
    all_substantive_reviewed = (
        (bool(raw_reviews) and all(r.get("id") in reviewed_rows for r in substantive_rows))
        if substantive_rows else bool(has_cov)
    )

    tri_level = {
        "structure_valid": True,
        "citations_grounded": True,
        "semantically_verified": all_substantive_reviewed,
        "coverage_verified": bool(has_cov and cov_summary.get("verified")),
    }
    evidence_sufficiency = {
        "cited": report.get("coverage", {}).get("cited", 0),
        "total_scored": len(scored_rows),
        "independent_reviews_count": len(raw_reviews),
        "relations": sorted({r["relation"] for r in raw_reviews}),
        "all_substantive_reviewed": all_substantive_reviewed,
        "sufficient": tri_level["semantically_verified"] and not report.get("unverified"),
    }
    corrections = [c for c in raw_packet.get("corrections", [])
                   if (c.get("job", 1) if is_single else c.get("job")) == job_index]
    # Only pause if max attempts reached AND the latest attempt still did not resolve the conflict.
    unresolved_after_max = (
        len(corrections) >= MAX_CORRECTIONS and not corrections[-1].get("resolved", False)
    )

    final_determinable = (
        tri_level["semantically_verified"]
        and tri_level["coverage_verified"]
        and bool(cov_summary.get("final_score_determinable"))
        and not unresolved_after_max
    )
    if not has_cov:
        cov_summary = dict(cov_summary, final_score_determinable=False)
    if not final_determinable:
        if report.get("score") is not None:
            report["assessed_score"] = report["score"]
        report["score"] = None
        report["verification_gate"] = True

    tier, reason, checks_list = prioritise(report, raw_packet["input"].get("rights", {}))
    if not tri_level["semantically_verified"] and substantive_rows:
        msg = "Independent semantic review required before accepting substantive claims"
        if msg not in checks_list:
            checks_list.append(msg)
        if tier in ("Consider", "Insufficient data"):
            tier, reason = "Verify", "Confirm before applying"
    if not tri_level["coverage_verified"]:
        msg = "Independent JD requirement coverage review required"
        if msg not in checks_list:
            checks_list.append(msg)
        if tier in ("Consider", "Insufficient data"):
            tier, reason = "Verify", "Confirm before applying"
    if unresolved_after_max:
        msg = "Unresolved semantic conflict after maximum 2 correction attempts; user clarification required"
        if msg not in checks_list:
            checks_list.append(msg)
        if tier not in ("Hold", "Invalid"):
            tier, reason = "Verify", "Paused pending user clarification"

    if tier in ("Hold", "Verify"):
        report["recommendation"] = reason
    report.update(
        input_index=job_index,
        priority=tier,
        rationale=reason,
        checks=checks_list,
        verification=tri_level,
        evidence_sufficiency=evidence_sufficiency,
        requirement_completeness=cov_summary,
        final_score_determinable=final_determinable,
        semantic_checks=job_checks,
        corrections={
            "attempts": len(corrections),
            "max_attempts": MAX_CORRECTIONS,
            "paused_for_clarification": unresolved_after_max,
            "log": corrections,
        },
        execution_mode=optional_status["mode"],
        optional_verifier={
            "mode": optional_status["mode"],
            "reason": optional_status["reason"],
            "advisory_count": optional_status["advisory_count"],
            "attempts": optional_status["attempts"],
            "reserved_usd": optional_status["reserved_usd"],
            "pending_hold_usd": optional_status["pending_hold_usd"],
        },
    )
    return report


def run_hybrid(packet, *, single=False, verifier_config=None, transport=None):
    """Execute the full Hybrid AI workflow with per-job isolation and post-gate ranking."""
    with localcontext(Context(prec=28)):
        compiled = compile_facts(packet) if single else compile_batch(packet)
        validated = validate(compiled["input"], isolate=not single)
        # Only forward explicitly public, non-CV snippets from VALID jobs to optional external verifier.
        valid_indices = {idx for idx, job in enumerate(validated["jobs"], 1) if job is not None}
        is_single = len(validated["jobs"]) == 1
        public_reqs = []
        for rev in packet.get("reviews", []):
            jidx = rev.get("job", 1) if is_single else rev.get("job")
            if jidx in valid_indices and rev.get("source") == "ad":
                public_reqs.append({"quote": rev["quote"], "hypothesis": rev["hypothesis"]})
        optional_status = _run_optional_verifier(public_reqs, verifier_config, transport)

        results, issues = [], []
        rights = validated["rights"]
        for index, job in enumerate(validated["jobs"], 1):
            try:
                _sem_require(job is not None)
                rep = evaluate(job, rights)
            except ValueError:
                if single or len(validated["jobs"]) < 2:
                    raise
                issues.append(dict(
                    input_index=index, priority="Invalid", rank=None, score=None,
                    error="invalid_job", checks=["Check fields, evidence and conditions"],
                    execution_mode=optional_status["mode"], final_score_determinable=False,
                ))
                continue
            results.append(_apply_hybrid_gates(rep, index, packet, compiled["checks"], optional_status))

        # Sort AFTER applying all tri-level verification, coverage and correction gates!
        ranked = sort_evaluated(results, issues, rights, validated.get("priorities", []))
        if single:
            _sem_require(len(ranked) == 1)
            return ranked[0]
        return ranked


if __name__ == "__main__":
    try:
        single_mode = sys.argv[1:2] == ["--single"]
        if single_mode:
            sys.argv.pop(1)
        _sem_require(len(sys.argv) <= 2)
        if len(sys.argv) == 2 and sys.argv[1] != "-":
            with open(sys.argv[1], "rb") as stream:
                raw = stream.read(4000001)
        else:
            raw = sys.stdin.buffer.read(4000001)
        _sem_require(len(raw) <= 4000000)
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_sem_unique,
                         parse_constant=_sem_bad_const)
        print(json.dumps(run_hybrid(obj, single=single_mode), indent=2, allow_nan=False))
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, OSError):
        print("Invalid hybrid semantic input. Check citations, reviews and structured facts.", file=sys.stderr)
        raise SystemExit(2)
