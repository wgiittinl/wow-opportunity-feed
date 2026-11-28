import unittest,datetime as dt
from deadline_intelligence import description_date,vet
import registry
import live_jobs
from unittest.mock import patch
NOW=dt.datetime(2026,11,28,tzinfo=dt.timezone.utc)
HTML='<h3>Application Deadline</h3><p>04 December 2026. Rolling recruitment.</p>'
def row(content=HTML):return {'id':1,'absolute_url':'https://job-boards.greenhouse.io/oneacrefundnigeria/jobs/1','content':content}
def rec():return {'countries':['Nigeria'],'deadline':None,'eligibility':'Check official conditions.'}
def org(i=1,code='NG',domain='school.edu.ng'):
 return {'id':f'https://ror.org/0{i:08d}','status':'active','names':[{'types':['ror_display'],'value':f'School {i}'}],'links':[{'type':'website','value':'https://'+domain}],'locations':[{'geonames_details':{'country_code':code}}],'types':['education']}
class Intelligence(unittest.TestCase):
 def test_date(self):self.assertEqual(description_date(HTML),(dt.date(2026,12,4),False))
 def test_escaped(self):self.assertEqual(description_date('&lt;p&gt;Application Deadline: 4th December 2026&lt;/p&gt;')[0],dt.date(2026,12,4))
 def test_conflict(self):self.assertEqual(description_date(HTML+'Application Deadline: 5 December 2026'),(None,True))
 def test_not_deadline(self):self.assertEqual(description_date('Interview date 4 December 2026'),(None,False))
 def test_invalid(self):self.assertEqual(description_date('Application Deadline 31 February 2027'),(None,True))
 def test_vet(self):self.assertEqual(vet(row(),rec(),NOW,row())['deadlineDate'],'2026-12-04')
 def test_expiry(self):self.assertIsNone(vet(row(),rec(),NOW+dt.timedelta(days=8),row()))
 def test_wrong_detail(self):self.assertIsNone(vet(row(),rec(),NOW,{**row(),'id':2}))
 def test_conflict_detail(self):self.assertIsNone(vet(row(),rec(),NOW,row('Application Deadline 8 December 2026')))
 def test_timezone(self):self.assertIsNone(vet(row(),{**rec(),'countries':['Kenya']},NOW,row())['deadline'])
 def test_registry_dedupe(self):self.assertEqual(registry.build([org(),org(2)])['candidates'],1)
 def test_registry_priority(self):self.assertEqual(registry.build([org(1,'US','one.edu'),org(2)],1)['records'][0]['countries'],['NG'])
 def test_registry_not_active(self):self.assertEqual(registry.build([org()])['activeAdded'],0)
 def test_bad_site(self):
  for s in ['http://127.0.0.1','http://x.local','https://user@a.edu','file:///tmp/test']:self.assertIsNone(registry.site(s))
 def test_scale(self):
  r=registry.build([org(i,'NG' if i<=50 else 'US',f'school{i}.edu') for i in range(1,12001)]);self.assertEqual(r['candidates'],10000);self.assertEqual(r['nigeria'],50)
 def test_inactive(self):self.assertIsNone(registry.candidate({**org(),'status':'inactive'}))
 def test_board_integration(self):
  item={**row(),'title':'Finance Analyst','location':{'name':'Minna, Nigeria'}}
  src=('greenhouse','oneacrefundnigeria','One Acre Fund - Nigeria')
  with patch.object(live_jobs,'request',side_effect=[{'jobs':[item],'meta':{'total':1}},item]) as call:
   result=live_jobs.fetch_board(src,NOW)
   self.assertEqual(result[0]['deadlineDate'],'2026-12-04')
   self.assertEqual(call.call_count,2)
   self.assertTrue(call.call_args_list[0].args[0].endswith('?content=true'))
 def test_malformed_detail(self):self.assertIsNone(vet(row(),rec(),NOW,[]))
 def test_timestamp_conflict(self):self.assertIsNone(vet(row(),{**rec(),'deadline':'2026-12-06T10:00:00Z'},NOW,row()))
 def test_board_failure(self):
  item={**row(),'title':'Finance Analyst','location':{'name':'Minna, Nigeria'}}
  with patch.object(live_jobs,'request',side_effect=[{'jobs':[item]},OSError()]):
   with self.assertRaises(ValueError):live_jobs.fetch_board(('greenhouse','oneacrefundnigeria','One Acre Fund'),NOW)
if __name__=='__main__':unittest.main()
