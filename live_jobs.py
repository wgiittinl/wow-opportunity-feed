#!/usr/bin/env python3
"""Build public source-linked listings. Never use credentials or write Firebase."""
import json,re,os,sys,time,hashlib,datetime as dt
from pathlib import Path
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor
import research
import hot_sources
import deadline_intelligence
UTC=dt.timezone.utc
SOURCES=[('greenhouse','moniepoint','Moniepoint'),('greenhouse','paystack','Paystack'),('lever','aleph','Aleph'),('greenhouse','remotecom','Remote'),('greenhouse','givedirectly','GiveDirectly'),('greenhouse','oneacrefundglobal','One Acre Fund'),('greenhouse','sandtechholdingslimited','Sand Technologies'),('greenhouse','alu','African Leadership University'),('greenhouse','oneacrefundnigeria','One Acre Fund - Nigeria'),('greenhouse','beaconpowerservices','Beacon Power Services'),('greenhouse','jumia','Jumia'),('lever','caliza-financial-technologies','Caliza'),('greenhouse','canonicaljobs','Canonical')]
COUNTRIES=json.loads(Path(__file__).with_name('countries.json').read_text())
ALIASES={'USA':'United States','UK':'United Kingdom','UAE':'United Arab Emirates','Czech Republic':'Czechia','Ivory Coast':"Côte d'Ivoire",'Lagos':'Nigeria','Abuja':'Nigeria','Port Harcourt':'Nigeria','Ibadan':'Nigeria','Kano':'Nigeria'}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None

def text(v,n=200):return ' '.join(v.split())[:n] if isinstance(v,str) else ''
def iso(now):return now.astimezone(UTC).isoformat().replace('+00:00','Z')
def date(v):
    try:
        d=dt.datetime.fromisoformat(v.replace('Z','+00:00'));return d.astimezone(UTC) if d.tzinfo else None
    except (ValueError,TypeError,AttributeError):return None

def request(url):
    for attempt in range(3):
        try:
            with build_opener(NoRedirect()).open(Request(url,headers={'User-Agent':'WOW-Opportunity-Radar/4.0','Accept':'application/json'}),timeout=20) as r: raw=r.read(12_000_001)
            if len(raw)>12_000_000:raise ValueError('response too large')
            return json.loads(raw)
        except Exception:
            if attempt==2:raise
            time.sleep(2**attempt)

def countries(location,code=None):
    names=set()
    if isinstance(code,str) and code.upper() in COUNTRIES:names.add(COUNTRIES[code.upper()])
    # Conservative, explicit location text only; not nationality or visa eligibility.
    for name in list(COUNTRIES.values())+list(ALIASES):
        if len(name)>3 and re.search(r'(?<![\w])'+re.escape(name)+r'(?![\w])',location,re.I):names.add(ALIASES.get(name,name))
    for short,name in [('UK','United Kingdom'),('US','United States'),('UAE','United Arab Emirates')]:
        if re.search(r'(?<![\w])'+short+r'(?![\w])',location):names.add(name)
    # Avoid matching Georgia the country within a US state label or the two Congos.
    if 'United States' in names:names.discard('Georgia')
    if 'Democratic Republic of the Congo' in names:names.discard('Republic of the Congo')
    return sorted(names)

def allowed_link(u,kind,board):
    try:
        p=urlsplit(u)
        if p.scheme!='https' or p.username or p.password or p.port:return False
        if kind=='lever':return p.hostname in ('jobs.lever.co','jobs.eu.lever.co') and p.path.startswith('/'+board+'/')
        return p.hostname in ('boards.greenhouse.io','job-boards.greenhouse.io','job-boards.eu.greenhouse.io','boards.eu.greenhouse.io') and p.path.startswith('/'+board+'/jobs/')
    except (TypeError,ValueError,AttributeError):return False

def normalize(r,kind,board,org,now):
    if not isinstance(r,dict):return None
    if kind=='lever':
        c=r.get('categories') or {}; locs=c.get('allLocations') or []; loc='; '.join(dict.fromkeys([text(c.get('location'))]+[text(x) for x in locs if isinstance(x,str)] )).strip('; '); title=text(r.get('text'),150); link=r.get('hostedUrl'); mode={'remote':'Remote','hybrid':'Hybrid','on-site':'On-site','onsite':'On-site'}.get(r.get('workplaceType'),'Unspecified'); employment=text(c.get('commitment'),80); code=r.get('country')
    else:
        loc=text((r.get('location') or {}).get('name'),400); title=text(r.get('title'),150); link=r.get('absolute_url'); mode='Hybrid' if re.search(r'\bhybrid\b',loc,re.I) else 'Remote' if re.search(r'\bremote\b',loc,re.I) else 'On-site' if re.search(r'\bon[- ]?site\b',loc,re.I) else 'Unspecified'; employment=''; code=None
    if not title or not allowed_link(link,kind,board) or not r.get('id'):return None
    # Public job board APIs normally omit closing dates. Accept only a documented explicit timestamp if available.
    deadline=date(r.get('applicationDeadline') or r.get('application_deadline'))
    if deadline and deadline<=now:return None
    cid=hashlib.sha256(f'{kind}/{board}/{r["id"]}'.encode()).hexdigest()[:24]
    return {'id':cid,'kind':'Job','title':title,'organization':org,'url':link,'location':loc or 'Not specified','countries':countries(loc,code),'mode':mode,'employment':employment or 'Not specified','deadline':iso(deadline) if deadline else None,'checked':iso(now),'source':board,'eligibility':'Check employer location restrictions, work authorization and sponsorship.'}

