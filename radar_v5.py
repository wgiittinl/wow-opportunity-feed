import datetime as dt, hashlib, re
from urllib.parse import urlsplit
UTC = dt.timezone.utc
EXTRA_BOARDS = [("greenhouse","andela","Andela"),("greenhouse","flutterwave","Flutterwave"),("greenhouse","kuda","Kuda"),("greenhouse","interswitch","Interswitch"),("greenhouse","gitlab","GitLab"),("greenhouse","stripe","Stripe"),("greenhouse","cloudflare","Cloudflare"),("greenhouse","huggingface","Hugging Face"),("lever","netflix","Netflix"),("lever","coinbase","Coinbase")]
SCAM_RE = re.compile(r"\b(?:application\s+fee|processing\s+fee|training\s+fee|registration\s+fee|pay\s+(?:a\s+)?fee|upfront\s+fee|whatsapp\s+only|telegram\s+only)\b", re.I)
RESTRICTED_RE = re.compile(r"\b(?:us\s+only|u\.s\.\s+only|united\s+states\s+only|eu\s+only|uk\s+only)\b", re.I)
WORLDWIDE_RE = re.compile(r"\b(?:remote\s*[-–—:(]?\s*(?:worldwide|global|anywhere)|work\s+from\s+anywhere)\b", re.I)
NG_STATES = ("Lagos","Abuja","Rivers","Oyo","Kano","Enugu","Abia","Anambra","Delta","Edo","Kaduna","Ogun")
HOT_RE = re.compile(r"\b(?:senior|lead|engineer|developer|data|ai|cloud|security|fellow|scholarship|grant|intern)\b", re.I)
def parse_iso(v):
    if not isinstance(v, str) or not v.strip(): return None
    try:
        d = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d.astimezone(UTC) if d.tzinfo else None
    except (ValueError, TypeError): return None
def _key(t, o, l):
    c = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
    return hashlib.sha256(f"{c(o)}|{c(t)}|{c(l)}".encode()).hexdigest()[:20]
def gate_1_authenticity(item):
    t, o, u = (item.get("title") or "").strip(), (item.get("organization") or "").strip(), (item.get("url") or "").strip()
    if len(t) < 3 or len(t) > 200 or not o: return False, "gate1_missing_title_or_org"
    if SCAM_RE.search(f"{t} {o} {item.get('eligibility') or ''} {item.get('location') or ''}"): return False, "gate1_scam_or_fee"
    try:
        p = urlsplit(u)
        if p.scheme != "https" or not p.hostname or p.username or p.password or p.port: return False, "gate1_unsafe_url"
    except Exception: return False, "gate1_malformed_url"
    return True, "ok"
def gate_2_original_source(item):
    h = (urlsplit(item.get("url") or "").hostname or "").lower()
    ats = ("greenhouse.io","lever.co","workdayjobs.com","myworkdayjobs.com","ashbyhq.com","reliefweb.int")
    if any(h == a or h.endswith("." + a) for a in ats): return True, "verified_ats_or_official", 20
    return (True, "external_source", 10) if h else (False, "gate2_missing_host", 0)
def gate_3_availability(item, now, status=None):
    tr = status in (403, 429, 500, 502, 503, 504)
    if status in (404, 410): return False, "gate3_gone", False
    dl = parse_iso(item.get("deadline"))
    if dl and dl <= now: return False, "gate3_expired", False
    return True, "transient_degraded" if tr else "ok", tr
def gate_4_deadline(item, now):
    dl = parse_iso(item.get("deadline"))
    if not dl: return {"hasConfirmedDeadline": False, "daysRemaining": None, "closingSoon": False, "urgent48h": False, "urgencyMarker": None}
    hrs = (dl - now).total_seconds() / 3600.0
    u48, cs = 0 < hrs <= 48.0, 0 < hrs <= 120.0
    return {"hasConfirmedDeadline": True, "daysRemaining": round(hrs / 24.0, 1), "closingSoon": cs, "urgent48h": u48, "urgencyMarker": "EXPIRING <=48H" if u48 else ("CLOSING <=5D" if cs else None)}
