"""Small persistent discovery queue. Public institutional metadata only. No publication."""
import argparse, datetime as dt, json, re, concurrent.futures
from pathlib import Path
from collections import Counter
from urllib.parse import urlsplit, urlunsplit
import discover_v2
AFRICA=set('DZ AO BJ BW BF BI CV CM CF TD KM CG CD DJ EG GQ ER SZ ET GA GM GH GN GW CI KE LS LR LY MG MW ML MR MU MA MZ NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW'.split())
UTC=dt.timezone.utc

def read(path, cap=30_000_000):
    p=Path(path)
    if p.stat().st_size>cap:raise ValueError('File too large')
    return json.loads(p.read_text())
def write(path,data):
    p=Path(path);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n');tmp.replace(p)
def registry(data):
    rows=[];ids=set();domains=set()
    for r in data['records']:
        id=r['id'];d=r['domain'];url=r['website'];codes=r['countries'];u=urlsplit(url)
        if not re.fullmatch(r'https://ror.org/0[a-z0-9]{8}',id) or not re.fullmatch(r'[a-z0-9.-]+',d) or u.scheme not in ('http','https') or not u.hostname or u.hostname.removeprefix('www.')!=d or u.username or u.password or u.port or r['state']!='candidate' or not isinstance(codes,list) or not codes or not all(re.fullmatch('[A-Z]{2}',c) for c in codes):raise ValueError('Invalid public registry row')
        if id in ids or d in domains:raise ValueError('Duplicate registry row')
        if not isinstance(r['name'],str) or not 0<len(r['name'])<=180 or len(url)>500:raise ValueError('Invalid registry fields')
        ids.add(id);domains.add(d);rows.append({**{k:r[k] for k in ('id','domain','name','countries','state')},'website':urlunsplit((u.scheme,u.hostname,u.path,'',''))})
    if not rows or len(rows)>10000:raise ValueError('Registry size invalid')
    return sorted(rows,key=lambda r:(region(r),r['id']))
def region(r):return 0 if 'NG' in r['countries'] else 1 if AFRICA.intersection(r['countries']) else 2

def choose(rows,state,now,limit):
    if not 1<=limit<=10:raise ValueError('Batch limit 1–10')
    fresh=[r for r in rows if r['id'] not in state]
    due=[r for r in rows if r['id'] in state and state[r['id']].get('nextCheck') and dt.datetime.fromisoformat(state[r['id']]['nextCheck'])<=now]
    due.sort(key=lambda r:(state[r['id']]['nextCheck'],region(r),r['id']))
    # Reserve at most two slots for revisits, to avoid starving the unvisited registry.
    revisits=due[:min(2,limit)] if fresh else due[:limit]
    return (revisits+fresh[:limit-len(revisits)]+due[len(revisits):])[:limit]

def compact(row,result,now):
    status=result['status'];endpoints=[];seen=set()
    for e in result.get('endpoints',[])[:20]:
        url=e.get('url','')
        if url in seen or not discover_v2.base.safe_url(url,row['domain']):continue
        seen.add(url);endpoints.append({'url':url,'categories':e.get('categories',[]),'contentState':e.get('contentState','unknown'),'explicitDateLabels':e.get('explicitDateLabels',[]),'independentVerification':False})
    # Never treat a failed fetch as proof that no opportunities exist.
    if status.startswith('robots_') or status.startswith('skipped_'):next_check=None
    else:
        days=7 if endpoints else 14 if status.startswith(('fetch_error','homepage_http_')) else 30
        next_check=(now+dt.timedelta(days=days)).isoformat()
    return {'status':status,'checkedAt':now.isoformat(),'nextCheck':next_check,'requests':result['requests'],'endpointCandidates':endpoints,'uniqueExcluded':len({x.get('url') for x in result.get('excluded',[]) if x.get('url')}),'publication':'not_authorized'}
def run(rows,state,now,limit,inspector=discover_v2.inspect):
    batch=choose(rows,state,now,limit);new=dict(state)
    def call(row):return compact(row,inspector(row),now)
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as p:
        results=list(p.map(call,batch))
    for row,result in zip(batch,results):new[row['id']]=result
    counts=Counter(v['status'] for v in new.values());summary={'generatedAt':now.isoformat(),'registrySize':len(rows),'batchChecked':len(batch),'uniqueInstitutionsExamined':len(new),'requestsThisBatch':sum(v['requests'] for v in results),'statusCounts':dict(counts),'endpointCandidates':sum(len(v['endpointCandidates']) for v in new.values()),'activeAdded':0,'publishedOpportunities':0,'scope':'bounded candidate discovery only; no independent verification or publication'}
    return new,summary

def main():
    p=argparse.ArgumentParser();p.add_argument('registry');p.add_argument('state');p.add_argument('summary');p.add_argument('--limit',type=int,default=10);p.add_argument('--prepare',action='store_true');a=p.parse_args();rows=registry(read(a.registry));
    if len({Path(x).resolve() for x in (a.registry,a.state,a.summary)})!=3:raise ValueError('Paths must be distinct')
    if a.prepare:
        if len(rows)!=10000:raise ValueError('Expected 10000 records')
        if Path(a.state).exists() or Path(a.summary).exists():raise ValueError('Destination exists')
        doi=read(a.registry).get('releaseDOI');
        if not isinstance(doi,str) or not re.fullmatch(r'10\.5281/zenodo\.\d+',doi):raise ValueError('Invalid ROR release DOI')
        write(a.state,{'records':rows,'provenance':'ROR public institutional metadata; not verified opportunity sources','releaseDOI':doi});print('Public institutional fields validated:',len(rows));return
    state=read(a.state) if Path(a.state).exists() else {};ids={r['id'] for r in rows}
    if not isinstance(state,dict) or not set(state)<=ids:raise ValueError('State does not match registry')
    new,summary=run(rows,state,dt.datetime.now(UTC),a.limit);write(a.state,new);write(a.summary,summary);print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
