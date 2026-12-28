"""Offline adapter for host-transcribed public results and local spending checks."""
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


if __name__ == "__main__":
    try:
        raw = sys.stdin.buffer.read(4000001)
        require(len(raw) <= 4000000)
        print(json.dumps(process(json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique))))
    except (ValueError, RecursionError, OSError):
        print("Invalid input. Replace sensitive or unsupported fields with safe public values.", file=sys.stderr)
        raise SystemExit(2)
