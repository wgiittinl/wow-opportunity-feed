#!/usr/bin/env python3
"""Read-only metadata triage for WOW V4. Never publishes or changes research state."""
import argparse, collections, datetime as dt, json, re, tempfile, unittest
from pathlib import Path
from urllib.parse import urlsplit
UTC=dt.timezone.utc
VERSION='2.0-shadow'
# Explicit narrow exclusions rather than excluding entire publishers or political topics.
EXCLUDE=re.compile(r'\b(?:black friday|cyber monday|holiday gift|gift (?:picks|guides?)|gadgets to gift|staff.{0,12}home offices|visionquest|wanda.?vision|noise cancellation buds|a month with the iphone|grand theft auto|season.s streamings|merry making|come for the games|mock election|mock exercise|mock polls|campaign council|campaign (?:rally|speech)|anti.tinubu chants|credible elections|non\s*-\s*supporters|gov candidate|tie your own hand|electoral turnout|secretly record your dates)\b',re.I)
# A political story can still qualify if it contains a concrete technology, policy or business event.
POLITICAL=re.compile(r'\b(?:election|electoral|campaign|apc|inec|tinubu)\b',re.I)
PUBLICITY=re.compile(r'\b(?:how the world.s most advanced|\d+ years of investing|most advanced AI infrastructure supply chain invents the future)\b',re.I)
LEARNING=re.compile(r'\b(?:how to|how .{1,90} (?:reached|using|use|putting)|here are \d+ things|personal brand|curiosity and creativity|build strategic|organize and share|year.end tasks|transfer your history|weekly roundup|why a computer scientist|poetry for engineers)\b',re.I)
PROMO=re.compile(r'\b(?:get \d+% off|deal of the day|savings|gift guide|staff.s holiday|sponsored|advertorial|partner content)\b',re.I)
REVIEW=re.compile(r'\b(?:review:|(?:kindle|headphones|earbuds|iphone|laptop) review|we drive|luxuriously good deal)\b',re.I)
TOPICS=[
 ('Cybersecurity',r'\b(?:cybersecurity|cyber ?attack|data breach|breach exposing|suffers breach|security incident|hacking|hacked|ransomware|malware|zero.day|vulnerability|site takeover|password manager hack|trade secrets|security flaw|root privileges|remote code execution|security advisory|compromised)\b'),
 ('Deals & investment',r'\b(?:mergers?|acquisitions?|antitrust|buyout|acquires?|raises?\s+\$|funding round|venture capital|investment|stock purchase|takeover bid|invest(?:s|ing|ed)?\s+\$|ipo)\b'),
 ('Science & health',r'\b(?:quantum|biotech\w*|clinical trials?|clinical AI|stroke surgery|maternal deaths|smart bandages|smart contact lenses|spacecraft|asteroid|telescope|rocket\w*|space mission|satellites?|supercomputing|scientific discovery|scientific computing|physicist|optical computing|research breakthrough|medical device)\b'),
 ('Industry & sustainability',r'\b(?:manufacturing|electric vehicle|battery|batteries|robot\w*|agritech|farmers|renewable energy|clean energy|sustainable AI|photonics|supply chain|industrial automation|autonomous vehicle|self.driving|wildfire alerts|global warming|plug.in hybrids|mobility)\b'),
 ('AI & digital technology',r'\b(?:artificial intelligence|AI|LLM\w*|Gemini|Qwen\w*|Claude|semiconductor\w*|GPU\w*|chip shipments|cloud computing|cloud growth|AI infrastructure|digital transformation|digital piracy|computer science|data cent(?:er|re)s?|Lambda|CUDA|accelerated computing|browser|digital infrastructure|hotpatch|Windows Server|AI agents|API|AI risks|digital technology)\b'),
 ('Business & finance',r'\b(?:fintech|startups?|earnings|external reserves|stock exchange|interest rates|crypto\w*|shutting down|business model|entrepreneur\w*|financial inclusion|small businesses|market expansion|competition|company growth|newsletter business)\b'),
 ('Careers & skills',r'\b(?:graduate\w*|career\w*|AI skills|technical education|talent|training|hackathon|employers|workforce)\b'),
 ('Policy & regulation',r'\b(?:innovation policy|AI regulation|AI terms|AI ethics|AI pledge|FCC|patents?|digital regulation|copyright|intellectual property|AI governance|AI risks|countersuit)\b'),
]
TOPICS=[(k,re.compile(v,re.I)) for k,v in TOPICS]
EVENT=re.compile(r'\b(?:launch\w*|unveil\w*|announc\w*|introduc\w*|expand\w*|raises?|confirm\w*|discover\w*|develop\w*|invent\w*|authoriz\w*|publish\w*|acquir\w*|merger\w*|breach\w*|hack\w*|indict\w*|fund\w*|invest\w*|shutting down|warn\w*|supports?|sweeps|rolls out|data breach|pledge|appoint\w*|graduat\w*|releases?|boost\w*|emergency|new|first)\b',re.I)
CLAIM=re.compile(r'\b(?:denies|denied|reportedly|alleg\w*|accus\w*|rumou?r\w*|may|could|claims?)\b',re.I)
FRENCH=re.compile(r'\b(?:afrique|algérie|sénégal|soudan|lancement|transformation numérique|plaide|création|organismes|sécurité sanitaire)\b',re.I)

