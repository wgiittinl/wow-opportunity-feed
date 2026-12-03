import datetime as dt, unittest, source_registry
UTC = dt.timezone.utc
class RegistryTests(unittest.TestCase):
    def test_tier_cooldown_cap_and_quarantine(self):
        now = dt.datetime(2026, 12, 3, 15, 0, tzinfo=UTC)
        srcs = [
            {"id": "s3", "tier": "tier_3_longtail", "url": "https://example.org/3"},
            {"id": "s1", "tier": "tier_1_core", "url": "https://example.org/1"},
            {"id": "s_cd", "tier": "tier_1_core", "url": "https://example.org/cd", "health": {"cooldownUntil": "2026-12-03T18:00:00Z"}},
        ]
        batch = source_registry.select_batch(srcs, now, max_sources=5)
        self.assertEqual([x["id"] for x in batch], ["s1", "s3"])
        capped = source_registry.apply_per_source_cap([{"source": "a"}, {"source": "a"}, {"source": "b"}], default_cap=1)
        self.assertEqual(len(capped), 2)
        h = srcs[1]
        for _ in range(3):
            h = source_registry.update_source_health(h, False, 404, 120, 0, now)
        self.assertEqual(h["health"]["status"], "quarantined")
if __name__ == "__main__": unittest.main()
