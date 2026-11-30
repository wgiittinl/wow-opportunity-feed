#!/usr/bin/env python3
"""Publish only narrowly allowlisted, freshly source-confirmed official links.
The legacy verified flag means source metadata verification for these records,
not independent confirmation of the claims. No article bodies or images.
"""
import argparse, datetime as dt, json, re, tempfile, unittest
from pathlib import Path
from urllib.parse import urlsplit
import official_preview as official
from rank_published import rank
UTC=dt.timezone.utc
MAX_AGE=dt.timedelta(days=14)
METHOD='fresh official RSS metadata and matching HTML article title; claims not independently confirmed'
CATEGORIES={'Science & health','Policy & regulation','Business & finance','Cybersecurity','AI & digital technology','Industry & sustainability','Deals & investment'}
RISK=re.compile(r'\b(?:alleg\w*|accus\w*|reportedly|rumou?r\w*|unconfirmed|denies|claims?|lawsuit|sues?|charged|complaint|sponsored|opinion|guaranteed|settlement)\b',re.I)

def when(x):
    try:
        d=dt.datetime.fromisoformat(x.replace('Z','+00:00'))
        return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)
    except (AttributeError,ValueError,OverflowError,TypeError):return None

def valid_link(u):
    try:
        p=urlsplit(u)
        return isinstance(u,str) and len(u)<=1800 and p.scheme=='https' and bool(p.hostname) and not p.username and not p.password and not p.port and not any(ord(c)<32 for c in u) and '\\' not in u
    except (ValueError,TypeError,AttributeError):return False

def valid(r,now):
    if not isinstance(r,dict):return False
    d=when(r.get('publishedAt'))
    return bool(d and dt.timedelta(0)<=now-d<=MAX_AGE and isinstance(r.get('title'),str) and 8<=len(r['title'].strip())<=220 and isinstance(r.get('source'),str) and 0<len(r['source'])<=100 and valid_link(r.get('url')))

def source_key(r):
    return r.get('source','').split(' (',1)[0]

def allowed_event(r,source):
    t=r['title']
    if RISK.search(t) or official.EXCLUDE.search(t):return False
    # Only official actions and technical developments, not forecasts, opinion or marketing.
    if source=='NASA':return bool(re.search(r'\b(?:mission|launch\w*|research|experiment\w*|science|supplier program|mentor.protégé)\b',t,re.I) and re.search(r'\b(?:launch\w*|research|experiment\w*|enhances?|announces?|expands?|introduces?)\b',t,re.I))
    if source=='FTC':return bool(re.search(r'\b(?:finalizes?|issues?|adopts?|approves?)\b.{0,60}\b(?:order|rule|decision)\b',t,re.I) and re.search(r'\b(?:antitrust|merger|acquisition|competition|stock purchase)\b',t,re.I))
    if source=='NIST':return bool(re.search(r'\b(?:publishes?|releases?|issues?|updates?|launch\w*|announces?)\b',t,re.I) and re.search(r'\b(?:standard\w*|guidance|framework|cybersecurity|security|research|cryptograph\w*)\b',t,re.I))
    return False

def approved_official(r,now):
    if not valid(r,now):return None
    src=source_key(r)
    if src not in official.POLICY or r.get('source')!=src+' (official announcement)':return None
    if r.get('sourceMetadataConfirmed') is not True or r.get('independenceVerified') is not False or r.get('publicationAuthorized') is not False or r.get('verified') is not False:return None
    if r.get('verificationMethod')!=METHOD or r.get('reusePolicy')!=official.POLICY[src][2] or r.get('category') not in CATEGORIES:return None
    if not official.safe_article(src,r['url']) or not allowed_event(r,src):return None
    return {k:r[k] for k in ('title','url','publishedAt','category','reusePolicy','verificationMethod')} | {
        'source':src+' (source-confirmed announcement)', 'sourceMetadataConfirmed':True,
        'independenceVerified':False,'verified':True,'verificationScope':'Official publisher, date metadata and article title only; claims not independently verified',
        'publicationAuthorized':True,'approvalPolicy':'official-metadata-v1','breaking':False}