def date(s):
    if not isinstance(s,str):return None
    try:
        d=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
        return d.astimezone(UTC) if d.tzinfo else None
    except (ValueError,OverflowError):return None

# Strong event cues outrank isolated words and company names.
EVENT_TOPIC_OVERRIDES=[
    ('Cybersecurity',r'\b(?:data breach|suffers breach|security incident|security flaw|vulnerabilit\w*|ransomware|password manager hack|zero.day|root privileges|remote code execution|malware)\b'),
    ('Business & finance',r'\b(?:shutting down|ceases operations|files for bankruptcy|goes bankrupt|closes its doors)\b'),
    ('Deals & investment',r'\b(?:raises?\s+\$|funding round|acquires?|merger|buyout|antitrust)\b'),
    ('Policy & regulation',r'\b(?:FCC|regulator|competition authority)\b.{0,90}\b(?:authoriz\w*|approv\w*|ban\w*|order\w*)\b'),
    ('AI & digital technology',r'\b(?:emergency hotpatch|software update|server crashes|security patch)\b'),
    ('AI & digital technology',r'\bAI\b.{0,30}\b(?:factory|infrastructure|computing)\b'),
]
EVENT_TOPIC_OVERRIDES=[(k,re.compile(v,re.I)) for k,v in EVENT_TOPIC_OVERRIDES]

def classify(title,topics):
    for k,rx in EVENT_TOPIC_OVERRIDES:
        if rx.search(title):return k
    return topics[0] if topics else 'Unclassified'

def key(title):return ' '.join(re.findall(r'\w+',title.casefold()))
def triage(row,now):
    title=row.get('title'); url=row.get('url'); source=row.get('source'); rawcat=row.get('category','')
    out={'source':source,'title':title,'url':url,'publishedAt':row.get('publishedAt'),'originalCategory':rawcat,'sourceCountryReported':row.get('sourceCountryReported'),'eventCountry':None,'discoveryTasks':row.get('discoveryTasks') or ([row['discoveryTask']] if row.get('discoveryTask') else []),'classification':None,'evidenceStatus':'not independently verified','publicationAuthorized':False,'score':0,'reasons':[]}
    def finish(status,*reason):out['status']=status;out['reasons'].extend(reason);return out
    try:
        p=urlsplit(url or ''); valid=p.scheme=='https' and bool(p.hostname) and not p.username and not p.password and not p.port and not any(ord(c)<32 for c in url) and '\\' not in url
    except (ValueError,TypeError):valid=False
    if not isinstance(title,str) or not 8<=len(title)<=300 or not source or not valid:return finish('reject','invalid metadata or link')
    if not isinstance(source,str):return finish('reject','invalid source label')
    # Source class is informational, not proof of independence or rights.
    out['sourceType']='corporate announcement' if rawcat=='Corporate primary sources' or source in {'Microsoft Blog','AWS News Blog','Alizila','Google Blog','NVIDIA Blog','Apple Newsroom'} else 'research preprint' if 'arxiv.org' in (p.hostname or '') else 'index discovery' if row.get('firstSeenByIndex') else 'publisher report'
    d=date(row.get('publishedAt'))
    if d and (d>now+dt.timedelta(minutes=5) or d<now-dt.timedelta(days=14)):return finish('reject','outside 14-day publication window')
    if EXCLUDE.search(title) or PROMO.search(title) or REVIEW.search(title):return finish('exclude','consumer promotion, entertainment or unrelated headline')
    topics=[k for k,rx in TOPICS if rx.search(title)]
    out['classification']=classify(title,topics);out['secondaryTopics']=[k for k in topics if k!=out['classification']]
    lang=str(row.get('languageReported') or '').strip().casefold()
    if FRENCH.search(title) or (lang and lang not in {'english','en','eng'}):return finish('hold','language/translation review needed; do not infer relevance from search lane')
    if POLITICAL.search(title) and not topics:return finish('exclude','political headline without a detected innovation or business connection')
    if not topics:return finish('hold','insufficient subject evidence from headline')
    if PUBLICITY.search(title):return finish('hold','corporate publicity or retrospective; concrete new event not established')
    out['score']=30+min(15,5*len(topics))+(20 if EVENT.search(title) else 0)+(10 if d and now-d<=dt.timedelta(days=3) else 0)
    if not d:return finish('hold','publication date unverified; index seen-date is not publication date')
    if LEARNING.search(title) and not EVENT.search(title):return finish('learning','evergreen or explanatory; not a news event')
    if not EVENT.search(title):return finish('hold','no clear event marker; review for news or learning')
    if CLAIM.search(title):return finish('hold','allegation, denial or uncertain claim needs corroboration')
    if out['sourceType']=='research preprint':return finish('hold','preprint; research status needs verification')
    return finish('shortlist','subject and event markers detected; independent evidence and publication review still required')