def fetch_board(src,now):
    kind,board,org=src
    if kind=='greenhouse':
        data=request(f'https://boards-api.greenhouse.io/v1/boards/{board}/jobs'+('?content=true' if board=='oneacrefundnigeria' else '')); rows=data.get('jobs'); total=(data.get('meta') or {}).get('total');
        if not isinstance(rows,list) or (isinstance(total,int) and total!=len(rows)):raise ValueError('incomplete board')
    else:
        rows=[]
        for skip in range(0,2000,100):
            batch=request(f'https://api.lever.co/v0/postings/{board}?mode=json&limit=100&skip={skip}')
            if not isinstance(batch,list):raise ValueError('invalid board')
            rows+=batch
            if len(batch)<100:break
        else:raise ValueError('board pagination limit')
    if len(rows)>2000:raise ValueError('board cap exceeded')
    out=[]
    detail_checks=0
    for row in rows:
        x=normalize(row,kind,board,org,now)
        if not x:continue
        if board=='oneacrefundnigeria':
            day,conflict=deadline_intelligence.description_date(row.get('content'))
            if conflict:raise ValueError('conflicting application deadline')
            if day and detail_checks<12 and re.fullmatch(r'\d{1,20}',str(row['id'])):
                detail_checks+=1
                try:
                    detail=request(f'https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{row["id"]}')
                except Exception as e:
                    # Source-level failure: report it and retain only recent previous records.
                    raise ValueError('deadline detail check failed') from e
                x=deadline_intelligence.vet(row,x,now,detail)
            elif day:
                # Explicit failure avoids silently presenting incomplete coverage as success.
                raise ValueError('deadline detail cap reached')
        if x:out.append(x)
    if rows and not out:raise ValueError('no parseable public jobs')
    return list({x['id']:x for x in out}.values())

def grants(now):
    result=research.run_all(now); out=[]
    for x in result['items']:
        deadline=date(x.get('deadlineUtc'))
        if not deadline or deadline<=now:continue
        u=x.get('url',''); p=urlsplit(u)
        isgrant=p.hostname=='www.grants.gov' and p.path.startswith('/search-results-detail/')
        isrelief=p.hostname=='reliefweb.int' and p.path.startswith('/job/')
        if not (isgrant or isrelief):continue
        out.append({'id':hashlib.sha256(u.encode()).hexdigest()[:24],'kind':'Grant' if isgrant else 'Job','title':text(x['title'],150),'organization':text(x['organization'],150),'url':u,'location':'Africa-related research; eligibility unconfirmed' if isgrant else 'Nigeria (source filter)','countries':[] if isgrant else ['Nigeria'],'mode':'Unspecified','employment':'Not specified','deadline':iso(deadline),'checked':iso(now),'source':'grants-research','eligibility':'Not independently verified; read the official announcement.'})
    return out,bool(result['partial'])

def build(previous,now):
    old=previous.get('items',[]) if isinstance(previous,dict) else []; statuses={}; result=[]
    def retain(source):
        return [x for x in old if isinstance(x,dict) and x.get('source')==source and (d:=date(x.get('checked'))) and dt.timedelta(0)<=now-d<dt.timedelta(hours=24) and (not x.get('deadline') or ((e:=date(x.get('deadline'))) and e>now))]
    def task(s):
        try:return s[1],fetch_board(s,now),'ok'
        except Exception as e:return s[1],retain(s[1]),'failed: '+type(e).__name__
    with ThreadPoolExecutor(max_workers=4) as ex:
        for name,rows,status in ex.map(task,SOURCES): statuses[name]={'status':status,'count':len(rows)};result+=rows
    try:
        rows,partial=grants(now);status='partial' if partial else 'ok';result+=rows;statuses['grants-research']={'status':status,'count':len(rows)}
    except Exception as e:
        rows=retain('grants-research');result+=rows;statuses['grants-research']={'status':'failed: '+type(e).__name__,'count':len(rows)}
    try:
        rows=hot_sources.fetch(now); statuses['ui-recruitment']={'status':'ok','count':len(rows)};result+=rows
    except Exception as e:
        rows=retain('ui-recruitment');statuses['ui-recruitment']={'status':'failed: '+type(e).__name__,'count':len(rows)};result+=rows
    # Deduplicate by canonical source URL. A successful full board response drops removed jobs immediately.
    unique={x['url'].split('?')[0]:x for x in result}; items=sorted(unique.values(),key=lambda x:(x['deadline'] or '9999',x['organization'],x['title'])); hot_sources.mark_first_seen(items,old,now)
    if len(items)>6000:raise ValueError('feed cap exceeded; review sources')
    return {'schema':1,'generatedAt':iso(now),'sources':statuses,'items':items}

def main():
    p=Path(sys.argv[1] if len(sys.argv)>1 else 'feed.json');old={}
    if p.exists():old=json.loads(p.read_text())
    data=build(old,dt.datetime.now(UTC)); raw=json.dumps(data,ensure_ascii=False,separators=(',',':'))
    if len(raw.encode())>6_000_000:raise ValueError('feed exceeds size limit')
    temp=p.with_suffix('.tmp');temp.write_text(raw);temp.replace(p)
    print(json.dumps({'generatedAt':data['generatedAt'],'sources':data['sources'],'items':len(data['items'])},indent=2))
if __name__=='__main__':main()
