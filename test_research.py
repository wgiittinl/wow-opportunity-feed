import unittest, tempfile, json
from datetime import datetime, timezone
from pathlib import Path
from research import make_candidate, collect, save, clean, classify, exact_deadline, relief_candidate
NOW=datetime(2026,11,28,tzinfo=timezone.utc)
def hit(**kw): return dict(id='123',title='Africa development grant',agency='Agency',number='TEST',oppStatus='posted',closeDate='05/31/2027') | kw
def detail(**kw): return dict(id=123,opportunityTitle='Africa development grant',synopsis=dict(agencyName='Agency',responseDate='May 31, 2027 12:00:00 AM EDT',awardFloor='5000000',awardCeiling='50000000',applicantTypes=[{'description':'Nonprofits'}],applicantEligibilityDesc='See full announcement')) | kw
class Tests(unittest.TestCase):
    def test_valid(self):
        c,r=make_candidate(hit(),detail(),NOW); self.assertEqual(r,'accepted'); self.assertIn('REVIEW REQUIRED',c['body']); self.assertEqual(c['url'],'https://www.grants.gov/search-results-detail/123')
    def test_expired(self): self.assertEqual(make_candidate(hit(closeDate='01/01/2026'),detail(),NOW)[1],'expired_or_same_day')
    def test_same_day(self): self.assertIsNone(make_candidate(hit(closeDate='11/28/2026'),detail(),NOW)[0])
    def test_closed(self): self.assertIsNone(make_candidate(hit(oppStatus='closed'),detail(),NOW)[0])
    def test_missing_date(self): self.assertIsNone(make_candidate(hit(closeDate=''),detail(),NOW)[0])
    def test_mismatch(self): self.assertEqual(make_candidate(hit(closeDate='06/01/2027'),detail(),NOW)[1],'conflicting_deadline')
    def test_id(self): self.assertIsNone(make_candidate(hit(),detail(id=999),NOW)[0])
    def test_military(self): self.assertIsNone(make_candidate(hit(),detail(opportunityTitle='Africa Army research'),NOW)[0])
    def test_relevance(self): self.assertIsNone(make_candidate(hit(),detail(opportunityTitle='General health'),NOW)[0])
    def test_html(self): self.assertEqual(clean('<p>Hello</p><script>bad</script><b>world</b>'),'Hello world')
    def test_duplicate(self):
        def api(e,p): return {'hitCount':1,'oppHits':[hit()]} if e=='search2' else detail()
        r=collect(api,NOW); self.assertEqual(r['uniqueHits'],1); self.assertEqual(len(r['items']),1); self.assertFalse(r['partial'])
    def test_pagination(self):
        calls=[]
        def api(e,p):
            if e=='fetchOpportunity': return detail()
            calls.append(p['startRecordNum']); return {'hitCount':21,'oppHits':[hit()]}
        collect(api,NOW); self.assertIn(20,calls)
    def test_total_failure(self):
        def api(e,p): raise TimeoutError('test')
        with self.assertRaises(RuntimeError): collect(api,NOW)
    def test_partial_preserves_existing(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'old.json'; p.write_text('old')
            with self.assertRaises(RuntimeError): save({'partial':True,'items':[{}]},p)
            self.assertEqual(p.read_text(),'old')
    def test_empty_success(self):
        r=collect(lambda e,p:{'hitCount':0,'oppHits':[]},NOW)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'out.json'; save(r,p); self.assertEqual(json.loads(p.read_text())['items'],[])
    def test_import_size_and_fields(self):
        c,_=make_candidate(hit(),detail(),NOW)
        self.assertTrue({'title','organization','date','url','body'}.issubset(c)); self.assertLessEqual(len(c['body']),2400)
    def test_classification_unknown_scope(self):
        c=classify('Nigeria agriculture', '', 'Nonprofits; small businesses')
        self.assertEqual(c['sector'],'Agriculture'); self.assertEqual(c['audience'],'Unspecified'); self.assertEqual(c['scope'],'Unverified')
    def test_eastern_deadline(self):
        self.assertEqual(exact_deadline('May 31, 2027 12:00:00 AM EDT').isoformat(),'2027-05-31T04:00:00+00:00')
        self.assertIsNone(exact_deadline('May 31, 2027 12:00:00 AM EST'))
    def test_relief_job(self):
        f={'status':'published','date':{'closing':'2027-05-31T12:00:00Z'},'url':'https://reliefweb.int/job/123/test','country':[{'name':'Nigeria'}],'source':[{'name':'Agency'}],'title':'Job','type':[{'name':'Internship'}]}
        c=relief_candidate({'fields':f},NOW); self.assertEqual(c['category'],'Internship'); self.assertEqual(c['scope'],'Unverified')
        f['url']='https://evil.example/job/123'; self.assertIsNone(relief_candidate({'fields':f},NOW))
    def test_relief_expired(self):
        self.assertIsNone(relief_candidate({'fields':{'status':'expired'}},NOW))
if __name__=='__main__': unittest.main()
