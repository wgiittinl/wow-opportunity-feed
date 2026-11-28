#!/usr/bin/env python3
"""Official-source research candidates for human review only. No Firebase writes."""
import argparse, json, re, time, tempfile, os
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from html.parser import HTMLParser
from collections import Counter

BASE = 'https://api.grants.gov/v1/api/'
KEYWORDS = ('Africa', 'Nigeria', 'African development')
MAX_BYTES = 4_000_000
MAX_CANDIDATES = 60
MAX_HITS = 60
PAGE_SIZE = 20
MAX_PAGES = 3
MAX_CALLS = 150
REGION = re.compile(r'\b(?:africa(?:n|ns)?|nigeria(?:n|ns)?|sub[- ]saharan|sahel|ecowas)\b', re.I)
MILITARY = re.compile(r'\b(?:military|army|air force|defen[cs]e|navy|naval)\b', re.I)
class Plain(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.parts=[]; self.hidden=0
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style'): self.hidden+=1
    def handle_endtag(self, tag):
        if tag in ('script','style') and self.hidden: self.hidden-=1
    def handle_data(self, data):
        if not self.hidden: self.parts.append(data)
def clean(v):
    if not isinstance(v,(str,int,float)) or isinstance(v,bool): return ''
    p=Plain(); p.feed(str(v)[:100_000]); p.close()
    return ' '.join(' '.join(p.parts).split())
def clipped(v,n):
    return v if len(v)<=n else v[:n-1]+'…'
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
class Client:
    def __init__(self): self.calls=0; self.opener=build_opener(NoRedirect()); self.started=time.monotonic()
    def __call__(self, endpoint, payload):
        if endpoint not in ('search2','fetchOpportunity'): raise ValueError('Unexpected endpoint')
        for attempt in range(3):
            if self.calls>=MAX_CALLS or time.monotonic()-self.started>300: raise RuntimeError('Research budget reached')
            self.calls+=1
            if self.calls>1: time.sleep(.25)
            req=Request(BASE+endpoint,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','User-Agent':'WOW-Research/3.0'})
            try:
                with self.opener.open(req,timeout=15) as r: raw=r.read(MAX_BYTES+1)
                if len(raw)>MAX_BYTES: raise ValueError('Oversize response')
                result=json.loads(raw)
                if not isinstance(result,dict) or result.get('errorcode') not in (0,'0') or not isinstance(result.get('data'),dict): raise ValueError('Unexpected API response')
                return result['data']
            except HTTPError as e:
                if e.code not in (429,500,502,503,504) or attempt==2: raise
                wait=e.headers.get('Retry-After','')
                delay=max(2**attempt,min(10,int(wait))) if wait.isdigit() else 2**attempt
            except (URLError,TimeoutError):
                if attempt==2: raise
                delay=2**attempt
            time.sleep(delay)
def valid_id(v): return re.fullmatch(r'[0-9]{1,15}',str(v or '')) is not None
def classify(title,description,types):
    text=(title+' '+description).lower()
    sector='Unspecified'
    for label,pattern in [('Agriculture',r'\b(agriculture|agricultural|farming|food security)\b'),('Energy',r'\b(energy|electricity|renewable)\b'),('Healthcare',r'\b(health|medical|healthcare)\b'),('Education',r'\b(education|literacy|schooling)\b'),('Technology',r'\b(technology|digital|software)\b'),('Business',r'\b(entrepreneurship|investment|business)\b'),('Social impact',r'\b(human rights|humanitarian|social impact)\b'),('Research',r'\bresearch\b')]:
        if re.search(pattern,text): sector=label; break
    # Multiple eligible applicant types are deliberately not reduced to one.
    t=types.lower(); audience='Unspecified'
    matches=[label for label,pattern in [('NGO',r'nonprofit'),('University',r'higher education|universit'),('Startup / SME',r'small business'),('Individual',r'individual') ] if re.search(pattern,t)]
    if len(matches)==1: audience=matches[0]
    return {'category':'Grant','region':'Africa','sector':sector,'audience':audience,'fundingType':'Grant funding','scope':'Unverified'}

def exact_deadline(v):
    # Interpret only source-specified, consistent US Eastern time; otherwise leave unknown.
    try:
        raw,abbr=v.rsplit(' ',1)
        if abbr not in ('EDT','EST'): return None
        d=datetime.strptime(raw,'%b %d, %Y %I:%M:%S %p').replace(tzinfo=ZoneInfo('America/New_York'))
        if d.tzname()!=abbr:return None
        return d.astimezone(timezone.utc)
    except (ValueError,TypeError): return None

def make_candidate(h,d,now):
    oid=str(h.get('id','')); s=d.get('synopsis')
    if not valid_id(oid) or h.get('oppStatus')!='posted' or not isinstance(s,dict): return None,'invalid_status_or_schema'
    if str(d.get('id',oid))!=oid or str(s.get('opportunityId',oid))!=oid: return None,'id_mismatch'
    if d.get('docType','synopsis')!='synopsis' or d.get('draftMode')=='Y': return None,'not_published_synopsis'
    try: closing=datetime.strptime(h.get('closeDate',''),'%m/%d/%Y').date()
    except (TypeError,ValueError): return None,'unknown_deadline'
    if closing<now.date(): return None,'expired_or_same_day'
    deadline=clean(s.get('responseDate'))
    if not deadline: return None,'missing_detail_deadline'
    try: detail_day=datetime.strptime(' '.join(deadline.split()[:3]),'%b %d, %Y').date()
    except ValueError: return None,'unparseable_detail_deadline'
    if detail_day!=closing: return None,'conflicting_deadline'
    exact=exact_deadline(deadline)
    if (exact and exact<=now) or (not exact and closing<=now.date()): return None,'expired_or_same_day'
    title=clean(d.get('opportunityTitle') or h.get('title')); org=clean(s.get('agencyName') or h.get('agencyName') or h.get('agency'))
    if not title or not org: return None,'missing_title_or_agency'
    if MILITARY.search(title+' '+org): return None,'military_related'
    desc=clean(s.get('synopsisDesc')); extra=clean(s.get('applicantEligibilityDesc'))
    if not REGION.search(' '.join((title,desc,extra))): return None,'no_explicit_regional_relevance'
    a=s.get('applicantTypes'); types='; '.join(clean(x.get('description')) for x in a if isinstance(x,dict)) if isinstance(a,list) else ''
    funding=[]
    for k,label in [('awardFloor','Minimum'),('awardCeiling','Maximum')]:
        val=clean(s.get(k)); funding.append(f'{label}: USD {val}' if val else f'{label}: not specified')
    body='\n'.join(['REVIEW REQUIRED — geographic relevance is not proof of applicant eligibility.','Funding (source-reported; confirm full terms): '+ '; '.join(funding), 'Deadline (source wording): '+deadline+'; confirm exact time and time zone.', 'Additional eligibility: '+clipped(extra or 'See full announcement',650), 'Applicant categories: '+clipped(types or 'Not specified',650), 'Official opportunity number: '+clipped(clean(h.get('number')),100), 'Retrieved UTC: '+now.isoformat(), 'Summary: '+clipped(desc or 'See full announcement',500)])
    return {'title':clipped(title,150),'organization':clipped(org,150),'date':clipped(deadline,40),'url':'https://www.grants.gov/search-results-detail/'+oid,'body':clipped(body,2400),'funding':clipped('; '.join(funding),150),**classify(title,desc,types),'deadlineUtc':exact.isoformat() if exact else None},'accepted'
def collect(api,now):
    hits={}; errors=[]; warnings=[]; counts=Counter(); successful=0
    for keyword in KEYWORDS:
        for page in range(MAX_PAGES):
            try:
                data=api('search2',{'rows':PAGE_SIZE,'startRecordNum':page*PAGE_SIZE,'keyword':keyword,'oppStatuses':'posted'})
                rows=data.get('oppHits'); total=data.get('hitCount')
                if not isinstance(rows,list) or not isinstance(total,int) or total<0: raise ValueError('Invalid search result')
                successful+=1
                if not rows and total>page*PAGE_SIZE: warnings.append(keyword+': unexpected empty page')
                for h in rows:
                    if isinstance(h,dict) and valid_id(h.get('id')): hits.setdefault(str(h['id']),h)
                    else: counts['malformed_search_hit']+=1
                if (page+1)*PAGE_SIZE>=total or not rows: break
                if page==MAX_PAGES-1: warnings.append(keyword+': page cap reached; coverage incomplete')
            except Exception as e:
                errors.append(f'{keyword} page {page+1}: {type(e).__name__}: {str(e)[:180]}'); break
    if not successful: raise RuntimeError('All searches failed; previous output retained. '+ '; '.join(errors))
    items=[]; completed=0
    if len(hits)>MAX_HITS: warnings.append('Detail cap reached; coverage incomplete')
    for oid,h in list(hits.items())[:MAX_HITS]:
        if h.get('oppStatus')!='posted' or not h.get('closeDate'):
            counts['not_posted_or_no_deadline']+=1; continue
        try:
            d=api('fetchOpportunity',{'opportunityId':int(oid)}); c,reason=make_candidate(h,d,now); counts[reason]+=1; completed+=1
            if c: items.append(c)
        except Exception as e: errors.append(f'{oid}: {type(e).__name__}: {str(e)[:180]}')
    items.sort(key=lambda x:(x.get('deadlineUtc') or '9999',x['title'].casefold(),x['url']))
    return {'generatedAt':now.isoformat(),'source':'Grants.gov','reviewRequired':True,'partial':bool(errors or warnings),'items':items[:MAX_CANDIDATES],'errors':errors,'warnings':warnings,'uniqueHits':len(hits),'detailResponses':completed,'filterCounts':dict(counts)}
def relief_candidate(row,now):
    f=row.get('fields',{}) if isinstance(row,dict) else {}
    if not isinstance(f,dict) or f.get('status')!='published':return None
    try:
        deadline=datetime.fromisoformat(f['date']['closing'].replace('Z','+00:00'))
        if deadline.tzinfo is None or deadline<=now:return None
        u=urlsplit(f['url'])
        if u.scheme!='https' or u.netloc!='reliefweb.int' or not u.path.startswith('/job/'):return None
        countries=[x.get('name','') for x in f.get('country',[]) if isinstance(x,dict)]
        if 'Nigeria' not in countries:return None
        title=clean(f.get('title')); org='; '.join(clean(x.get('name')) for x in f.get('source',[]) if isinstance(x,dict))
        if not title or not org:return None
        typ=' '.join(clean(x.get('name')) for x in f.get('type',[]) if isinstance(x,dict))
        category='Internship' if 'internship' in typ.lower() else 'Job'
        return {'title':clipped(title,150),'organization':clipped(org,150),'url':f['url'],'date':clipped(f['date']['closing'],40),'body':clipped('REVIEW REQUIRED — job location is not proof of citizenship eligibility. Check employer source and exact deadline. Location: '+', '.join(countries)+'; Source: ReliefWeb / UN OCHA. '+clean(f.get('body')),2400),'category':category,'region':'Africa','scope':'Unverified','audience':'Unspecified','fundingType':'Unspecified','deadlineUtc':deadline.astimezone(timezone.utc).isoformat()}
    except (KeyError,ValueError,TypeError,AttributeError):return None

def relief_jobs(appname,now):
    # No redirects or unknown hosts; this optional connector requires approved appname.
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',appname):raise ValueError('Invalid ReliefWeb appname')
    req=Request('https://api.reliefweb.int/v2/jobs?'+urlencode({'appname':appname}),data=json.dumps({'limit':50,'profile':'list','preset':'latest','filter':{'field':'country.name','value':'Nigeria'},'fields':{'include':['type','body','date.closing','status','url','source.name','country.name','title']}}).encode(),headers={'Content-Type':'application/json','User-Agent':'WOW-Research/3.0'})
    with build_opener(NoRedirect()).open(req,timeout=20) as r:raw=r.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('Oversize ReliefWeb response')
    data=json.loads(raw)
    if not isinstance(data.get('data'),list) or not isinstance(data.get('totalCount'),int):raise ValueError('Unexpected ReliefWeb response')
    return [c for row in data['data'] if (c:=relief_candidate(row,now))],data['totalCount']>50

def run_all(now):
    result=collect(Client(),now)
    result['sources']={'Grants.gov':'partial' if result['partial'] else 'responded','ReliefWeb':'not configured'}
    appname=os.environ.get('RELIEFWEB_APPNAME','').strip()
    if appname:
        try:
            rows,capped=relief_jobs(appname,now)
            result['sources']['ReliefWeb']='partial' if capped else 'responded'
            if capped:result['warnings'].append('ReliefWeb result limit reached; coverage incomplete')
            result['partial'] |= capped
            result['items']+=rows
        except Exception as e:
            result['sources']['ReliefWeb']='failed';result['partial']=True
            # Never log the request URL or approved application name.
            result['errors'].append('ReliefWeb: '+type(e).__name__)
    else:result['warnings'].append('ReliefWeb jobs not enabled; approved appname required. Other categories need editor sourcing.')
    result['items']=sorted({x['url']:x for x in result['items']}.values(),key=lambda x:(x.get('deadlineUtc') or '9999',x['title'].casefold()))
    if len(result['items'])>100:result['partial']=True;result['warnings'].append('Import cap 100 reached');result['items']=result['items'][:100]
    result['source']='WOW official-source research';return result

def save(result,path):
    if result['partial'] and not result['items']: raise RuntimeError('Incomplete run returned no candidates; previous output retained')
    if result['partial'] and path.exists(): raise RuntimeError('Incomplete run; previous output retained. Retry or select a different output file.')
    raw=json.dumps(result,ensure_ascii=False,indent=2).encode('utf-8')
    if len(raw)>500_000: raise ValueError('Exceeds WOW import limit')
    temp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.wow-',delete=False) as f:
            temp=Path(f.name); f.write(raw); f.flush(); os.fsync(f.fileno())
        temp.replace(path)
    finally:
        if temp and temp.exists(): temp.unlink()
def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('output',nargs='?',default='WOW_Grant_Candidates.json'); args=p.parse_args()
    try:
        result=run_all(datetime.now(timezone.utc)); save(result,Path(args.output))
    except Exception as e: p.exit(1,f'RESEARCH FAILED: {e}\n')
    print(f"Unique hits: {result['uniqueHits']} | Candidates: {len(result['items'])} | Errors: {len(result['errors'])} | Partial: {result['partial']}")
    print('Source status:',result.get('sources',{})); print('Filter counts:',result['filterCounts']); print('Warnings:',result['warnings']); print('Errors:',result['errors']); print('Saved:',args.output,'— review only; nothing published.')
    if result['partial']: p.exit(2,'PARTIAL COVERAGE: inspect warnings and errors before review.\n')
if __name__=='__main__': main()