def merge(old,candidates,now):
    if not isinstance(old,dict) or not isinstance(old.get('items'),list):raise ValueError('Invalid existing public feed; refuse overwrite')
    # Preserve existing authorized, current editorial records; never promote any legacy holds.
    kept=[dict(r) for r in old['items'] if valid(r,now) and r.get('verified') is True and r.get('publicationAuthorized') is True]
    byurl={r['url'].rstrip('/'):r for r in kept}
    added=0
    for r in candidates:
        a=approved_official(r,now)
        if a is None:continue
        key=a['url'].rstrip('/')
        if key not in byurl:byurl[key]=a;added+=1
    # Keep manual selections first, cap automated source concentration at two per institution.
    manual=[r for r in byurl.values() if r.get('approvalPolicy')!='official-metadata-v1']
    auto=[r for r in byurl.values() if r.get('approvalPolicy')=='official-metadata-v1']
    auto.sort(key=lambda r:when(r['publishedAt']),reverse=True)
    count={};selected=[]
    for r in auto:
        s=source_key(r)
        if count.get(s,0)>=2:continue
        selected.append(r);count[s]=count.get(s,0)+1
    result={'items':manual+selected}
    rank(result,now)
    result['items'].sort(key=lambda r:(r.get('attentionScore',0),when(r['publishedAt'])),reverse=True)
    result['items']=result['items'][:30]
    return result, {'eligibleNew':added,'retained':len(result['items']),'expiredOrInvalid':len(old['items'])-len(kept),'automatedInFeed':sum(r.get('approvalPolicy')=='official-metadata-v1' for r in result['items'])}

def collect(now):
    import collector,quality
    rows=[]; statuses=[]
    for s in collector.ALL_FEEDS:
        if s[0] not in official.POLICY:continue
        try:
            found=collector.parse(collector.feed_fetch_v4(s[2]),s,now)
            rows.extend(found);statuses.append({'source':s[0],'status':'ok','count':len(found)})
        except Exception as e:statuses.append({'source':s[0],'status':'failed','error':type(e).__name__,'httpStatus':getattr(e,'code',None)})
    proposed,held=official.propose(rows,now,quality.triage)
    return proposed,{'sources':statuses,'collected':len(rows),'proposed':len(proposed),'held':len(held)}