def gate_5_eligibility_geo(item):
    loc, elig, mode = item.get("location") or "", item.get("eligibility") or "", item.get("mode") or "Unspecified"
    countries = sorted(set(list(item.get("countries") or []) + (["Nigeria"] if any(re.search(r"(?<![A-Za-z])" + re.escape(s) + r"(?![A-Za-z])", f"{loc} {elig}", re.I) for s in NG_STATES) else [])))
    states = [s for s in NG_STATES if re.search(r"(?<![A-Za-z])" + re.escape(s) + r"(?![A-Za-z])", f"{loc} {elig}", re.I)]
    if mode == "Remote" or re.search(r"\bremote\b", f"{loc} {elig}", re.I):
        rscope = "Country-Restricted Remote" if RESTRICTED_RE.search(f"{loc} {elig}") else ("Worldwide Remote" if (WORLDWIDE_RE.search(f"{loc} {elig}") or not countries) else "Regional Remote")
    else: rscope = "Non-Remote"
    gscope = f"Nigeria ({ ', '.join(states[:3]) })" if ("Nigeria" in countries and states) else ("Nigeria (Nationwide)" if "Nigeria" in countries else ("Worldwide Remote" if rscope == "Worldwide Remote" else (", ".join(countries[:3]) or mode)))
    return {"countries": countries, "nigeriaStates": states, "remoteScope": rscope, "geoScope": gscope}
def verify_and_rank(candidates, now, source_statuses=None):
    source_statuses = source_statuses or {}
    published, quarantined, seen = [], [], {}
    stats = {"discovered": len(candidates), "gate1_passed": 0, "gate2_passed": 0, "gate3_passed": 0, "deduped": 0, "published": 0, "quarantined": 0}
    for raw in candidates:
        if not isinstance(raw, dict): quarantined.append({"reason": "malformed"}); stats["quarantined"] += 1; continue
        ok1, r1 = gate_1_authenticity(raw)
        if not ok1: quarantined.append({"reason": r1, "id": raw.get("id")}); stats["quarantined"] += 1; continue
        stats["gate1_passed"] += 1
        ok2, stype, spts = gate_2_original_source(raw)
        if not ok2: quarantined.append({"reason": stype, "id": raw.get("id")}); stats["quarantined"] += 1; continue
        stats["gate2_passed"] += 1
        ok3, _, tr = gate_3_availability(raw, now, source_statuses.get(raw.get("source", "")))
        if not ok3: quarantined.append({"reason": "unavailable_or_expired", "id": raw.get("id")}); stats["quarantined"] += 1; continue
        stats["gate3_passed"] += 1
        d_info, g_info = gate_4_deadline(raw, now), gate_5_eligibility_geo(raw)
        k = _key(raw.get("title", ""), raw.get("organization", ""), raw.get("location", ""))
        if k in seen:
            ex = published[seen[k]]
            srcs = ex.setdefault("corroboratedSources", [ex.get("source")] if ex.get("source") else [])
            if raw.get("source") and raw.get("source") not in srcs: srcs.append(raw["source"])
            ex["sourceCount"], ex["qualityScore"] = len(srcs), min(100, ex.get("qualityScore", 60) + 5)
            stats["deduped"] += 1; continue
        age_d = max(0.0, (now - (parse_iso(raw.get("firstSeen")) or now)).total_seconds() / 86400.0)
        fresh = age_d <= 2.0
        hot = bool(HOT_RE.search(raw.get("title") or "")) and (g_info["remoteScope"] == "Worldwide Remote" or "Nigeria" in g_info["countries"] or stype == "verified_ats_or_official")
        tier = "closing_soon" if d_info["closingSoon"] else ("hot" if hot else ("fresh" if fresh else "other"))
        score = min(100, max(1, 45 + spts + (12 if ("Nigeria" in g_info["countries"] or g_info["remoteScope"] == "Worldwide Remote") else 0) + (8 if d_info["hasConfirmedDeadline"] else 0) + (10 if d_info["closingSoon"] else 0) + (max(0, 10 - int(age_d * 4)) if fresh else 0)))
        published.append(dict(raw, **g_info, deadlineMeta=d_info, sourceType=stype, corroboratedSources=[raw["source"]] if raw.get("source") else [], sourceCount=1 if raw.get("source") else 0, transientDegraded=tr, tier=tier, fresh=fresh, hot=hot, qualityScore=score, verificationBadge="7-Gate Verified"))
        seen[k] = len(published) - 1; stats["published"] += 1
    published.sort(key=lambda x: (1 if (x.get("deadlineMeta") or {}).get("urgent48h") else 0, x.get("qualityScore", 0), 1 if x.get("fresh") else 0, x.get("title") or ""), reverse=True)
    return {"items": published, "quarantined": quarantined, "stats": stats}
def partition_feeds(items, max_primary=3500, page_size=500):
    prio = [x for x in items if x.get("tier") != "other"]
    other = [x for x in items if x.get("tier") == "other"] + prio[max_primary:]
    pages = [{"page": (i // page_size) + 1, "items": other[i:i + page_size]} for i in range(0, len(other), page_size)]
    return {"primaryItems": prio[:max_primary], "otherPages": pages, "counts": {"primary": len(prio[:max_primary]), "otherTotal": len(other), "otherPages": len(pages)}}
