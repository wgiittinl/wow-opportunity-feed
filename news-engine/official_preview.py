#!/usr/bin/env python3
"""Read-only publication proposal. No Git/Firebase mutations or approval flags."""
import argparse, datetime as dt, json, re, sys, unittest, urllib.request, urllib.error, unicodedata
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
UTC=dt.timezone.utc
POLICY={
 'FTC':('ftc.gov','/news-events/news/press-releases/','https://search.ftc.gov/policy-notices/website-policy'),
 'NIST':('nist.gov','/news-events/news/','https://www.nist.gov/copyrights-disclaimers'),
 'NASA':('nasa.gov','/','https://www.nasa.gov/nasa-brand-center/images-and-media/'),
}
# Narrow NASA article paths, no JPL or third-party feeds. No article body republication.
NASA_PATH=re.compile(r'^/(?:news-release|missions|science|technology|aeronautics|universe|solar-system|earth|humans-in-space|centers-and-facilities|general|organizations/osbp)/[^/]+')
SCIENCE_PATH=re.compile(r'^/science-research/[a-z0-9-]+/[a-z0-9-]+/?$')
EXCLUDE=re.compile(r'\b(?:alleg\w*|accus\w*|lawsuit|complaint|charged|sues?|settlement|unconfirmed|reportedly|sponsored|opinion|webinar|register now|image of the day|photo of the day|copyright|third.party|APOD|visits VAB)\b',re.I)
def date(v):
 try:
  x=dt.datetime.fromisoformat(v.replace('Z','+00:00'))
  return x.astimezone(UTC) if x.tzinfo else None
 except (AttributeError,ValueError,OverflowError):return None
