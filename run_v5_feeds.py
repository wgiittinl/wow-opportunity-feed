#!/usr/bin/env python3
import datetime as dt
import json
from pathlib import Path
import radar_v5
import source_registry

UTC = dt.timezone.utc

def load_caps(registry_path="sources_registry.json", default_cap=25):
    caps = {}
    p = Path(registry_path)
    if not p.exists():
        return caps
    reg = json.loads(p.read_text(encoding="utf-8"))
    for s in reg:
        if isinstance(s, dict):
            cap = int(s.get("maxItemsPerRun", default_cap))
            if s.get("name"):
                caps[s["name"].strip().lower()] = cap
            if s.get("id"):
                caps[s["id"].split(":", 1)[-1].strip().lower()] = cap
    return caps

def main(feed_path="feed.json", registry_path="sources_registry.json", out_dir="v5_out", default_cap=25):
    now = dt.datetime.now(UTC)
    data = json.loads(Path(feed_path).read_text(encoding="utf-8"))
    raw_items = data.get("items") or []
    caps = load_caps(registry_path=registry_path, default_cap=default_cap)
    capped = source_registry.apply_per_source_cap(raw_items, default_cap=default_cap, source_caps=caps)
    res = radar_v5.verify_and_rank(capped, now)
    part = radar_v5.partition_feeds(res["items"])
    out = Path(out_dir)
    out.mkdir(exist_ok=True)
    payload = {
        "generatedAt": now.isoformat(),
        "rawCount": len(raw_items),
        "cappedCount": len(capped),
        "stats": res["stats"],
        "counts": part["counts"],
    }
    (out / "telemetry.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return len(capped), res["stats"], part["counts"]

if __name__ == "__main__":
    c_len, stats, counts = main()
    print("Capped:", c_len, "Stats:", stats, "Counts:", counts)
