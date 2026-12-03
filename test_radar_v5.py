import datetime as dt, unittest, radar_v5
UTC = dt.timezone.utc
class RadarV5Tests(unittest.TestCase):
    def test_gate1_blocks_fee_scam(self):
        now = dt.datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
        rows = [{"id": "s1", "title": "Clerk", "organization": "Org", "url": "https://boards.greenhouse.io/org/jobs/1", "eligibility": "Pay registration fee first"}, {"id": "g1", "title": "Senior Cloud Engineer", "organization": "Paystack", "url": "https://boards.greenhouse.io/paystack/jobs/2", "location": "Lagos, Nigeria", "countries": ["Nigeria"], "mode": "Hybrid", "deadline": "2026-12-06T12:00:00Z"}]
        r = radar_v5.verify_and_rank(rows, now)
        self.assertEqual([x["id"] for x in r["items"]], ["g1"])
        self.assertTrue(r["items"][0]["deadlineMeta"]["closingSoon"])
        self.assertEqual(r["stats"]["quarantined"], 1)
    def test_429_transient_keeps_job(self):
        now = dt.datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
        r = radar_v5.verify_and_rank([{"id": "j1", "title": "AI Engineer", "organization": "Moniepoint", "url": "https://boards.greenhouse.io/moniepoint/jobs/3", "location": "Remote Worldwide", "mode": "Remote", "source": "moniepoint"}], now, {"moniepoint": 429})
        self.assertEqual(len(r["items"]), 1)
        self.assertTrue(r["items"][0]["transientDegraded"])
        self.assertEqual(r["items"][0]["remoteScope"], "Worldwide Remote")
    def test_dedup_and_pages(self):
        now = dt.datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
        rows = [{"id": "a", "title": "Product Designer", "organization": "Flutterwave", "url": "https://boards.greenhouse.io/fw/jobs/1", "location": "Lagos", "countries": ["Nigeria"], "mode": "Remote", "source": "fw"}, {"id": "b", "title": "Product Designer", "organization": "Flutterwave", "url": "https://boards.greenhouse.io/fw/jobs/2", "location": "Lagos", "countries": ["Nigeria"], "mode": "Remote", "source": "jobberman"}, {"id": "e", "title": "Talent Pool", "organization": "Other", "url": "https://boards.greenhouse.io/other/jobs/3", "location": "London", "countries": ["United Kingdom"], "mode": "On-site", "source": "other"}]
        r = radar_v5.verify_and_rank(rows, now)
        self.assertEqual(len(r["items"]), 2)
        self.assertEqual(r["items"][0]["sourceCount"], 2)
        p = radar_v5.partition_feeds(r["items"], max_primary=1, page_size=1)
        self.assertEqual(p["counts"], {"primary": 1, "otherTotal": 1, "otherPages": 1})
if __name__ == "__main__": unittest.main()
