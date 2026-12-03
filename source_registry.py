import concurrent.futures as cf, datetime as dt, json, time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

UTC = dt.timezone.utc
TIER_ORDER = {"tier_1_core": 0, "tier_2_expanded": 1, "tier_3_longtail": 2}

def _now_iso(now):
    return now.astimezone(UTC).isoformat().replace("+00:00", "Z")

def _parse_iso(val):
    if not isinstance(val, str) or not val.strip():
        return None
    try:
        d = dt.datetime.fromisoformat(val.replace("Z", "+00:00"))
        return d.astimezone(UTC) if d.tzinfo else None
    except (ValueError, TypeError):
        return None

def select_batch(sources, now, max_sources=250):
    active = []
    for s in (sources or []):
        if not isinstance(s, dict):
            continue
        health = s.get("health") or {}
        if health.get("status") == "quarantined":
            continue
        cd = _parse_iso(health.get("cooldownUntil"))
        if cd and cd > now:
            continue
        active.append(s)
    active.sort(key=lambda x: (
        TIER_ORDER.get(x.get("tier") or "tier_3_longtail", 9),
        (x.get("health") or {}).get("consecutiveFailures", 0),
        x.get("id") or "",
    ))
    return active[:max(1, int(max_sources))]

def apply_per_source_cap(items, default_cap=25, source_caps=None):
    caps = source_caps or {}
    counts = {}
    kept = []
    for item in (items or []):
        src = str((item or {}).get("source") or "unknown")
        limit = int(caps.get(src, default_cap))
        used = counts.get(src, 0)
        if used < limit:
            counts[src] = used + 1
            kept.append(item)
    return kept

def update_source_health(source, ok, status_code, latency_ms, yield_count, now, quarantine_after=3):
    updated = dict(source)
    h = dict(updated.get("health") or {})
    failures = int(h.get("consecutiveFailures", 0))
    if ok:
        h.update({
            "status": "healthy",
            "consecutiveFailures": 0,
            "lastStatusCode": status_code,
            "lastSuccessAt": _now_iso(now),
            "cooldownUntil": None,
            "avgLatencyMs": int(latency_ms),
            "lastYieldCount": int(yield_count),
        })
    else:
        failures += 1
        hours = min(72, 6 * (2 ** min(failures - 1, 3)))
        status = "quarantined" if failures >= quarantine_after else "degraded"
        h.update({
            "status": status,
            "consecutiveFailures": failures,
            "lastStatusCode": status_code,
            "cooldownUntil": _now_iso(now + dt.timedelta(hours=hours)),
            "avgLatencyMs": int(latency_ms),
            "lastYieldCount": 0,
        })
    updated["health"] = h
    return updated

def _fetch_one(src, now, max_bytes=2_000_000):
    start = time.monotonic()
    url = (src.get("url") or "").strip()
    timeout = float(src.get("timeoutSec") or 8)
    try:
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname:
            raise ValueError("https_required")
        req = Request(url, headers={"User-Agent": "WOW-Radar-V5/5.0", "Accept": "application/json, application/xml, text/xml"})
        with urlopen(req, timeout=timeout) as resp:
            raw = resp.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise ValueError("payload_too_large")
            code = getattr(resp, "status", 200) or 200
        ms = int((time.monotonic() - start) * 1000)
        return update_source_health(src, True, code, ms, 0, now), raw.decode("utf-8", errors="replace"), None
    except Exception as exc:
        ms = int((time.monotonic() - start) * 1000)
        return update_source_health(src, False, None, ms, 0, now), None, str(exc)[:120]

def fetch_batch(sources, now, max_workers=16):
    results = []
    with cf.ThreadPoolExecutor(max_workers=max(1, min(int(max_workers), 32))) as pool:
        futs = [pool.submit(_fetch_one, s, now) for s in (sources or [])]
        for f in cf.as_completed(futs):
            results.append(f.result())
    return results
