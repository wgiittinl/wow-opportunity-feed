import datetime as dt, unittest, news_v5
UTC = dt.timezone.utc
class NewsV5Tests(unittest.TestCase):
    def test_breaking_and_archive_pagination(self):
        now = dt.datetime(2026, 12, 3, 15, 0, tzinfo=UTC)
        rows = [
            {"id": "n1", "title": "OpenAI launches new reasoning model for global developers", "url": "https://openai.com/news/model", "publishedAt": "2026-12-03T12:00:00Z", "source": "OpenAI"},
            {"id": "n2", "title": "NASA JPL releases orbital climate dataset", "url": "https://www.jpl.nasa.gov/news/orb", "publishedAt": "2026-11-10T10:00:00Z", "source": "NASA JPL"},
            {"id": "old", "title": "Ancient item past 60 days", "url": "https://example.org/old", "publishedAt": "2026-08-01T00:00:00Z", "source": "Org"},
        ]
        res = news_v5.verify_news_items(rows, now)
        self.assertEqual(len(res["items"]), 1)
        self.assertTrue(res["items"][0]["breaking"])
        self.assertTrue(res["items"][0]["whyItMatters"])
        self.assertEqual(res["counts"]["archived"], 1)
        self.assertEqual(res["counts"]["archivePages"], 1)
    def test_rejects_unsafe_or_future_items(self):
        now = dt.datetime(2026, 12, 3, 15, 0, tzinfo=UTC)
        rows = [
            {"id": "f1", "title": "Future item", "url": "https://example.org/f", "publishedAt": "2026-12-03T18:00:00Z", "source": "Org"},
            {"id": "u1", "title": "Insecure link", "url": "http://example.org/u", "publishedAt": "2026-12-03T10:00:00Z", "source": "Org"},
        ]
        res = news_v5.verify_news_items(rows, now)
        self.assertEqual(len(res["items"]), 0)
        self.assertEqual(len(res["rejected"]), 2)
if __name__ == "__main__": unittest.main()
