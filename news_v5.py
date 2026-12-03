import datetime as dt, hashlib, re
from urllib.parse import urlsplit
UTC = dt.timezone.utc
TOPIC_RULES = [
    ("AI & digital technology", re.compile(r"\b(?:ai|artificial intelligence|llm|model|gpu|cloud|quantum|software|chip|semiconductor)\b", re.I)),
    ("Cybersecurity", re.compile(r"\b(?:cyber|breach|ransomware|vulnerability|zero-day|malware|advisory|cisa|nist)\b", re.I)),
    ("Deals & investment", re.compile(r"\b(?:funding|raises?|investment|invests?|merger|acquisition|grant|ipo|billion|million)\b", re.I)),
    ("Science & health", re.compile(r"\b(?:nasa|esa|jpl|space|orbit|mars|clinical|health|vaccine|science|research|preprint)\b", re.I)),
    ("Policy & regulation", re.compile(r"\b(?:antitrust|competition|regulator|regulation|policy|act|compliance|ftc|cma)\b", re.I)),
]
def parse_dt(v):
    if not isinstance(v, str) or not v.strip(): return None
    try:
        d = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
        return d.astimezone(UTC) if d.tzinfo else None
    except (ValueError, TypeError): return None
def classify_topic(title, fallback="Global developments"):
    for label, pat in TOPIC_RULES:
        if pat.search(title or ""): return label
    return fallback or "Global developments"
def why_it_matters(title, topic):
    return f"Tracks {topic.lower()} shifts linked to \"{(title or '')[:90]}\" so builders and learners can spot emerging skills and market moves early."
def attention_score(title, pub_dt, now):
    age_h = max(0.0, (now - pub_dt).total_seconds() / 3600.0)
    recency = max(0.0, 55.0 - (age_h / 24.0) * 6.0)
    impact = 25.0 if re.search(r"\b(?:ai|billion|launch|breakthrough|grant|security|space|africa|nigeria)\b", title or "", re.I) else 10.0
    return int(min(100, max(5, round(recency + impact))))
def verify_news_items(rows, now, max_live_age_days=14, archive_days=60):
    accepted, rejected, seen = [], [], set()
    for r in (rows or []):
        if not isinstance(r, dict): rejected.append({"reason": "malformed"}); continue
        title, url, src = (r.get("title") or "").strip(), (r.get("url") or "").strip(), (r.get("source") or "").strip()
        pub = parse_dt(r.get("publishedAt"))
        if not title or len(title) > 240 or not src or not pub:
            rejected.append({"reason": "missing_fields_or_date", "title": title[:60]}); continue
        if pub > now + dt.timedelta(minutes=5):
            rejected.append({"reason": "future_timestamp", "title": title[:60]}); continue
        age_days = (now - pub).total_seconds() / 86400.0
        if age_days > archive_days:
            rejected.append({"reason": "beyond_60d_retention", "title": title[:60]}); continue
        try:
            u = urlsplit(url)
            if u.scheme != "https" or not u.hostname or u.username or u.password or u.port:
                rejected.append({"reason": "unsafe_url", "title": title[:60]}); continue
        except Exception:
            rejected.append({"reason": "bad_url", "title": title[:60]}); continue
        key = hashlib.sha256(f"{url.lower()}|{title.lower()}".encode()).hexdigest()[:20]
        if key in seen: rejected.append({"reason": "duplicate", "title": title[:60]}); continue
        seen.add(key)
        topic = classify_topic(title, r.get("category"))
        breaking = age_days <= 1.5 and bool(re.search(r"\b(?:launch(?:es)?|announces?|unveils?|breakthrough|alert|advisory|raises?|billion)\b", title, re.I))
        accepted.append({
            "id": r.get("id") or key[:16], "title": title, "url": url,
            "publishedAt": pub.isoformat().replace("+00:00", "Z"), "source": src,
            "category": topic, "breaking": breaking, "verified": True, "publicationAuthorized": True,
            "attentionScore": attention_score(title, pub, now),
            "whyItMatters": why_it_matters(title, topic),
            "liveEligible": age_days <= max_live_age_days,
        })
    accepted.sort(key=lambda x: (1 if x["breaking"] else 0, x["attentionScore"], x["publishedAt"]), reverse=True)
    live_items = [x for x in accepted if x["liveEligible"]][:30]
    archive_items = [x for x in accepted if not x["liveEligible"] or x not in live_items]
    pages = [{"page": (i // 20) + 1, "items": archive_items[i:i + 20]} for i in range(0, len(archive_items), 20)]
    return {"items": live_items, "archivePages": pages, "rejected": rejected, "counts": {"live": len(live_items), "archived": len(archive_items), "archivePages": len(pages), "rejected": len(rejected)}}