def audit(rows,now):
    results=[triage(r,now) for r in rows]
    seen=set()
    for r in sorted(results,key=lambda x:(x['status']=='shortlist',x['score'],x.get('publishedAt') or ''),reverse=True):
        if r['status'] in {'reject','exclude'}:continue
        k=key(r['title'])
        if k in seen:r['status']='duplicate';r['reasons'].append('normalized exact headline already present; not independent corroboration')
        else:seen.add(k)
    results.sort(key=lambda r:(r['score'],r.get('publishedAt') or ''),reverse=True)
    return {'version':VERSION,'generatedAt':now.isoformat(),'scope':'metadata-only editorial triage; not fact verification or approval','inputCount':len(rows),'missingPublicationDate':sum(not date(r.get('publishedAt')) for r in rows),'statusCounts':dict(collections.Counter(r['status'] for r in results)),'shortlistByTopic':dict(collections.Counter(r['classification'] for r in results if r['status']=='shortlist')),'shortlistBySource':dict(collections.Counter(r['source'] for r in results if r['status']=='shortlist')),'published':0,'items':results}

def verification_queue(report):
    # Plan evidence searches only; matching headlines are not proof or independence.
    from hashlib import sha256
    queue=[]
    for r in report['items']:
        if r['status']!='shortlist':continue
        queue.append({'id':sha256(r['url'].encode()).hexdigest()[:20],
            'title':r['title'],'url':r['url'],'source':r['source'],
            'sourceType':r['sourceType'],'topic':r['classification'],
            'publishedAt':r['publishedAt'],'score':r['score'],
            'requiredEvidence':['original source and publication date','event-specific primary evidence','independent reporting when appropriate','event country if established','publication rights review'],
            'state':'awaiting evidence','publicationAuthorized':False})
    # Round robin across subjects; avoid overwhelming verification with cyber reports.
    buckets=collections.defaultdict(collections.deque)
    for r in queue:buckets[r['topic']].append(r)
    ordered=[]
    while buckets:
        for topic in list(buckets):
            ordered.append(buckets[topic].popleft())
            if not buckets[topic]:del buckets[topic]
    return {'version':VERSION,'generatedAt':report['generatedAt'],'scope':'verification task queue; no remote evidence fetched','queued':len(ordered),'published':0,'items':ordered}

def write_report(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False) as f:
        json.dump(data,f,ensure_ascii=False,indent=2);tmp=Path(f.name)
    tmp.replace(path)

