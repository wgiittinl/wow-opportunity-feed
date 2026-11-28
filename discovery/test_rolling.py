import datetime as dt,unittest
import rolling as r
NOW=dt.datetime(2026,11,28,tzinfo=dt.timezone.utc)
def row(i,code='NG'):
    return {'id':f'https://ror.org/{i:09d}','domain':f'org{i}.example.org','website':f'https://org{i}.example.org/','name':f'Institution {i}','countries':[code],'state':'candidate','private':'do not copy'}
def fake(x):return {'status':'candidates_found','requests':3,'endpoints':[{'url':x['website']+'careers','categories':['jobs'],'contentState':'action_content_candidate','independentVerification':True}], 'excluded':[{'url':'same'},{'url':'same'}]}
class Tests(unittest.TestCase):
    def test_registry(self):
        rows=r.registry({'records':[row(1,'US'),row(2,'NG'),row(3,'GH')]});self.assertEqual([x['countries'][0] for x in rows],['NG','GH','US']);self.assertNotIn('private',rows[0])
    def test_duplicates(self):
        with self.assertRaises(ValueError):r.registry({'records':[row(1),row(1)]})
    def test_unsafe(self):
        x=row(1);x['website']='https://evil.org/';
        with self.assertRaises(ValueError):r.registry({'records':[x]})
    def test_resume(self):
        rows=[row(i) for i in range(1,21)];s,a=r.run(rows,{},NOW,10,fake);s,b=r.run(rows,s,NOW,10,fake);self.assertEqual((a['uniqueInstitutionsExamined'],b['uniqueInstitutionsExamined'],b['activeAdded'],b['publishedOpportunities']),(10,20,0,0));self.assertEqual(len(r.choose(rows,s,NOW,10)),0)
    def test_dedup_exclusion(self):
        x=row(1);v=r.compact(x,fake(x),NOW);self.assertEqual(v['uniqueExcluded'],1);self.assertFalse(v['endpointCandidates'][0]['independentVerification'])
    def test_robots(self):
        x=row(1);v=r.compact(x,{'status':'robots_disallowed','requests':1},NOW);self.assertIsNone(v['nextCheck']);self.assertEqual(r.choose([x],{x['id']:v},NOW+dt.timedelta(days=200),10),[])
    def test_revisit_limit(self):
        rows=[row(i) for i in range(1,21)];s,_=r.run(rows,{},NOW,10,fake);batch=r.choose(rows,s,NOW+dt.timedelta(days=8),10);self.assertEqual(sum(x['id'] in s for x in batch),2)
    def test_limits(self):
        with self.assertRaises(ValueError):r.choose([],{},NOW,11)
    def test_failure(self):
        x=row(1);v=r.compact(x,{'status':'homepage_http_522','requests':2},NOW);self.assertEqual(v['nextCheck'],(NOW+dt.timedelta(days=14)).isoformat())
if __name__=='__main__':unittest.main()
