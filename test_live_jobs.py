import unittest, datetime as dt
from unittest.mock import patch
import live_jobs as j
NOW=dt.datetime(2026,11,28,12,tzinfo=dt.timezone.utc)
class TestJobs(unittest.TestCase):
 def setUp(self):
  mock=patch.object(j.hot_sources,"fetch",return_value=[]);mock.start();self.addCleanup(mock.stop)
 def gh(self,**kw):return dict(id=1,title='Engineer',absolute_url='https://job-boards.greenhouse.io/moniepoint/jobs/1',location={'name':'Remote, Lagos, Nigeria'},**kw)
 def parse(self,row):return j.normalize(row,'greenhouse','moniepoint','Moniepoint',NOW)
 def test_country_remote(self):
  r=self.parse(self.gh());self.assertEqual(r['countries'],['Nigeria']);self.assertEqual(r['mode'],'Remote');self.assertIsNone(r['deadline'])
 def test_lagos_only(self):self.assertEqual(j.countries('Lagos'),['Nigeria'])
 def test_multiple_countries(self):self.assertEqual(j.countries('Nigeria, Ghana, Kenya'),['Ghana','Kenya','Nigeria'])
 def test_no_inference(self):self.assertEqual(j.countries('EMEA Remote'),[])
 def test_unsafe_url(self):
  r=self.gh();r['absolute_url']='https://malicious.example/jobs/1';self.assertIsNone(self.parse(r))
 def test_wrong_board(self):
  r=self.gh();r['absolute_url']='https://job-boards.greenhouse.io/other/jobs/1';self.assertIsNone(self.parse(r))
 def test_expiry(self):self.assertIsNone(self.parse(self.gh(applicationDeadline='2026-11-28T12:00:00Z')))
 def test_unknown_timezone(self):self.assertIsNone(self.parse(self.gh(applicationDeadline='2026-12-02'))['deadline'])
 def test_exact_deadline(self):self.assertEqual(self.parse(self.gh(applicationDeadline='2026-12-02T12:00:00+01:00'))['deadline'],'2026-12-02T11:00:00Z')
 def test_lever(self):
  r={'id':'abc','text':'Engineer','hostedUrl':'https://jobs.lever.co/aleph/abc','country':'NG','workplaceType':'hybrid','categories':{'location':'Lagos','commitment':'Full-time','allLocations':['Lagos','Ghana']}}
  o=j.normalize(r,'lever','aleph','Aleph',NOW);self.assertEqual(o['countries'],['Ghana','Nigeria']);self.assertEqual(o['mode'],'Hybrid')
 def test_incomplete_board(self):
  with patch.object(j,'request',return_value={'jobs':[self.gh()],'meta':{'total':2}}):
   with self.assertRaises(ValueError):j.fetch_board(j.SOURCES[0],NOW)
 def test_removed_job_drops(self):
  with patch.object(j,'SOURCES',[j.SOURCES[0]]),patch.object(j,'fetch_board',return_value=[]),patch.object(j,'grants',return_value=([],False)):
   self.assertEqual(j.build({'items':[self.parse(self.gh())]},NOW)['items'],[])
 def test_failed_source_preserves_recent(self):
  with patch.object(j,'SOURCES',[j.SOURCES[0]]),patch.object(j,'fetch_board',side_effect=OSError),patch.object(j,'grants',return_value=([],False)):
   old=self.parse(self.gh());data=j.build({'items':[old]},NOW);self.assertEqual(data['items'],[old]);self.assertTrue(data['sources']['moniepoint']['status'].startswith('failed'))
 def test_failed_source_hides_stale(self):
  with patch.object(j,'SOURCES',[j.SOURCES[0]]),patch.object(j,'fetch_board',side_effect=OSError),patch.object(j,'grants',return_value=([],False)):
   old=self.parse(self.gh());self.assertEqual(j.build({'items':[old]},NOW+dt.timedelta(hours=24))['items'],[])
if __name__=='__main__':unittest.main()
