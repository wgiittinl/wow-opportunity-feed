"""Bounded second-level discovery, content evidence only. No publication or activation."""
import argparse, concurrent.futures, datetime as dt, json, re, time, http.client
from pathlib import Path
from urllib.parse import urlsplit, urljoin, urlunsplit
from urllib.robotparser import RobotFileParser
from html.parser import HTMLParser
import discover as base

NAV = re.compile(r'\b(news|announcements?|notices?|updates?|opportunities|research|student support|student affairs|human resources|registry)\b', re.I)
BAD = re.compile(r'\b(school fees?|tuition fees?|fees payment|schoolfees|pay fees|fellowship lecture|distinguish(?:ed)? fellowship lecture|inaugural lecture)\b', re.I)
MONTH = r'January|February|March|April|May|June|July|August|September|October|November|December'
DATE = re.compile(r'\b(?:application deadline|closing date|deadline for (?:applications|submission)|applications? (?:close|must be received)(?: on| by)?)\s*[:–-]?\s*(\d{1,2})(?:st|nd|rd|th)?\s+('+MONTH+r')\s+(20\d{2})\b',re.I)
ACTION = re.compile(r'\b(apply now|apply online|how to apply|submit (?:your |an? )?application|applications? (?:are invited|are open|close)|call for (?:applications|proposals)|vacancies|recruitment exercise|application deadline|closing date)\b',re.I)
CLOSED = re.compile(r'\b(applications? (?:are |is |have )?closed|no (?:current |open )?vacancies|recruitment (?:is |has been )?closed|application period has ended)\b',re.I)
class Visible(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.hidden=0;self.parts=[];self.title=[];self.head=False
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript','template'):self.hidden+=1
        if tag=='title':self.head=True
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript','template'):self.hidden=max(0,self.hidden-1)
        if tag=='title':self.head=False
    def handle_data(self,data):
        if not self.hidden:
            self.parts.append(data)
            if self.head:self.title.append(data)

def words(s):return ' '.join(re.sub(r'[-_/]+',' ',s).split())
def excluded(link, year):
    s=words(link['label']+' '+urlsplit(link['url']).path)
    if BAD.search(s):return 'unrelated_label_or_path'
    years=[int(x) for x in re.findall(r'\b20\d{2}\b',s)]
    if years and max(years)<year:return 'historical_label_or_path_review'
    return None

def evidence(body, today):
    p=Visible();p.feed(body);s=' '.join(' '.join(p.parts).split());title=' '.join(p.title)[:180]
    dates=set();invalid=False
    for d,m,y in DATE.findall(s):
        try:dates.add(dt.datetime.strptime(f'{d} {m} {y}','%d %B %Y').date())
        except ValueError:invalid=True
    status='content_no_action_evidence'
    if CLOSED.search(s):status='closed_signal_review'
    elif invalid or len(dates)>1:status='deadline_conflict_review'
    elif dates and max(dates)<today:status='past_deadline_review'
    elif dates and ACTION.search(s):status='dated_content_candidate'
    elif ACTION.search(s):status='action_content_candidate'
    return {'contentState':status,'pageTitle':title,'explicitDateLabels':sorted(x.isoformat() for x in dates),'independentVerification':False}

def nav_links(body,home,domain):
    p=base.Links();p.feed(body);out=set()
    for href,label in p.links:
        if not href or href.startswith('#'):continue
        u=base.safe_url(urljoin(home,href),domain)
        if u and u!=home and urlsplit(u).path!='/' and not urlsplit(u).query and not re.search(r'\.[a-z0-9]{2,5}$',urlsplit(u).path,re.I) and NAV.search(words(label+' '+urlsplit(u).path)) and not BAD.search(words(label+' '+urlsplit(u).path)):out.add(u)
    return sorted(out)

def inspect(row,getter=base.fetch,sleeper=time.sleep,today=None):
    today=today or dt.datetime.now(dt.timezone.utc).date();domain=row['domain'];r={'id':row['id'],'name':row['name'],'domain':domain,'status':'not_checked','endpoints':[],'excluded':[],'requests':0,'navigationPages':[]}
    home=base.safe_url(row['website'],domain)
    if not home and row['website'].startswith('http://'):
        home=base.safe_url('https://'+row['website'][7:],domain)
        if home:r['httpsUpgradeAttempt']=True
    if not home:r['status']='skipped_invalid_url';return r
    # Scope each request to the original exact TLS origin, not a different host's robots policy.
    host=urlsplit(home).hostname;origin='https://'+host;delay=1.0;rp=None
    def read(url,cap=base.CAP,robots=False):
        u=base.safe_url(url,domain)
        if not u or urlsplit(u).hostname!=host:raise ValueError('different or unsafe origin')
        if not robots and (rp is None or not rp.can_fetch(base.BOT,u)):return 0,{},''
        if r['requests']>=8:return 0,{},''
        if r['requests']:sleeper(delay)
        r['requests']+=1;return getter(u,domain,cap)
    try:
        code,h,b=read(origin+'/robots.txt',128000,True)
        if code in (404,410):b=''
        elif code!=200:r['status']='robots_unavailable_or_redirect';return r
        elif not h.get('content-type','').lower().startswith('text/plain'):r['status']='robots_unexpected_type';return r
        rules=re.findall(r'^\s*(?:allow|disallow)\s*:\s*([^#\r\n]*)',b,re.I|re.M)
        if any('*' in x or '$' in x or '%' in x for x in rules):r['status']='robots_complex_rules_review';return r
        rp=RobotFileParser();rp.parse(b.splitlines())
        raw=re.findall(r'^\s*crawl-delay\s*:\s*([^\s#]+)',b,re.I|re.M)
        if any(not re.fullmatch(r'\d+(?:\.\d+)?',x) for x in raw):r['status']='robots_delay_unknown';return r
        delay=max([1.0]+[float(x) for x in raw]);rate=rp.request_rate(base.BOT) or rp.request_rate('*')
        if rate:
            if rate.requests<=0:r['status']='robots_rate_invalid';return r
            delay=max(delay,rate.seconds/rate.requests)
        if delay>8:r['status']='robots_delay_exceeds_pilot';return r
        if not rp.can_fetch(base.BOT,home):r['status']='robots_disallowed';return r
        code,h,b=read(home)
        if code!=200:r['status']='homepage_http_'+str(code);return r
        if 'text/html' not in h.get('content-type','').lower():r['status']='homepage_not_html';return r
        found={};excluded_urls=set();nav=nav_links(b,home,domain)
        def collect(body,page):
            for x in base.discover_links(body,page,domain):
                if urlsplit(x['url']).hostname!=host or not rp.can_fetch(base.BOT,x['url']):continue
                if x['url']==home or x['url'] in found or x['url'] in excluded_urls:continue
                reason=excluded(x,today.year)
                if reason:
                    excluded_urls.add(x['url'])
                    if len(r['excluded'])<40:r['excluded'].append({**x,'reason':reason})
                    continue
                found[x['url']]={**x,'discoveredOn':page}
        collect(b,home)
        # Two supplementary pages maximum, only explicit same-origin links.
        for u in [x for x in nav if x not in found and rp.can_fetch(base.BOT,x)][:2]:
            c,hh,bb=read(u);r['navigationPages'].append({'url':u,'http':c})
            if c==200 and 'text/html' in hh.get('content-type','').lower():collect(bb,u)
        # Prefer explicit calls over generic navigation, bound endpoint requests.
        def priority(x):return (not bool(re.search(r'\b(application|recruitment|vacancies|call for)\b',words(x['label']+' '+urlsplit(x['url']).path),re.I)),x['url'])
        for x in sorted(found.values(),key=priority)[:20]:
            if r['requests']>=8:state={'contentState':'not_fetched_budget','independentVerification':False}
            else:
                try:
                    c,hh,bb=read(x['url']);state=evidence(bb,today) if c==200 and 'text/html' in hh.get('content-type','').lower() else {'contentState':'unavailable_or_non_html','http':c,'independentVerification':False}
                except (OSError,ValueError,http.client.HTTPException) as e:state={'contentState':'fetch_error','error':type(e).__name__,'independentVerification':False}
            r['endpoints'].append({**x,**state})
        r['status']='candidates_found' if r['endpoints'] else 'no_matching_links'
    except (OSError,ValueError,http.client.HTTPException) as e:r['status']='fetch_error';r['error']=type(e).__name__
    return r

def main():
    a=argparse.ArgumentParser();a.add_argument('registry');a.add_argument('output');a.add_argument('--limit',type=int,default=10);a.add_argument('--offset',type=int,default=0);args=a.parse_args()
    if not 1<=args.limit<=20 or args.offset<0:raise SystemExit('Limit 1–20; offset >=0')
    source=Path(args.registry);dest=Path(args.output)
    if source.resolve()==dest.resolve() or source.stat().st_size>50_000_000:raise SystemExit('Unsafe input/output')
    rows=[];seen=set()
    for x in json.loads(source.read_text())['records']:
        if x.get('state')=='candidate' and 'NG' in x.get('countries',[]) and x.get('domain') not in seen:rows.append(x);seen.add(x['domain'])
    rows=rows[args.offset:args.offset+args.limit]
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as p:results=list(p.map(inspect,rows))
    from collections import Counter
    report={'generatedAt':dt.datetime.now(dt.timezone.utc).isoformat(),'scope':'Nigeria-first bounded content evidence pilot; no publication','offset':args.offset,'checked':len(results),'sourcesWithCandidates':sum(bool(x['endpoints']) for x in results),'endpointCandidates':sum(len(x['endpoints']) for x in results),'excludedLinks':sum(len(x['excluded']) for x in results),'contentStates':dict(Counter(e['contentState'] for x in results for e in x['endpoints'])),'requests':sum(x['requests'] for x in results),'activeAdded':0,'publishedOpportunities':0,'results':results}
    tmp=dest.with_name(dest.name+'.tmp');tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2));tmp.replace(dest);print(json.dumps({k:v for k,v in report.items() if k!='results'},indent=2));print('Report:',dest)
if __name__=='__main__':main()