def self_test():
    now=dt.datetime(2026,11,30,1,10,tzinfo=UTC)
    def row(title,**kwargs):return dict({'title':title,'url':'https://example.org/news/1','source':'Example','publishedAt':'2026-11-29T00:00:00+00:00'},**kwargs)
    cases=[('India’s Astrobase raises $75M to build reusable rockets','shortlist'),('New Balance Japan suffers breach exposing 3.7 million customer records','shortlist'),('How the World’s Most Advanced AI Infrastructure Supply Chain Invents the Future','hold'),('15 years of investing in Colombia’s talent and future','hold'),('NVIDIA Announces Rubin HPC — A New GPU','shortlist'),('Alibaba Unveils Qwen4-Max: New AI Teammate','shortlist'),('This ER Doctor Became a Hospital’s First Clinical AI Engineer','shortlist'),('The best Black Friday deals','exclude'),('Review: VisionQuest is a satisfying end','exclude'),('INEC mock election figures','exclude'),('Noise cancellation buds work well in India','exclude'),('Google AI platform reportedly hacked','hold'),('New AI policy announced before election','shortlist'),('Build a Personal Brand to Help Employers Find You','learning'),('The obscure story nobody knows','hold'),('Afrique : lancement de formation sur l’IA','hold')]
    class Tests(unittest.TestCase):
        def test_cases(self):
            for t,s in cases:
                with self.subTest(t=t):self.assertEqual(triage(row(t),now)['status'],s)
        def test_missing_date(self):self.assertEqual(triage(row('New AI platform launched',publishedAt=None,firstSeenByIndex=now.isoformat()),now)['status'],'hold')
        def test_future(self):self.assertEqual(triage(row('New AI platform launched',publishedAt='2026-12-02T00:00:00Z'),now)['status'],'reject')
        def test_old(self):self.assertEqual(triage(row('New AI platform launched',publishedAt='2026-10-02T00:00:00Z'),now)['status'],'reject')
        def test_bad_link(self):self.assertEqual(triage(row('New AI platform launched',url='javascript:alert(1)'),now)['status'],'reject')
        def test_corporate(self):self.assertEqual(triage(row('New AI platform launched',source='Google Blog'),now)['sourceType'],'corporate announcement')
        def test_geography(self):self.assertIsNone(triage(row('New AI platform launched',sourceCountryReported='Nigeria',eventCountry='Nigeria'),now)['eventCountry'])
        def test_preprint(self):self.assertEqual(triage(row('New AI research breakthrough',url='https://arxiv.org/abs/123'),now)['status'],'hold')
        def test_duplicate(self):self.assertEqual(audit([row('New AI platform launched'),row('NEW AI PLATFORM LAUNCHED',url='https://example.net/2')],now)['statusCounts'],{'shortlist':1,'duplicate':1})
        def test_never_publish(self):
            a=audit([row(t,publicationAuthorized=True) for t,s in cases],now);self.assertEqual(a['published'],0);self.assertTrue(all(not r['publicationAuthorized'] for r in a['items']))
        def test_event_classification(self):
            for title,topic in [
                ('Rocket, an Indian rival to Lovable and Replit, is shutting down','Business & finance'),
                ('The FCC has authorized SpaceX to deploy 1 million satellites','Policy & regulation'),
                ('New NFS2ROOT Linux flaw can let attackers gain root privileges','Cybersecurity'),
                ('India’s Astrobase raises $75M to build reusable rockets','Deals & investment'),
                ('Lambda Boosts AI Factory Resiliency and Efficiency With NVIDIA Photonics','AI & digital technology')]:
                self.assertEqual(triage(row(title),now)['classification'],topic)
        def test_queue(self):
            q=verification_queue(audit([row('New AI platform launched'),row('New data breach confirmed',url='https://example.net/2'),row('Black Friday deals today')],now))
            self.assertEqual(q['queued'],2);self.assertEqual(q['published'],0)
            self.assertTrue(all(not r['publicationAuthorized'] for r in q['items']))
            self.assertEqual(len({r['id'] for r in q['items']}),2)
        def test_discovery_trace(self):self.assertEqual(triage(row('New AI platform launched',discoveryTask='country:NG:AI'),now)['discoveryTasks'],['country:NG:AI'])
        def test_empty(self):self.assertEqual(audit([],now)['inputCount'],0)
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    if not result.wasSuccessful():raise SystemExit(1)
    print('QUALITY TEST GROUPS PASSED:',result.testsRun,'(including',len(cases),'headline cases)')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--self-test',action='store_true');p.add_argument('--checkpoint',type=Path,default=Path.home()/'wow-global-intelligence-v3/global-checkpoint.json');p.add_argument('--as-of');args=p.parse_args()
    if args.self_test:self_test()
    else:
        now=date(args.as_of) if args.as_of else dt.datetime.now(UTC)
        if not now:raise SystemExit('Invalid --as-of time')
        raw=json.loads(args.checkpoint.read_text(encoding='utf-8'));items=raw.get('items')
        if not isinstance(items,dict) or any(not isinstance(v,dict) for v in items.values()):raise SystemExit('Invalid checkpoint; no changes made')
        out=audit(list(items.values()),now);path=args.checkpoint.parent/'global-quality-review-v2.json';write_report(path,out)
        q=verification_queue(out);qpath=args.checkpoint.parent/'global-verification-queue.json';write_report(qpath,q)
        print('Verification queue:',q['queued'],'items;',qpath)
        print(json.dumps({k:v for k,v in out.items() if k!='items'},indent=2));print('\nTop shortlist (not approved):')
        for r in [r for r in out['items'] if r['status']=='shortlist'][:15]:print(f"{r['score']} | {r['classification']} | {r['source']} | {r['title']}")
        print('Saved:',path)
