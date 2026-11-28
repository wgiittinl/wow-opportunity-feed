import unittest,datetime as dt
from hot_sources import parse,mark_first_seen
NOW=dt.datetime(2026,11,28,12,tzinfo=dt.timezone.utc)
HTML='<h1>2026 Recruitment Exercise</h1><p>Click here to apply now</p><p>Applications close on Wednesday, 9 December 2026.</p>'
class Hot(unittest.TestCase):
 def test_date_only(self):
  x=parse(HTML,NOW)[0];self.assertEqual(x['deadlineDate'],'2026-12-09');self.assertEqual(x['deadline'],'2026-12-09T23:00:00Z');self.assertEqual(x['countries'],['Nigeria'])
 def test_expired(self):self.assertEqual(parse(HTML,dt.datetime(2026,12,9,23,tzinfo=dt.timezone.utc)),[])
 def test_missing(self):
  with self.assertRaises(ValueError):parse('<h1>Recruitment</h1>',NOW)
 def test_conflict(self):
  with self.assertRaises(ValueError):parse(HTML+'<p>Applications close on 10 December 2026</p>',NOW)
 def test_no_apply(self):
  with self.assertRaises(ValueError):parse(HTML.replace('apply now','closed'),NOW)
 def test_migration(self):self.assertNotIn('firstSeen',mark_first_seen([{'id':'a'}],[{'id':'a'}],NOW)[0])
 def test_new(self):self.assertIn('firstSeen',mark_first_seen([{'id':'b'}],[{'id':'a'}],NOW)[0])
 def test_preserve(self):self.assertEqual(mark_first_seen([{'id':'a'}],[{'id':'a','firstSeen':'old'}],NOW)[0]['firstSeen'],'old')