def safe_article(source,url):
 try:
  dom,prefix,_=POLICY[source];p=urlsplit(url)
  if p.scheme!='https' or p.hostname not in ({dom,'www.'+dom,'science.nasa.gov'} if source=='NASA' else {dom,'www.'+dom}) or p.port or p.username or p.password or p.query or p.fragment or '\\' in url or any(ord(c)<32 for c in url):return False
  if not p.path.startswith(prefix) or len(p.path)<=len(prefix) or '..' in p.path or '%' in p.path:return False
  if source=='NASA':
   return bool(SCIENCE_PATH.fullmatch(p.path)) if p.hostname=='science.nasa.gov' else bool(NASA_PATH.match(p.path))
  return True
 except (KeyError,ValueError,TypeError):return False
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
def norm(s):
 return ' '.join(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',s).casefold()))
class Titles(HTMLParser):
 def __init__(self):super().__init__(convert_charrefs=True);self.values=[];self.active=None;self.buffer=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='meta' and a.get('property','').lower()=='og:title' and a.get('content'):self.values.append(a['content'])
  if tag in ('title','h1') and self.active is None:self.active=tag;self.buffer=[]
 def handle_data(self,data):
  if self.active:self.buffer.append(data)
 def handle_endtag(self,tag):
  if tag==self.active:self.values.append(' '.join(self.buffer));self.active=None;self.buffer=[]
def title_matches(expected,html):
 parser=Titles();parser.feed(html);want=norm(expected)
 return bool(want and any((' '+want+' ') in (' '+norm(x)+' ') for x in parser.values))
def reachable(source,url,title):
 if not safe_article(source,url):return False
 req=urllib.request.Request(url,headers={'User-Agent':'WOWGlobalIntelligence/0.6 (+https://wow-growth-world.web.app)','Accept':'text/html','Accept-Encoding':'identity'})
 try:
  with urllib.request.build_opener(NoRedirect()).open(req,timeout=8) as response:
   if response.status!=200 or 'text/html' not in response.headers.get('Content-Type','').lower() or response.headers.get('Content-Encoding','identity').lower()!='identity':return False
   raw=response.read(768000)
   return title_matches(title,raw.decode('utf-8',errors='replace'))
 except (OSError,ValueError):return False

def official_topic(r,baseline):
 # Only narrowly defined official event types can rescue generic holds.
 # Never rescue exclusions, rejected records, claims or translations.
 if baseline.get('status')=='shortlist':return baseline.get('classification') or 'Unclassified'
 if baseline.get('status')!='hold':return None
 if not set(baseline.get('reasons',[])) & {'insufficient subject evidence from headline','no clear event marker; review for news or learning'}:return None
 t=r['title']; source=r['source']
 if re.search(r'\b(?:reportedly|rumou?r\w*|denies|may|could|claims?)\b',t,re.I):return None
 if source=='FTC' and re.search(r'\b(?:finalizes?|issues?|adopts?|approves?)\b.{0,60}\b(?:order|rule|decision)\b',t,re.I) and re.search(r'\b(?:antitrust|merger|acquisition|competition|stock purchase)\b',t,re.I):return 'Policy & regulation'
 if source=='NASA':
  if re.search(r'\b(?:launch\w*|mission)\b',t,re.I) and re.search(r'\b(?:research|experiment\w*|science|crops)\b',t,re.I):return 'Science & health'
  if re.search(r'\b(?:enhances?|announces?|expands?|introduces?)\b',t,re.I) and re.search(r'\b(?:supplier program|mentor.protégé|small business|supplier development)\b',t,re.I):return 'Business & finance'
 return None

def propose(rows,now,triage,check=reachable,limit=2):
 out=[];held=[];seen=set();sources={}
 for r in sorted(rows,key=lambda r:r.get('publishedAt') or '',reverse=True):
  source=r.get('source');url=r.get('url');title=r.get('title');d=date(r.get('publishedAt'))
  reason=None; topic=None; editorial=None
  if source not in POLICY or not safe_article(source,url):reason='not an allowlisted official article'
  elif not isinstance(title,str) or not 8<=len(title)<=220 or EXCLUDE.search(title):reason='excluded or sensitive headline'
  elif not d or not dt.timedelta(0)<=now-d<=dt.timedelta(days=14):reason='publication date outside window'
  else:
   editorial=triage(r,now);topic=official_topic(r,editorial)
   if not topic:reason='editorial gate did not shortlist'
  if reason is None and url in seen:reason='duplicate'
  if reason is None and sources.get(source,0)>=limit:reason='source diversity cap'
  if reason is None and not check(source,url,title):reason='article page/title not confirmed (no bypass)'
  if reason:held.append({'source':source,'title':title,'url':url,'reason':reason,'editorialReasons':(editorial or {}).get('reasons',[])});continue
  seen.add(url);sources[source]=sources.get(source,0)+1
  out.append({'title':title,'source':source+' (official announcement)','url':url,'publishedAt':d.isoformat(),'category':topic,'verificationMethod':'fresh official RSS metadata and matching HTML article title; claims not independently confirmed','sourceMetadataConfirmed':True,'independenceVerified':False,'reusePolicy':POLICY[source][2],'publicationAuthorized':False,'verified':False})
 return out,held

def tests():
 n=dt.datetime(2026,11,30,tzinfo=UTC)
 def row(**kw):return dict({'title':'FTC announces new merger decision','source':'FTC','url':'https://www.ftc.gov/news-events/news/press-releases/2026/11/example','publishedAt':'2026-11-29T12:00:00Z'},**kw)
 yes=lambda r,n:{'status':'shortlist','classification':'Policy & regulation'}
 ok=lambda s,u,t:True
 class T(unittest.TestCase):
  def test_valid(self):
   a,b=propose([row()],n,yes,ok);self.assertEqual(len(a),1);self.assertFalse(a[0]['verified']);self.assertFalse(a[0]['publicationAuthorized']);self.assertFalse(a[0]['independenceVerified'])
  def test_untrusted(self):self.assertFalse(propose([row(source='Unknown')],n,yes,ok)[0])
  def test_spoof(self):self.assertFalse(safe_article('FTC','https://ftc.gov.evil.org/news-events/news/press-releases/test'))
  def test_subdomain(self):self.assertFalse(safe_article('FTC','https://x.ftc.gov/news-events/news/press-releases/test'))
  def test_credentials(self):self.assertFalse(safe_article('FTC','https://evil@ftc.gov/news-events/news/press-releases/test'))
  def test_wrong_path(self):self.assertFalse(safe_article('FTC','https://ftc.gov/about'))
  def test_old(self):self.assertFalse(propose([row(publishedAt='2026-10-01T00:00:00Z')],n,yes,ok)[0])
  def test_future(self):self.assertFalse(propose([row(publishedAt='2026-12-01T00:00:00Z')],n,yes,ok)[0])
  def test_missing(self):self.assertFalse(propose([row(publishedAt=None)],n,yes,ok)[0])
  def test_hold(self):self.assertFalse(propose([row()],n,lambda r,n:{'status':'hold'},ok)[0])
  def test_claim(self):self.assertFalse(propose([row(title='FTC alleges AI merger fraud')],n,yes,ok)[0])
  def test_link_failure(self):self.assertFalse(propose([row()],n,yes,lambda s,u,t:False)[0])
  def test_duplicate(self):self.assertEqual(len(propose([row(),row()],n,yes,ok)[0]),1)
  def test_cap(self):self.assertEqual(len(propose([row(url=row()['url']+str(i)) for i in range(4)],n,yes,ok)[0]),2)
  def test_nasa(self):self.assertTrue(safe_article('NASA','https://www.nasa.gov/news-release/example'));self.assertFalse(safe_article('NASA','https://jpl.nasa.gov/news-release/example'))
  def test_no_extra_requests(self):self.assertFalse(propose([row(title='FTC reportedly announces merger')],n,yes,lambda *_:self.fail('unexpected request'))[0])
  def test_actual_official_cases(self):
   hold=lambda r,n:{'status':'hold','reasons':['no clear event marker; review for news or learning']}
   cases=[('NASA','NASA’s NG-25 Mission to Launch Pioneering Space Crops Research','https://science.nasa.gov/science-research/biological-physical-sciences/nasas-ng-25-mission-to-launch-pioneering-space-crops-research/','Science & health'),('NASA','NASA Enhances Supplier Program, Announces Mentor-Protégé Agreement','https://www.nasa.gov/organizations/osbp/nasa-enhances-supplier-program-announces-mentor-protege-agreement/','Business & finance'),('FTC','FTC Finalizes Order Resolving Antitrust Concerns Stemming from Beretta, Ruger Stock Purchase Deal','https://www.ftc.gov/news-events/news/press-releases/2026/11/ftc-finalizes-order-resolving-antitrust-concerns-stemming-from-beretta-ruger-stock-purchase-deal','Policy & regulation')]
   for source,title,url,topic in cases:
    with self.subTest(title=title):
     a,b=propose([row(source=source,title=title,url=url)],n,hold,ok);self.assertEqual(a[0]['category'],topic);self.assertFalse(a[0]['verified']);self.assertFalse(a[0]['publicationAuthorized'])
  def test_no_broad_nasa_hosts(self):
   for url in ['https://apod.nasa.gov/apod/astropix.html','https://science.nasa.gov.evil.org/science-research/a/b/','https://science.nasa.gov/science-research/a/','https://www.nasa.gov/organizations/other/example']:
    self.assertFalse(safe_article('NASA',url))
  def test_title_matching(self):
   self.assertTrue(title_matches('NASA’s NG-25 Mission','<title>NASA&#39;s NG-25 Mission - NASA</title>'))
   self.assertFalse(title_matches('NASA announces mission','<title>Access denied</title>'))
  def test_no_rescue_uncertain(self):
   r=row(title='FTC reportedly finalizes antitrust order');self.assertIsNone(official_topic(r,{'status':'hold','reasons':['no clear event marker; review for news or learning']}))
  def test_no_rescue_excluded(self):
   self.assertIsNone(official_topic(row(title='FTC finalizes antitrust order'),{'status':'exclude','reasons':['no clear event marker; review for news or learning']}))
  def test_routine_visit(self):
   r=row(source='NASA',title='Artemis III Astronaut Andre Douglas Visits VAB',url='https://www.nasa.gov/general/example');self.assertFalse(propose([r],n,yes,ok)[0])
 result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(T));return 0 if result.wasSuccessful() else 1

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--self-test',action='store_true');p.add_argument('--repo',type=Path);p.add_argument('--output',type=Path,default=Path.home()/'wow-official-news-proposal-v2.json');a=p.parse_args()
 if a.self_test:return tests()
 if not a.repo:p.error('--repo required')
 sys.path.insert(0,str(a.repo.resolve()/'news-engine'))
 import collector,quality
 n=dt.datetime.now(UTC);rows=[];status=[]
 for s in collector.ALL_FEEDS:
  if s[0] not in POLICY:continue
  try:
   found=collector.parse(collector.feed_fetch_v4(s[2]),s,n);rows.extend(found);status.append({'source':s[0],'status':'ok','count':len(found)})
  except Exception as e:
   status.append({'source':s[0],'status':'failed','error':type(e).__name__,'httpStatus':getattr(e,'code',None)})
 candidates,held=propose(rows,n,quality.triage)
 report={'generatedAt':n.isoformat(),'scope':'official announcement metadata only; no independent claim verification or approval','sources':status,'collected':len(rows),'proposed':len(candidates),'held':len(held),'published':0,'items':candidates,'heldItems':held}
 if a.output.resolve().is_relative_to(a.repo.resolve()):raise SystemExit('Output must be outside repo')
 a.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n');print(json.dumps({k:v for k,v in report.items() if k!='heldItems'},indent=2,ensure_ascii=False));print('Saved:',a.output);return 0
if __name__=='__main__':raise SystemExit(main())