def tests():
    now=dt.datetime(2026,11,30,4,tzinfo=UTC)
    def proposal(**kw):
        r={'title':'NASA Science, Cargo Launch Aboard Northrop Grumman CRS-25','source':'NASA (official announcement)','url':'https://www.nasa.gov/news-release/example/','publishedAt':'2026-11-29T20:17:39+00:00','category':'Science & health','verificationMethod':METHOD,'sourceMetadataConfirmed':True,'independenceVerified':False,'reusePolicy':official.POLICY['NASA'][2],'publicationAuthorized':False,'verified':False};r.update(kw);return r
    def manual(**kw):
        r={'title':'Manual reviewed development','source':'Publisher','url':'https://example.org/article','publishedAt':'2026-11-25','publicationAuthorized':True,'verified':True};r.update(kw);return r
    class T(unittest.TestCase):
        def test_scope(self):
            r=approved_official(proposal(),now);self.assertTrue(r['verified']);self.assertTrue(r['publicationAuthorized']);self.assertFalse(r['independenceVerified']);self.assertFalse(r['breaking']);self.assertIn('source-confirmed',r['source']);self.assertIn('not independently',r['verificationScope'])
        def test_pending(self):self.assertIsNone(approved_official(proposal(sourceMetadataConfirmed=False),now))
        def test_untrusted(self):self.assertIsNone(approved_official(proposal(source='TechCrunch'),now))
        def test_spoof(self):self.assertIsNone(approved_official(proposal(url='https://nasa.gov.evil.example/news-release/a'),now))
        def test_wrong_policy(self):self.assertIsNone(approved_official(proposal(reusePolicy='https://example.org'),now))
        def test_wrong_method(self):self.assertIsNone(approved_official(proposal(verificationMethod='metadata match'),now))
        def test_missing_date(self):self.assertIsNone(approved_official(proposal(publishedAt=None),now))
        def test_old(self):self.assertIsNone(approved_official(proposal(publishedAt='2026-11-01T00:00:00Z'),now))
        def test_future(self):self.assertIsNone(approved_official(proposal(publishedAt='2026-12-01T00:00:00Z'),now))
        def test_rumor(self):self.assertIsNone(approved_official(proposal(title='NASA reportedly launches research mission'),now))
        def test_routine(self):self.assertIsNone(approved_official(proposal(title='Astronaut visits school'),now))
        def test_no_extra_fields(self):self.assertNotIn('body',approved_official(proposal(body='copy'),now))
        def test_manual_preserved(self):
            r,s=merge({'items':[manual()]},[proposal()],now);self.assertEqual(len(r['items']),2);self.assertEqual(s['automatedInFeed'],1)
        def test_held_excluded(self):self.assertEqual(merge({'items':[manual(verified=False)]},[],now)[0]['items'],[])
        def test_retention(self):self.assertEqual(len(merge({'items':[manual(publishedAt='2026-11-01')]},[],now)[0]['items']),0)
        def test_dedupe(self):self.assertEqual(len(merge({'items':[]},[proposal(),proposal(url='https://www.nasa.gov/news-release/example')],now)[0]['items']),1)
        def test_source_cap(self):self.assertEqual(len(merge({'items':[]},[proposal(url=f'https://www.nasa.gov/news-release/{i}/') for i in range(5)],now)[0]['items']),2)
        def test_rank(self):self.assertIn('attentionScore',merge({'items':[]},[proposal()],now)[0]['items'][0])
        def test_no_new(self):self.assertEqual(len(merge({'items':[manual()]},[],now)[0]['items']),1)
        def test_invalid_feed(self):
            with self.assertRaises(ValueError):merge({},[],now)
        def test_actual_ftc(self):
            r=proposal(source='FTC (official announcement)',url='https://www.ftc.gov/news-events/news/press-releases/2026/11/example',title='FTC Finalizes Order Resolving Antitrust Concerns Stemming from Beretta, Ruger Stock Purchase Deal',category='Policy & regulation',reusePolicy=official.POLICY['FTC'][2]);self.assertIsNotNone(approved_official(r,now))
        def test_actual_crops(self):self.assertIsNotNone(approved_official(proposal(title='NASA’s NG-25 Mission to Launch Pioneering Space Crops Research',url='https://science.nasa.gov/science-research/biological-physical-sciences/nasas-ng-25-mission-to-launch-pioneering-space-crops-research/'),now))
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(T));return 0 if result.wasSuccessful() else 1

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--self-test',action='store_true');p.add_argument('--feed',type=Path);p.add_argument('--apply',action='store_true');a=p.parse_args()
    if a.self_test:return tests()
    if not a.feed:p.error('--feed required')
    old=json.loads(a.feed.read_text());now=dt.datetime.now(UTC)
    candidates,report=collect(now);data,stats=merge(old,candidates,now)
    report.update(stats);report['mode']='apply' if a.apply else 'preview';report['newItems']=[{'source':x['source'],'title':x['title']} for x in data['items'] if x.get('approvalPolicy')=='official-metadata-v1'];print(json.dumps(report,indent=2,ensure_ascii=False))
    if a.apply:
        payload=json.dumps(data,indent=2,ensure_ascii=False)+'\n'
        if len(payload.encode())>200000:raise ValueError('Feed exceeds size limit')
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=a.feed.parent,delete=False) as f:f.write(payload);tmp=Path(f.name)
        tmp.replace(a.feed)
    return 0
if __name__=='__main__':raise SystemExit(main())
