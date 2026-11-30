#!/usr/bin/env python3
"""Bounded evidence discovery. Metadata similarity is never factual verification."""
import argparse, collections, datetime as dt, importlib.util, json, re, unittest, urllib.error
from pathlib import Path
from urllib.parse import urlsplit
UTC=dt.timezone.utc
STOP=set('the a an to of in for on with from and as at by is are was were has have had its it after before this that new first how why will can says said report reports confirms confirmed announces announced launches launched unveils unveiled'.split())

def tokens(t):return {x for x in re.findall(r'[\w]+',t.casefold()) if x not in STOP and len(x)>2}
def domain(r):
    try:return (urlsplit(r['url']).hostname or '').removeprefix('www.').lower()
    except (KeyError,ValueError,TypeError):return ''
def same_domain(a,b):return a==b or a.endswith('.'+b) or b.endswith('.'+a)
def numbers(t):return set(re.findall(r'\b\d+(?:[.,]\d+)?(?:\s*(?:million|billion|[mb]))?\b',t.casefold()))
def related(a,b):
    if not domain(a) or not domain(b) or same_domain(domain(a),domain(b)):return None
    x,y=tokens(a['title']),tokens(b['title']); common=x&y
    if len(common)<3 or len(common)/max(1,min(len(x),len(y)))<0.60:return None
    n,m=numbers(a['title']),numbers(b['title'])
    return {'title':b['title'],'url':b['url'],'source':b.get('source'), 'publishedAt':b.get('publishedAt'),'firstSeenByIndex':b.get('firstSeenByIndex'),'sharedTerms':sorted(common),'numericMismatchPossible':bool(n and m and n!=m),'possibleSyndication':x==y,'status':'related metadata; editorial independence and claims unverified'}
def query_for(r):
    # Exact phrase from title, plus event terms; never query arbitrary URLs.
    title=r['title']; words=re.findall(r'[\w]+',title)
    meaningful=[w for w in words if w.casefold() not in STOP and len(w)>2]
    if len(meaningful)<3:return None
    return ' '.join('"'+w+'"' for w in meaningful[:3])
def load_module(path):
    spec=importlib.util.spec_from_file_location('wow_v4',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def evaluate(queue, items, previous, now):
    results=[]
    for r in queue:
        remote=previous.get(r['id'],{}).get('indexResults',[])
        seen=set(); evidence=[]
        for b in list(items)+remote:
            e=related(r,b)
            if e and e['url'] not in seen:seen.add(e['url']);evidence.append(e)
        results.append({'id':r['id'],'title':r['title'],'source':r['source'],'url':r['url'],'topic':r['topic'],'query':query_for(r),'relatedMetadata':evidence[:10],'evidenceState':'related sources found; manual or further evidence review required' if evidence else 'insufficient evidence','originalDateVerified':False,'independenceVerified':False,'eventCountry':None,'publicationAuthorized':False,'indexStatus':previous.get(r['id'],{}).get('status','not searched')})
    return {'generatedAt':now.isoformat(),'scope':'metadata evidence discovery only; no factual or publication approval','queued':len(results),'withRelatedMetadata':sum(bool(r['relatedMetadata']) for r in results),'verified':0,'published':0,'items':results}
def run(directory,module,live=False):
    now=dt.datetime.now(UTC); path=directory/'global-checkpoint.json';s=module.load_state(path)
    q=json.loads((directory/'global-verification-queue.json').read_text())['items']; mempath=directory/'global-evidence-memory.json';mem=json.loads(mempath.read_text()) if mempath.exists() else {}
    provider=s.setdefault('provider',{}); cooldown=provider.get('gdeltRetryAfter',''); status='offline replay only'
    if live:
        if cooldown>now.isoformat():status='deferred: shared provider cooldown until '+cooldown
        else:
            # One request maximum, choose least-recently attempted candidate.
            eligible=[r for r in q if query_for(r) and mem.get(r['id'],{}).get('retryAfter','')<=now.isoformat()]
            eligible.sort(key=lambda r:mem.get(r['id'],{}).get('attemptedAt',''))
            if eligible:
                r=eligible[0]; entry={'attemptedAt':now.isoformat(),'retryAfter':(now+dt.timedelta(hours=12)).isoformat(),'indexResults':mem.get(r['id'],{}).get('indexResults',[])}
                try:
                    entry['indexResults']=module.GdeltClientV4()({'id':'evidence:'+r['id'],'type':'evidence','query':query_for(r),'theme':r['topic']},now);entry['status']='metadata retrieved';status='one evidence search completed'
                except Exception as e:
                    entry['status']='failed: '+type(e).__name__;status=entry['status']
                    if isinstance(e,urllib.error.HTTPError) and e.code==429:
                        try:provider['gdeltRetryAfter']=(now+dt.timedelta(seconds=module.retry_seconds(e,now,3600))).isoformat()
                        except OverflowError:provider['gdeltRetryAfter']='9999-12-31T23:59:59+00:00'
                        module.atomic_json(path,s);status='rate limited; shared cooldown saved'
                mem[r['id']]=entry;module.atomic_json(mempath,mem)
            else:status='no eligible evidence tasks'
    result=evaluate(q,s['items'].values(),mem,now);result['indexStatus']=status;module.atomic_json(directory/'global-evidence-review.json',result)
    print(json.dumps({k:v for k,v in result.items() if k!='items'},indent=2))
    for r in result['items'][:8]:print(r['evidenceState'],'|',r['title'])
    print('Saved:',directory/'global-evidence-review.json')

def tests():
    def row(t='Astrobase raises $75M to build reusable rockets',u='https://one.example/a'):return {'id':'1','title':t,'url':u,'topic':'Deals','source':'Example'}
    class T(unittest.TestCase):
        def test_related(self):self.assertIsNotNone(related(row(),row('Astrobase raises $75M for reusable rockets','https://two.example/b')))
        def test_same_domain(self):self.assertIsNone(related(row(),row(u='https://sub.one.example/b')))
        def test_unrelated(self):self.assertIsNone(related(row(),row('Unrelated holiday gifts','https://two.example/b')))
        def test_syndication(self):self.assertTrue(related(row(),row(u='https://two.example/b'))['possibleSyndication'])
        def test_conflict(self):self.assertTrue(related(row(),row('Astrobase raises $90M to build reusable rockets','https://two.example/b'))['numericMismatchPossible'])
        def test_never_approve(self):
            a=evaluate([row()],[row(u='https://two.example/b')],{},dt.datetime.now(UTC));self.assertEqual(a['verified'],0);self.assertFalse(a['items'][0]['publicationAuthorized'])
        def test_query(self):self.assertEqual(query_for(row()),'"Astrobase" "raises" "75M"')
        def test_empty(self):self.assertEqual(evaluate([],[],{},dt.datetime.now(UTC))['queued'],0)
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(T));raise SystemExit(0 if result.wasSuccessful() else 1)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--self-test',action='store_true');p.add_argument('--live',action='store_true');p.add_argument('--directory',type=Path,default=Path.home()/'wow-global-intelligence-v3');p.add_argument('--collector',type=Path);a=p.parse_args()
    if a.self_test:tests()
    collector=a.collector or next((x for x in [Path.home()/'WOW_Step122_Global_Intelligence_V4(1).py',Path.home()/'WOW_Step122_Global_Intelligence_V4.py'] if x.exists()),None)
    if not collector:raise SystemExit('V4 collector not found')
    run(a.directory,load_module(collector),a.live)
